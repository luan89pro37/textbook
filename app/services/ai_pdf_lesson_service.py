from __future__ import annotations

import json
import logging
from typing import Any

import asyncpg

from app.services import ai_pdf_job_service, ai_pdf_topic_service, pdf_service, minio_upload_sync
from app.utils.pdf_splitter import split_pdf_by_pages
from app.services.gemini_service import extract_response_list, format_prompt, gemini_service

logger = logging.getLogger(__name__)


def _json_safe(value):
    if value is None:
        return None
    # datetimes/objects with isoformat
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


def _lesson_dict(row: asyncpg.Record) -> dict[str, Any]:
    data = dict(row)
    raw = data.get("raw_data") or {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = {}
    # make raw JSON-safe (convert datetimes inside)
    raw = _json_safe(raw) if isinstance(raw, (dict, list)) else raw
    lesson_minio_url = (
        data.get("lesson_minio_url")
        or (raw.get("lesson_minio_url") if isinstance(raw, dict) else None)
        or (raw.get("lesson_url") if isinstance(raw, dict) else None)
        or (raw.get("minio_url") if isinstance(raw, dict) else None)
    )
    lesson_object_key = (
        data.get("lesson_object_key")
        or (raw.get("lesson_object_key") if isinstance(raw, dict) else None)
        or (raw.get("object_key") if isinstance(raw, dict) else None)
    )
    mongo_id = (
        data.get("mongo_id")
        or (raw.get("mongo_id") if isinstance(raw, dict) else None)
        or (raw.get("lesson_mongo_id") if isinstance(raw, dict) else None)
    )
    return {
        "topic_num": data.get("topic_num"),
        "lesson_num": data.get("lesson_num"),
        "lesson_name": data.get("lesson_name"),
        "lesson_type": data.get("lesson_type"),
        "approved": bool(data.get("approved")),
        "ai_lesson_id": str(data.get("ai_lesson_id")) if data.get("ai_lesson_id") is not None else None,
        "start": data.get("start_page") or (raw.get("start") if isinstance(raw, dict) else None) or (raw.get("start_page") if isinstance(raw, dict) else None),
        "end": data.get("end_page") or (raw.get("end") if isinstance(raw, dict) else None) or (raw.get("end_page") if isinstance(raw, dict) else None),
        "start_page": data.get("start_page"),
        "end_page": data.get("end_page"),
        "lesson_object_key": lesson_object_key,
        "lesson_minio_url": lesson_minio_url,
        "minio_url": lesson_minio_url,
        "mongo_id": mongo_id,
        "raw_data": _json_safe(data.get("raw_data") or {}),
        "created_at": _json_safe(data.get("created_at")),
        "updated_at": _json_safe(data.get("updated_at")),
    }


async def list_lessons(pool: asyncpg.Pool, job_id: str) -> dict[str, Any]:
    rows = await pool.fetch(
        """
        SELECT
            ai_lesson_id, job_id, topic_num, lesson_num, lesson_name, lesson_type,
            start_page, end_page, lesson_object_key, lesson_minio_url, mongo_id,
            raw_data, created_at, updated_at
        FROM ai_pdf_lessons
        WHERE job_id = $1
        ORDER BY topic_num, lesson_num
        """,
        job_id,
    )
    lessons = [_lesson_dict(r) for r in rows]
    job = await pool.fetchrow(
        "SELECT lessons_approved FROM ai_pdf_jobs WHERE job_id = $1",
        job_id,
    )
    return {
        "ok": True,
        "lessons": lessons,
        "approved": bool(job["lessons_approved"]) if job else False,
        "approved_all": bool(job["lessons_approved"]) if job else False,
    }


async def save_lessons(pool: asyncpg.Pool, job_id: str, lessons: list[dict[str, Any]]) -> dict[str, Any]:
    def _to_int(val: Any) -> int | None:
        try:
            if val is None:
                return None
            return int(val)
        except Exception:
            return None

    def normalize_lessons(raw_lessons: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx, raw in enumerate(raw_lessons):
            item = dict(raw or {})
            topic_num = _to_int(item.get("topic_num")) or 1
            lesson_num = _to_int(item.get("lesson_num")) or (idx + 1)
            item["topic_num"] = int(topic_num)
            item["lesson_num"] = int(lesson_num)
            item["lesson_name"] = str(item.get("lesson_name") or item.get("name") or f"Lesson {lesson_num}")
            item["lesson_type"] = item.get("lesson_type") or item.get("type")

            start_raw = item.get("start") if (item.get("start") is not None) else item.get("start_page") or item.get("from") or item.get("from_page")
            end_raw = item.get("end") if (item.get("end") is not None) else item.get("end_page") or item.get("to") or item.get("to_page")
            try:
                start = int(start_raw) if start_raw is not None and str(start_raw).strip() != "" else None
            except Exception:
                start = None
            try:
                end = int(end_raw) if end_raw is not None and str(end_raw).strip() != "" else None
            except Exception:
                end = None

            if start is not None and end is not None and end < start:
                start, end = min(start, end), max(start, end)

            item["start"] = start
            item["end"] = end
            item["start_page"] = start
            item["end_page"] = end

            out.append(item)
        return out

    lessons_norm = normalize_lessons(lessons)
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("DELETE FROM ai_pdf_lessons WHERE job_id = $1", job_id)
            for idx, item in enumerate(lessons_norm):
                await conn.execute(
                    """
                    INSERT INTO ai_pdf_lessons (
                        job_id, topic_num, lesson_num, lesson_name, lesson_type,
                        start_page, end_page, approved, sort_order, raw_data
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb)
                    """,
                    job_id,
                    int(item.get("topic_num") or 1),
                    int(item.get("lesson_num") or idx + 1),
                    str(item.get("lesson_name") or f"Lesson {idx + 1}"),
                    item.get("lesson_type"),
                    item.get("start"),
                    item.get("end"),
                    bool(item.get("approved")),
                    idx,
                    json.dumps(_json_safe(item), ensure_ascii=False),
                )
            await conn.execute(
                "UPDATE ai_pdf_jobs SET lesson_count = $2, updated_at = NOW() WHERE job_id = $1",
                job_id,
                len(lessons_norm),
            )
    return await list_lessons(pool, job_id)


async def approve_lessons(
    pool: asyncpg.Pool,
    job_id: str,
    lessons: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    job = await pool.fetchrow("SELECT topics_approved FROM ai_pdf_jobs WHERE job_id = $1", job_id)
    if not job or not job["topics_approved"]:
        raise ValueError("Approve topics before approving lessons")

    if lessons:
        await save_lessons(pool, job_id, lessons)

    lesson_count = await pool.fetchval(
        "SELECT COUNT(*)::int FROM ai_pdf_lessons WHERE job_id = $1",
        job_id,
    )
    if not lesson_count:
        raise ValueError("No lessons to approve — extract or add lessons first")

    await pool.execute(
        "UPDATE ai_pdf_lessons SET approved = TRUE WHERE job_id = $1",
        job_id,
    )
    # After marking approved, split lesson PDFs (if page ranges available) and sync to MongoDB
    try:
        await _split_lesson_pdfs(pool, job_id)
    except Exception:
        logger.exception("Lesson PDF splitting failed during approve_lessons for job %s", job_id)

    await ai_pdf_job_service.update_job_status(
        pool,
        job_id,
        status="lessons_approved",
        stage="lessons_approved",
        message="Lessons approved",
        lessons_approved=True,
    )
    return await list_lessons(pool, job_id)


async def _split_lesson_pdfs(pool: asyncpg.Pool, job_id: str) -> None:
    # Try to split each lesson using start/end from lesson raw_data or from ai_pdf_topics if provided
    rows = await pool.fetch(
        """
        SELECT
            ai_lesson_id, topic_num, lesson_num, lesson_name, lesson_type,
            start_page, end_page, lesson_object_key, lesson_minio_url, mongo_id, raw_data
        FROM ai_pdf_lessons
        WHERE job_id = $1
        """,
        job_id,
    )
    if not rows:
        return

    # We'll prefer topic-level PDF if available
    for row in rows:
        data = dict(row)
        raw = data.get("raw_data") or {}
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                raw = {}
        # prefer explicit start_page/end_page columns if present
        start = data.get("start_page") or (raw.get("start") if isinstance(raw, dict) else None) or (raw.get("start_page") if isinstance(raw, dict) else None)
        end = data.get("end_page") or (raw.get("end") if isinstance(raw, dict) else None) or (raw.get("end_page") if isinstance(raw, dict) else None)
        if not start or not end:
            logger.warning("Skipping lesson split: missing start/end for job %s lesson %s", job_id, data.get("lesson_num"))
            continue

        topic_num = int(data.get("topic_num") or 0)
        # try topic PDF
        topic_row = await pool.fetchrow(
            "SELECT topic_object_key FROM ai_pdf_topics WHERE job_id = $1 AND topic_num = $2",
            job_id,
            topic_num,
        )
        try:
            if topic_row:
                tdata = dict(topic_row)
            else:
                tdata = None

            if tdata and tdata.get("topic_object_key"):
                topic_pdf = pdf_service.download_bytes(tdata["topic_object_key"])
                part = split_pdf_by_pages(topic_pdf, int(start), int(end))
            else:
                source_key = await ai_pdf_job_service.get_source_object_key(pool, job_id)
                if not source_key:
                    continue
                source_bytes = pdf_service.download_bytes(source_key)
                part = split_pdf_by_pages(source_bytes, int(start), int(end))

            object_key = pdf_service.job_lesson_key(job_id, topic_num, int(data.get("lesson_num") or 0))
            url = pdf_service.upload_bytes(object_key, part)
            # update ai_pdf_lessons with object key and minio url
            try:
                await pool.execute(
                    """
                    UPDATE ai_pdf_lessons
                    SET lesson_object_key = $2, lesson_minio_url = $3, updated_at = NOW()
                    WHERE ai_lesson_id = $1
                    """,
                        data["ai_lesson_id"],
                    object_key,
                    url,
                )
            except Exception:
                logger.exception("Failed to update ai_pdf_lessons with MinIO info for job %s lesson %s", job_id, data.get("lesson_num"))

            # sync to MongoDB lesson collection and store returned mongo id
            try:
                mongo_id = minio_upload_sync.sync_lesson_from_minio(
                    ai_lesson_id=str(data["ai_lesson_id"]),
                    job_id=job_id,
                    topic_num=topic_num,
                    lesson_num=int(data.get("lesson_num") or 0),
                    lesson_name=str(raw.get("lesson_name") or data.get("lesson_name") or ""),
                    pdf_minio_key=object_key,
                    minio_url=url,
                    lesson_type=str(raw.get("lesson_type") or data.get("lesson_type") or "") or None,
                    lesson_des=str(raw.get("lesson_des") or "") or None,
                )
                if mongo_id:
                    try:
                        await pool.execute(
                            "UPDATE ai_pdf_lessons SET mongo_id = $2, updated_at = NOW() WHERE ai_lesson_id = $1",
                            data["ai_lesson_id"],
                            mongo_id,
                        )
                    except Exception:
                        logger.exception("Failed to update ai_pdf_lessons.mongo_id for job %s lesson %s", job_id, data.get("lesson_num"))
                else:
                    logger.warning("Mongo sync returned no id for job %s lesson %s (ai_lesson_id=%s)", job_id, data.get("lesson_num"), data.get("ai_lesson_id"))
            except Exception:
                logger.exception("Failed to sync lesson metadata to MongoDB for job %s topic %s lesson %s", job_id, topic_num, data.get("lesson_num"))
        except Exception as exc:
            logger.warning("Lesson PDF split failed for job %s topic %s lesson %s: %s", job_id, topic_num, data.get("lesson_num"), exc)


async def extract_lessons(pool: asyncpg.Pool, job_id: str) -> None:
    job = await pool.fetchrow("SELECT * FROM ai_pdf_jobs WHERE job_id = $1", job_id)
    if not job:
        raise ValueError("Job not found")
    if not job["topics_approved"]:
        raise ValueError("Topics must be approved before extracting lessons")

    await ai_pdf_job_service.update_job_status(
        pool,
        job_id,
        status="extracting_lessons",
        stage="gemini_lessons",
        message="Extracting lessons with Gemini",
    )

    try:
        topics_payload = await ai_pdf_topic_service.list_topics(pool, job_id)
        topics_json = json.dumps(topics_payload.get("topics") or [], ensure_ascii=False)

        pdf_bytes = pdf_service.download_bytes(job["source_object_key"])
        text_hint = pdf_service.extract_text_snippet(pdf_bytes, max_pages=40)
        prompt = format_prompt(
            "lesson.prompt",
            book_name=job["book_name"],
            class_name=job["class_name"],
            subject_name=job["subject_name"],
            topics_json=topics_json,
        )
        prompt = f"{prompt}\n\nPDF text excerpt (first pages):\n{text_hint[:12000]}"

        try:
            data = await gemini_service.generate_lessons_json(prompt, pdf_bytes=pdf_bytes)
        except Exception:
            logger.warning("Gemini file+prompt generation failed; retrying text-only generation for job %s", job_id)
            # Retry once using text-only generation which is more widely supported by models
            data = await gemini_service.generate_lessons_json(prompt, pdf_bytes=None)
        lessons = extract_response_list(data, list_key="lessons", label="lesson")
        if not lessons:
            err = data.get("error") if isinstance(data, dict) else None
            raise ValueError(err or "Gemini returned no lessons")

        await save_lessons(pool, job_id, lessons)
        await ai_pdf_job_service.update_job_status(
            pool,
            job_id,
            status=ai_pdf_job_service.REVIEWING_LESSONS,
            stage="review_lessons",
            message=f"Extracted {len(lessons)} lessons",
            lesson_count=len(lessons),
        )
    except Exception as exc:
        logger.exception("Lesson extraction failed for job %s", job_id)
        await ai_pdf_job_service.update_job_status(
            pool,
            job_id,
            status=ai_pdf_job_service.ERROR,
            stage="extract_lessons",
            message="Lesson extraction failed",
            error_message=str(exc),
        )
        raise


async def repair_lessons_missing_assets(pool: asyncpg.Pool, job_id: str) -> dict[str, Any]:
    """
    Repair lessons missing lesson_minio_url and/or mongo_id by running PDF split and MongoDB sync.
    Useful when these processes failed or lessons were created without proper asset generation.
    """
    rows = await pool.fetch(
        """
        SELECT
            ai_lesson_id, topic_num, lesson_num, lesson_name, lesson_type,
            start_page, end_page, lesson_object_key, lesson_minio_url, mongo_id, raw_data
        FROM ai_pdf_lessons
        WHERE job_id = $1 AND (lesson_minio_url IS NULL OR mongo_id IS NULL)
        """,
        job_id,
    )
    if not rows:
        logger.info("No lessons needing repair for job %s", job_id)
        return await list_lessons(pool, job_id)

    logger.info("Repairing %d lessons missing assets for job %s", len(rows), job_id)

    # Use the same logic as _split_lesson_pdfs but only for lessons needing repair
    for row in rows:
        data = dict(row)
        raw = data.get("raw_data") or {}
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                raw = {}
        
        start = data.get("start_page") or (raw.get("start") if isinstance(raw, dict) else None) or (raw.get("start_page") if isinstance(raw, dict) else None)
        end = data.get("end_page") or (raw.get("end") if isinstance(raw, dict) else None) or (raw.get("end_page") if isinstance(raw, dict) else None)
        
        if not start or not end:
            logger.warning("Skipping lesson repair: missing start/end for job %s lesson %s", job_id, data.get("lesson_num"))
            continue

        topic_num = int(data.get("topic_num") or 0)
        
        try:
            # Split PDF and upload to MinIO (if not already done)
            if not data.get("lesson_minio_url"):
                topic_row = await pool.fetchrow(
                    "SELECT topic_object_key FROM ai_pdf_topics WHERE job_id = $1 AND topic_num = $2",
                    job_id,
                    topic_num,
                )
                try:
                    if topic_row and topic_row.get("topic_object_key"):
                        topic_pdf = pdf_service.download_bytes(topic_row["topic_object_key"])
                        part = split_pdf_by_pages(topic_pdf, int(start), int(end))
                    else:
                        source_key = await ai_pdf_job_service.get_source_object_key(pool, job_id)
                        if not source_key:
                            logger.warning("No source PDF for job %s, skipping lesson %s", job_id, data.get("lesson_num"))
                            continue
                        source_bytes = pdf_service.download_bytes(source_key)
                        part = split_pdf_by_pages(source_bytes, int(start), int(end))

                    object_key = pdf_service.job_lesson_key(job_id, topic_num, int(data.get("lesson_num") or 0))
                    url = pdf_service.upload_bytes(object_key, part)
                    
                    await pool.execute(
                        """
                        UPDATE ai_pdf_lessons
                        SET lesson_object_key = $2, lesson_minio_url = $3, updated_at = NOW()
                        WHERE ai_lesson_id = $1
                        """,
                        data["ai_lesson_id"],
                        object_key,
                        url,
                    )
                    logger.info("Updated MinIO assets for lesson %s", data.get("ai_lesson_id"))
                except Exception as exc:
                    logger.warning("Failed to generate MinIO assets for job %s lesson %s: %s", job_id, data.get("lesson_num"), exc)
                    continue

            # Sync to MongoDB (if not already done)
            if not data.get("mongo_id"):
                try:
                    # Re-fetch updated lesson data
                    lesson_row = await pool.fetchrow(
                        "SELECT lesson_minio_url, lesson_object_key FROM ai_pdf_lessons WHERE ai_lesson_id = $1",
                        data["ai_lesson_id"],
                    )
                    minio_url = lesson_row.get("lesson_minio_url") if lesson_row else data.get("lesson_minio_url")
                    object_key = lesson_row.get("lesson_object_key") if lesson_row else data.get("lesson_object_key")
                    
                    if minio_url and object_key:
                        mongo_id = minio_upload_sync.sync_lesson_from_minio(
                            ai_lesson_id=str(data["ai_lesson_id"]),
                            job_id=job_id,
                            topic_num=topic_num,
                            lesson_num=int(data.get("lesson_num") or 0),
                            lesson_name=str(raw.get("lesson_name") or data.get("lesson_name") or ""),
                            pdf_minio_key=object_key,
                            minio_url=minio_url,
                            lesson_type=str(raw.get("lesson_type") or data.get("lesson_type") or "") or None,
                            lesson_des=str(raw.get("lesson_des") or "") or None,
                        )
                        if mongo_id:
                            await pool.execute(
                                "UPDATE ai_pdf_lessons SET mongo_id = $2, updated_at = NOW() WHERE ai_lesson_id = $1",
                                data["ai_lesson_id"],
                                mongo_id,
                            )
                            logger.info("Updated MongoDB id for lesson %s: %s", data.get("ai_lesson_id"), mongo_id)
                        else:
                            logger.warning("Mongo sync returned no id for lesson %s", data.get("ai_lesson_id"))
                except Exception as exc:
                    logger.warning("Failed to sync lesson %s to MongoDB: %s", data.get("ai_lesson_id"), exc)
        except Exception as exc:
            logger.warning("Lesson repair failed for job %s topic %s lesson %s: %s", job_id, topic_num, data.get("lesson_num"), exc)

    logger.info("Lesson repair completed for job %s", job_id)
    return await list_lessons(pool, job_id)
