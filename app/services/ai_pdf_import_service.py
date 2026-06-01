from __future__ import annotations

import re
from typing import Any

import asyncpg
import logging

logger = logging.getLogger(__name__)

from app.services import ai_pdf_chunk_service, ai_pdf_job_service, ai_pdf_lesson_service, ai_pdf_topic_service


def _as_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, int):
        return value
    match = re.search(r"\d+", str(value))
    return int(match.group(0)) if match else default


async def import_job_to_postgres(pool: asyncpg.Pool, job_id: str) -> dict[str, Any]:
    job = await pool.fetchrow("SELECT * FROM ai_pdf_jobs WHERE job_id = $1", job_id)
    if not job:
        raise ValueError("Job not found")
    if not job["chunks_approved"]:
        raise ValueError("Chunks must be approved before import")

    topics_payload = await ai_pdf_topic_service.list_topics(pool, job_id)
    lessons_payload = await ai_pdf_lesson_service.list_lessons(pool, job_id)
    chunks_payload = await ai_pdf_chunk_service.list_chunks(pool, job_id)

    topics = topics_payload.get("topics") or []
    lessons = lessons_payload.get("lessons") or []
    chunks = chunks_payload.get("chunks") or []

    if not topics:
        raise ValueError("No topics to import")

    class_name = str(job["class_name"]).strip()
    subject_name = str(job["subject_name"]).strip()
    subject_type = str(job["subject_type"] or "schoolbook").strip() or "schoolbook"

    counts = {"class": 0, "subject": 0, "topic": 0, "lesson": 0, "chunk": 0}

    await ai_pdf_job_service.update_job_status(
        pool,
        job_id,
        status="importing",
        stage="import_postgres",
        message="Importing into textbook database",
    )

    try:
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
                topic_num = _as_int(raw.get("topic_num"), 0)
                topic_name = str(raw.get("topic_name") or f"Topic {topic_num}").strip()
                if topic_num <= 0:
                    continue

                topic_minio_url = raw.get("topic_minio_url") or raw.get("minio_url") or None
                topic_mongo_id = raw.get("mongo_id") or None
                existing = await conn.fetchrow(
                    "SELECT topic_id, minio_url, mongo_id FROM topic WHERE subject_id = $1 AND topic_num = $2",
                    subject_id,
                    topic_num,
                )
                if existing:
                    existing = dict(existing)
                    topic_id = existing["topic_id"]
                    # Update asset fields when new non-null values are provided; do not overwrite existing with null
                    if (topic_minio_url is not None) or (topic_mongo_id is not None):
                        await conn.execute(
                            "UPDATE topic SET minio_url = COALESCE(NULLIF($2, ''), minio_url), mongo_id = COALESCE(NULLIF($3, ''), mongo_id), updated_at = NOW() WHERE topic_id = $1",
                            topic_id,
                            topic_minio_url,
                            topic_mongo_id,
                        )
                else:
                    row = await conn.fetchrow(
                        """
                        INSERT INTO topic (topic_num, topic_name, subject_id, minio_url, mongo_id)
                        VALUES ($1, $2, $3, $4, $5)
                        RETURNING topic_id
                        """,
                        topic_num,
                        topic_name,
                        subject_id,
                        topic_minio_url,
                        topic_mongo_id,
                    )
                    topic_id = row["topic_id"]
                    counts["topic"] += 1
                topic_by_num[topic_num] = topic_id

            lesson_by_key: dict[tuple[int, int], str] = {}
            lesson_ranges_by_topic: dict[int, list[dict[str, Any]]] = {}
            for raw in lessons:
                lesson_num = _as_int(raw.get("lesson_num"), 0)
                topic_num = _as_int(raw.get("topic_num"), 0)
                topic_id = topic_by_num.get(topic_num)
                if lesson_num <= 0 or not topic_id:
                    continue

                lesson_name = str(raw.get("lesson_name") or f"Lesson {lesson_num}").strip()
                lesson_minio_url = (
                    raw.get("lesson_minio_url")
                    or raw.get("lesson_url")
                    or raw.get("minio_url")
                    or None
                )
                lesson_mongo_id = raw.get("mongo_id") or raw.get("lesson_mongo_id") or None
                lesson_start = raw.get("start") or raw.get("start_page")
                lesson_end = raw.get("end") or raw.get("end_page")

                existing_lesson = await conn.fetchrow(
                    "SELECT lesson_id, minio_url, mongo_id FROM lesson WHERE topic_id = $1 AND lesson_num = $2",
                    topic_id,
                    lesson_num,
                )
                if existing_lesson:
                    existing_lesson = dict(existing_lesson)
                    lesson_id = existing_lesson["lesson_id"]
                    # Update lesson assets only when new values are provided
                    if (lesson_minio_url is not None) or (lesson_mongo_id is not None):
                        await conn.execute(
                            "UPDATE lesson SET minio_url = COALESCE(NULLIF($2, ''), minio_url), mongo_id = COALESCE(NULLIF($3, ''), mongo_id), updated_at = NOW() WHERE lesson_id = $1",
                            lesson_id,
                            lesson_minio_url,
                            lesson_mongo_id,
                        )
                else:
                    row = await conn.fetchrow(
                        """
                        INSERT INTO lesson (lesson_num, lesson_name, lesson_type, topic_id, minio_url, mongo_id)
                        VALUES ($1, $2, $3, $4, $5, $6)
                        RETURNING lesson_id
                        """,
                        lesson_num,
                        lesson_name,
                        raw.get("lesson_type"),
                        topic_id,
                        lesson_minio_url,
                        lesson_mongo_id,
                    )
                    lesson_id = row["lesson_id"]
                    counts["lesson"] += 1

                lesson_by_key[(topic_num, lesson_num)] = lesson_id
                if topic_num not in lesson_ranges_by_topic:
                    lesson_ranges_by_topic[topic_num] = []
                lesson_ranges_by_topic[topic_num].append({
                    "lesson_id": lesson_id,
                    "lesson_num": lesson_num,
                    "start": _as_int(lesson_start, 0),
                    "end": _as_int(lesson_end, 0),
                })

            for raw in chunks:
                chunk_num = _as_int(raw.get("chunk_num"), 0)
                lesson_num = _as_int(raw.get("lesson_num"), 0)
                topic_num = _as_int(raw.get("topic_num"), 0)
                if chunk_num <= 0:
                    continue

                lesson_id = lesson_by_key.get((topic_num, lesson_num))
                if not lesson_id:
                    # attempt fallback mapping: map to last lesson in topic if lesson_num is too large
                    available_lessons = sorted([ln for (t, ln) in lesson_by_key.keys() if t == topic_num])
                    if available_lessons:
                        max_lesson = max(available_lessons)
                        if lesson_num > max_lesson:
                            new_lesson_num = max_lesson
                            lesson_id = lesson_by_key.get((topic_num, new_lesson_num))
                            logger.warning(
                                "Remapped chunk topic_num=%s lesson_num=%s to lesson_num=%s",
                                topic_num,
                                lesson_num,
                                new_lesson_num,
                            )
                        else:
                            # map to nearest lesson number by absolute difference
                            new_lesson_num = min(available_lessons, key=lambda ln: abs(ln - lesson_num))
                            lesson_id = lesson_by_key.get((topic_num, new_lesson_num))
                            logger.warning(
                                "Remapped chunk topic_num=%s lesson_num=%s to lesson_num=%s",
                                topic_num,
                                lesson_num,
                                new_lesson_num,
                            )
                    else:
                        logger.warning(
                            "Skipping chunk: no lessons found for topic_num=%s while importing chunk",
                            topic_num,
                        )
                        continue

                if not lesson_id and topic_num in lesson_ranges_by_topic:
                    start = _as_int(raw.get("start"), 0)
                    end = _as_int(raw.get("end"), 0)
                    if start and end:
                        for lesson_range in lesson_ranges_by_topic[topic_num]:
                            if lesson_range["start"] and lesson_range["end"] and lesson_range["start"] <= start and lesson_range["end"] >= end:
                                lesson_id = lesson_range["lesson_id"]
                                logger.warning(
                                    "Mapped chunk by page range to lesson_num=%s for topic_num=%s chunk lesson_num=%s",
                                    lesson_range["lesson_num"],
                                    topic_num,
                                    lesson_num,
                                )
                                break

                if not lesson_id:
                    # still not mapped — skip this chunk but don't abort import
                    logger.warning(
                        "Skipping chunk: cannot map to a lesson after fallback for topic_num=%s lesson_num=%s",
                        topic_num,
                        lesson_num,
                    )
                    continue

                chunk_name = str(raw.get("chunk_name") or f"Chunk {chunk_num}").strip()
                start = raw.get("start")
                end = raw.get("end")
                chunk_des = raw.get("chunk_des")
                if not chunk_des and start is not None and end is not None:
                    chunk_des = f"pages {start}-{end}"

                dup = await conn.fetchrow(
                    "SELECT chunk_id, minio_url, mongo_id FROM chunk WHERE lesson_id = $1 AND chunk_num = $2",
                    lesson_id,
                    chunk_num,
                )
                if dup:
                    dup = dict(dup)
                    # Only update chunk assets when new values provided
                    if (raw.get("chunk_minio_url") is not None) or (raw.get("mongo_id") is not None):
                        await conn.execute(
                            "UPDATE chunk SET minio_url = COALESCE(NULLIF($2, ''), minio_url), mongo_id = COALESCE(NULLIF($3, ''), mongo_id), updated_at = NOW() WHERE chunk_id = $1",
                            dup["chunk_id"],
                            raw.get("chunk_minio_url"),
                            raw.get("mongo_id"),
                        )
                    continue

                await conn.execute(
                    """
                    INSERT INTO chunk (chunk_num, chunk_name, chunk_des, lesson_id, minio_url, mongo_id)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    """,
                    chunk_num,
                    chunk_name,
                    chunk_des,
                    lesson_id,
                    raw.get("chunk_minio_url"),
                    raw.get("mongo_id"),
                )
                counts["chunk"] += 1

    except Exception as exc:
        await ai_pdf_job_service.update_job_status(
            pool,
            job_id,
            status="failed",
            stage="import_postgres",
            message=f"Postgres import failed: {str(exc)}",
        )
        raise

    await ai_pdf_job_service.mark_imported(pool, job_id)

    return {
        "ok": True,
        "job_id": job_id,
        "class_name": class_name,
        "subject_name": subject_name,
        "imported": counts,
        "topic_keys": len(topic_by_num),
        "lesson_keys": len(lesson_by_key),
    }
