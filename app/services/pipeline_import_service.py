# LEGACY: This file belongs to the old external gemini-pdf-pipeline-service flow.
# Current AI PDF flow uses /api/ai-pdf via routes_ai_pdf.py.
# Keep this file only for backward compatibility.

from __future__ import annotations

import re
from typing import Any

import asyncpg

from app.services.pipeline_client import get_pipeline_client


def _as_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, int):
        return value
    match = re.search(r"\d+", str(value))
    return int(match.group(0)) if match else default


def _pick_name(item: dict[str, Any], *keys: str, fallback: str = "") -> str:
    for key in keys:
        val = item.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return fallback


async def import_pipeline_job_to_postgres(
    pool: asyncpg.Pool,
    job_id: str,
) -> dict[str, Any]:
    """
    Import approved pipeline topics/lessons/chunks into Edu Platform PostgreSQL.
    Requires pipeline job to have reached at least reviewing_* or bundle_ready.
    """
    client = get_pipeline_client()
    job = await client.get_job(job_id)
    class_name = str(job.get("class_name") or "").strip()
    subject_name = str(job.get("subject_name") or "").strip()
    subject_type = str(job.get("subject_type") or "schoolbook").strip() or "schoolbook"

    if not class_name or not subject_name:
        raise ValueError("Pipeline job missing class_name or subject_name")

    topics_payload = await client.get_topics(job_id)
    lessons_payload = await client.get_lessons(job_id)
    chunks_payload = await client.get_chunks(job_id)

    topics = topics_payload.get("topics") or []
    lessons = lessons_payload.get("lessons") or []
    chunks = chunks_payload.get("chunks") or []

    if not topics:
        raise ValueError("No topics in pipeline job. Run extract/approve topics first.")

    counts = {"class": 0, "subject": 0, "topic": 0, "lesson": 0, "chunk": 0}

    async with pool.acquire() as conn:
        async with conn.transaction():
            class_row = await conn.fetchrow(
                'SELECT class_id FROM "class" WHERE class_name = $1 LIMIT 1',
                class_name,
            )
            if class_row:
                class_id = class_row["class_id"]
            else:
                class_row = await conn.fetchrow(
                    'INSERT INTO "class" (class_name) VALUES ($1) RETURNING class_id',
                    class_name,
                )
                class_id = class_row["class_id"]
                counts["class"] = 1

            subject_row = await conn.fetchrow(
                "SELECT subject_id FROM subject WHERE subject_name = $1 AND class_id = $2 LIMIT 1",
                subject_name,
                class_id,
            )
            if subject_row:
                subject_id = subject_row["subject_id"]
            else:
                subject_row = await conn.fetchrow(
                    """
                    INSERT INTO subject (subject_name, subject_type, class_id)
                    VALUES ($1, $2, $3)
                    RETURNING subject_id
                    """,
                    subject_name,
                    subject_type,
                    class_id,
                )
                subject_id = subject_row["subject_id"]
                counts["subject"] = 1

            topic_by_num: dict[int, str] = {}
            for raw in topics:
                item = dict(raw)
                topic_num = _as_int(item.get("topic_num"), 0)
                topic_name = _pick_name(
                    item, "topic_name", "name", "title", "raw_title", fallback=f"Topic {topic_num}"
                )
                if topic_num <= 0:
                    continue

                existing = await conn.fetchrow(
                    """
                    SELECT topic_id FROM topic
                    WHERE subject_id = $1 AND topic_num = $2
                    """,
                    subject_id,
                    topic_num,
                )
                if existing:
                    topic_id = existing["topic_id"]
                else:
                    row = await conn.fetchrow(
                        """
                        INSERT INTO topic (topic_num, topic_name, subject_id)
                        VALUES ($1, $2, $3)
                        RETURNING topic_id
                        """,
                        topic_num,
                        topic_name,
                        subject_id,
                    )
                    topic_id = row["topic_id"]
                    counts["topic"] += 1

                topic_by_num[topic_num] = topic_id

            lesson_by_num: dict[int, str] = {}
            for raw in lessons:
                item = dict(raw)
                lesson_num = _as_int(item.get("lesson_num"), 0)
                topic_num = _as_int(item.get("topic_num"), 0)
                topic_id = topic_by_num.get(topic_num)
                if lesson_num <= 0 or not topic_id:
                    continue

                lesson_name = _pick_name(
                    item, "lesson_name", "name", "title", "raw_title", fallback=f"Lesson {lesson_num}"
                )
                existing_lesson = await conn.fetchrow(
                    """
                    SELECT lesson_id FROM lesson
                    WHERE topic_id = $1 AND lesson_num = $2
                    """,
                    topic_id,
                    lesson_num,
                )
                if existing_lesson:
                    lesson_id = existing_lesson["lesson_id"]
                else:
                    row = await conn.fetchrow(
                        """
                        INSERT INTO lesson (lesson_num, lesson_name, topic_id)
                        VALUES ($1, $2, $3)
                        RETURNING lesson_id
                        """,
                        lesson_num,
                        lesson_name,
                        topic_id,
                    )
                    lesson_id = row["lesson_id"]
                    counts["lesson"] += 1
                lesson_by_num[lesson_num] = lesson_id

            for raw in chunks:
                item = dict(raw)
                chunk_num = _as_int(item.get("chunk_num"), 0)
                lesson_num = _as_int(item.get("lesson_num"), 0)
                lesson_id = lesson_by_num.get(lesson_num)

                if not lesson_id and item.get("lesson_stem"):
                    stem = str(item["lesson_stem"])
                    match = re.search(r"lesson[_-]?(\d+)", stem, re.I)
                    if match:
                        lesson_id = lesson_by_num.get(int(match.group(1)))

                if chunk_num <= 0 or not lesson_id:
                    continue

                chunk_name = _pick_name(
                    item,
                    "chunk_name",
                    "title",
                    "heading",
                    fallback=f"Chunk {chunk_num}",
                )
                start = item.get("start")
                end = item.get("end")
                chunk_des = None
                if start is not None and end is not None:
                    chunk_des = f"pages {start}-{end}"

                minio_url = item.get("pdf_path") or item.get("minio_url")

                dup = await conn.fetchrow(
                    """
                    SELECT chunk_id FROM chunk
                    WHERE lesson_id = $1 AND chunk_num = $2
                    """,
                    lesson_id,
                    chunk_num,
                )
                if dup:
                    continue

                await conn.execute(
                    """
                    INSERT INTO chunk (chunk_num, chunk_name, chunk_des, lesson_id, minio_url)
                    VALUES ($1, $2, $3, $4, $5)
                    """,
                    chunk_num,
                    chunk_name,
                    chunk_des,
                    lesson_id,
                    minio_url,
                )
                counts["chunk"] += 1

    return {
        "ok": True,
        "job_id": job_id,
        "class_name": class_name,
        "subject_name": subject_name,
        "imported": counts,
        "topic_keys": len(topic_by_num),
        "lesson_keys": len(lesson_by_num),
    }
