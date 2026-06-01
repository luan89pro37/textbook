from __future__ import annotations

import json
from typing import Any

import asyncpg

from app.models.ai_pdf_models import AiPdfJobResponse, AiPdfStatusResponse
from app.services import pdf_service


REVIEWING_TOPICS = "reviewing_topics"
REVIEWING_LESSONS = "reviewing_lessons"
REVIEWING_CHUNKS = "reviewing_chunks"
IMPORTED = "imported"
ERROR = "error"


def _row_to_job(row: asyncpg.Record) -> dict[str, Any]:
    data = dict(row)
    if data.get("job_id") is not None:
        data["job_id"] = str(data["job_id"])
    status = data.get("status") or "uploaded"
    data["can_review_topics"] = status in {
        REVIEWING_TOPICS,
        REVIEWING_LESSONS,
        REVIEWING_CHUNKS,
        IMPORTED,
        "topics_approved",
        "extracting_lessons",
        "extracting_chunks",
        "importing",
    } or bool(data.get("topic_count"))
    data["can_review_lessons"] = status in {
        REVIEWING_LESSONS,
        REVIEWING_CHUNKS,
        IMPORTED,
        "lessons_approved",
        "extracting_chunks",
        "importing",
    } or bool(data.get("lesson_count"))
    data["can_review_chunks"] = status in {
        REVIEWING_CHUNKS,
        IMPORTED,
        "chunks_approved",
        "importing",
    } or bool(data.get("chunk_count"))
    data["can_import"] = bool(data.get("chunks_approved")) and status != IMPORTED
    return data


async def create_job(
    pool: asyncpg.Pool,
    *,
    book_name: str,
    class_name: str,
    subject_name: str,
    subject_type: str,
    pdf_bytes: bytes,
    filename: str,
) -> AiPdfJobResponse:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO ai_pdf_jobs (book_name, class_name, subject_name, subject_type, status, stage, message)
            VALUES ($1, $2, $3, $4, 'uploaded', 'upload', 'PDF uploaded')
            RETURNING *
            """,
            book_name,
            class_name,
            subject_name,
            subject_type or "schoolbook",
        )
        job_id = str(row["job_id"])
        object_key = pdf_service.job_source_key(job_id, filename)
        minio_url = pdf_service.upload_bytes(object_key, pdf_bytes)
        row = await conn.fetchrow(
            """
            UPDATE ai_pdf_jobs
            SET source_object_key = $2, source_minio_url = $3, updated_at = NOW()
            WHERE job_id = $1
            RETURNING *
            """,
            job_id,
            object_key,
            minio_url,
        )
    return AiPdfJobResponse(**_row_to_job(row))


async def list_jobs(pool: asyncpg.Pool, limit: int = 50) -> list[AiPdfJobResponse]:
    rows = await pool.fetch(
        """
        SELECT * FROM ai_pdf_jobs
        ORDER BY created_at DESC
        LIMIT $1
        """,
        limit,
    )
    return [AiPdfJobResponse(**_row_to_job(r)) for r in rows]


async def get_job(pool: asyncpg.Pool, job_id: str) -> AiPdfJobResponse | None:
    row = await pool.fetchrow("SELECT * FROM ai_pdf_jobs WHERE job_id = $1", job_id)
    if not row:
        return None
    return AiPdfJobResponse(**_row_to_job(row))


async def get_status(pool: asyncpg.Pool, job_id: str) -> AiPdfStatusResponse | None:
    row = await pool.fetchrow("SELECT * FROM ai_pdf_jobs WHERE job_id = $1", job_id)
    if not row:
        return None
    data = _row_to_job(row)
    percent = None
    if data["status"] == "extracting_topics":
        percent = 20.0
    elif data["status"] == "extracting_lessons":
        percent = 50.0
    elif data["status"] == "extracting_chunks":
        percent = 75.0
    elif data["status"] == "importing":
        percent = 90.0
    elif data["status"] == IMPORTED:
        percent = 100.0
    return AiPdfStatusResponse(
        job_id=str(data["job_id"]),
        status=data["status"],
        stage=data.get("stage"),
        message=data.get("message"),
        percent=percent,
        topic_count=data.get("topic_count") or 0,
        lesson_count=data.get("lesson_count") or 0,
        chunk_count=data.get("chunk_count") or 0,
        topics_approved=bool(data.get("topics_approved")),
        lessons_approved=bool(data.get("lessons_approved")),
        chunks_approved=bool(data.get("chunks_approved")),
        can_review_topics=data["can_review_topics"],
        can_review_lessons=data["can_review_lessons"],
        can_review_chunks=data["can_review_chunks"],
        error_message=data.get("error_message"),
    )


async def update_job_status(
    pool: asyncpg.Pool,
    job_id: str,
    *,
    status: str,
    stage: str | None = None,
    message: str | None = None,
    error_message: str | None = None,
    topic_count: int | None = None,
    lesson_count: int | None = None,
    chunk_count: int | None = None,
    topics_approved: bool | None = None,
    lessons_approved: bool | None = None,
    chunks_approved: bool | None = None,
) -> None:
    sets = ["status = $2", "updated_at = NOW()"]
    args: list[Any] = [job_id, status]
    idx = 3

    def add(field: str, value: Any) -> None:
        nonlocal idx
        sets.append(f"{field} = ${idx}")
        args.append(value)
        idx += 1

    if stage is not None:
        add("stage", stage)
    if message is not None:
        add("message", message)
    if error_message is not None:
        add("error_message", error_message)
    elif status != ERROR:
        add("error_message", None)
    if topic_count is not None:
        add("topic_count", topic_count)
    if lesson_count is not None:
        add("lesson_count", lesson_count)
    if chunk_count is not None:
        add("chunk_count", chunk_count)
    if topics_approved is not None:
        add("topics_approved", topics_approved)
    if lessons_approved is not None:
        add("lessons_approved", lessons_approved)
    if chunks_approved is not None:
        add("chunks_approved", chunks_approved)

    sql = f"UPDATE ai_pdf_jobs SET {', '.join(sets)} WHERE job_id = $1"
    await pool.execute(sql, *args)


async def get_source_object_key(pool: asyncpg.Pool, job_id: str) -> str | None:
    return await pool.fetchval(
        "SELECT source_object_key FROM ai_pdf_jobs WHERE job_id = $1",
        job_id,
    )


async def mark_imported(pool: asyncpg.Pool, job_id: str) -> None:
    await pool.execute(
        """
        UPDATE ai_pdf_jobs
        SET status = $2, stage = 'imported', message = 'Imported to textbook database',
            imported_at = NOW(), updated_at = NOW()
        WHERE job_id = $1
        """,
        job_id,
        IMPORTED,
    )
