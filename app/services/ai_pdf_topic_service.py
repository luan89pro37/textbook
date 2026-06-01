from __future__ import annotations

import json
import logging
from typing import Any

import asyncpg

from app.services import ai_pdf_job_service, pdf_service, minio_upload_sync
from app.utils.pdf_splitter import split_pdf_by_pages
from app.services.gemini_service import extract_response_list, format_prompt, gemini_service

logger = logging.getLogger(__name__)


def _json_safe(value):
    if value is None:
        return None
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


def _topic_dict(row: asyncpg.Record) -> dict[str, Any]:
    data = dict(row)
    raw = data.get("raw_data") or {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = {}
    raw = _json_safe(raw) if isinstance(raw, (dict, list)) else raw
    topic_minio_url = data.get("topic_minio_url") or (raw.get("topic_minio_url") if isinstance(raw, dict) else None)
    topic_object_key = data.get("topic_object_key") or (raw.get("topic_object_key") if isinstance(raw, dict) else None)
    return {
        "topic_num": data.get("topic_num"),
        "topic_name": data.get("topic_name"),
        "start": data.get("start_page"),
        "end": data.get("end_page"),
        "raw_heading": _json_safe(data.get("raw_heading")),
        "raw_title": _json_safe(data.get("raw_title")),
        "approved": bool(data.get("approved")),
        "topic_minio_url": topic_minio_url,
        "minio_url": topic_minio_url,
        "topic_object_key": topic_object_key,
        "mongo_id": data.get("mongo_id"),
        "raw_data": _json_safe(data.get("raw_data") or {}),
        "created_at": _json_safe(data.get("created_at")),
        "updated_at": _json_safe(data.get("updated_at")),
        "ai_topic_id": str(data.get("ai_topic_id")),
    }


async def list_topics(pool: asyncpg.Pool, job_id: str) -> dict[str, Any]:
    rows = await pool.fetch(
        """
        SELECT * FROM ai_pdf_topics
        WHERE job_id = $1
        ORDER BY topic_num
        """,
        job_id,
    )
    topics = [_topic_dict(r) for r in rows]
    job = await pool.fetchrow(
        "SELECT topics_approved FROM ai_pdf_jobs WHERE job_id = $1",
        job_id,
    )
    return {
        "ok": True,
        "topics": topics,
        "approved": bool(job["topics_approved"]) if job else False,
        "approved_all": bool(job["topics_approved"]) if job else False,
    }


async def save_topics(pool: asyncpg.Pool, job_id: str, topics: list[dict[str, Any]]) -> dict[str, Any]:
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("DELETE FROM ai_pdf_topics WHERE job_id = $1", job_id)
            for idx, raw in enumerate(topics):
                item = dict(raw)
                topic_num = int(item.get("topic_num") or idx + 1)
                await conn.execute(
                    """
                    INSERT INTO ai_pdf_topics (
                        job_id, topic_num, topic_name, start_page, end_page,
                        raw_heading, raw_title, approved, sort_order, raw_data
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb)
                    """,
                    job_id,
                    topic_num,
                    str(item.get("topic_name") or f"Topic {topic_num}"),
                    item.get("start"),
                    item.get("end"),
                    item.get("raw_heading"),
                    item.get("raw_title"),
                    bool(item.get("approved")),
                    idx,
                    json.dumps(_json_safe(item), ensure_ascii=False),
                )
            await conn.execute(
                "UPDATE ai_pdf_jobs SET topic_count = $2, updated_at = NOW() WHERE job_id = $1",
                job_id,
                len(topics),
            )
    return await list_topics(pool, job_id)


async def _split_topic_pdfs(pool: asyncpg.Pool, job_id: str) -> None:
    key = await ai_pdf_job_service.get_source_object_key(pool, job_id)
    if not key:
        return
    source_bytes = pdf_service.download_bytes(key)
    rows = await pool.fetch(
        "SELECT ai_topic_id, topic_num, start_page, end_page FROM ai_pdf_topics WHERE job_id = $1",
        job_id,
    )
    for row in rows:
        start = row["start_page"]
        end = row["end_page"]
        if not start or not end:
            continue
        try:
            part = split_pdf_by_pages(source_bytes, start, end)
            object_key = pdf_service.job_topic_key(job_id, int(row["topic_num"]))
            url = pdf_service.upload_bytes(object_key, part)
            await pool.execute(
                """
                UPDATE ai_pdf_topics
                SET topic_object_key = $2, topic_minio_url = $3, updated_at = NOW()
                WHERE ai_topic_id = $1
                """,
                row["ai_topic_id"],
                object_key,
                url,
            )
            # Sync metadata into MongoDB (topic doc)
            try:
                res = minio_upload_sync.sync_topic_from_minio(
                    job_id=job_id,
                    topic_num=int(row["topic_num"]),
                    topic_name="",
                    start_page=start,
                    end_page=end,
                    object_key=object_key,
                    minio_url=url,
                )
                mongo_id = res.get("mongo_id") if isinstance(res, dict) else None
                if mongo_id:
                    try:
                        await pool.execute(
                            "UPDATE ai_pdf_topics SET mongo_id = $2, updated_at = NOW() WHERE ai_topic_id = $1",
                            row["ai_topic_id"],
                            mongo_id,
                        )
                    except Exception:
                        logger.exception("Failed to update ai_pdf_topics.mongo_id for job %s topic %s", job_id, row["topic_num"])
            except Exception:
                logger.exception("Failed to sync topic metadata to MongoDB for job %s topic %s", job_id, row["topic_num"])
        except Exception as exc:
            logger.warning("Topic PDF split failed for job %s topic %s: %s", job_id, row["topic_num"], exc)


async def approve_topics(pool: asyncpg.Pool, job_id: str, topics: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if topics:
        await save_topics(pool, job_id, topics)
    await pool.execute(
        "UPDATE ai_pdf_topics SET approved = TRUE WHERE job_id = $1",
        job_id,
    )
    await _split_topic_pdfs(pool, job_id)
    await ai_pdf_job_service.update_job_status(
        pool,
        job_id,
        status="topics_approved",
        stage="topics_approved",
        message="Topics approved",
        topics_approved=True,
    )
    return await list_topics(pool, job_id)


async def extract_topics(pool: asyncpg.Pool, job_id: str) -> None:
    job = await pool.fetchrow("SELECT * FROM ai_pdf_jobs WHERE job_id = $1", job_id)
    if not job:
        raise ValueError("Job not found")
    if not job["source_object_key"]:
        raise ValueError("Job has no source PDF")

    await ai_pdf_job_service.update_job_status(
        pool,
        job_id,
        status="extracting_topics",
        stage="gemini_topics",
        message="Extracting topics with Gemini",
    )

    try:
        pdf_bytes = pdf_service.download_bytes(job["source_object_key"])
        # #region agent log
        from app.core.config import get_settings as _get_settings
        from app.services.gemini_service import _agent_log

        _cfg = _get_settings()
        total_pages = pdf_service.get_page_count(pdf_bytes)
        max_pages = max(1, _cfg.ai_pdf_topic_max_pages)
        if total_pages > max_pages:
            pdf_for_gemini = pdf_service.extract_page_range(pdf_bytes, 1, max_pages)
            toc_note = (
                f"\n\nNote: PDF excerpt is pages 1-{max_pages} of {total_pages} "
                "(table of contents section) for topic extraction."
            )
        else:
            pdf_for_gemini = pdf_bytes
            toc_note = ""
        _agent_log(
            "F",
            "ai_pdf_topic_service.py:extract_topics:pdf_slice",
            "prepared PDF for Gemini topic extraction",
            {
                "job_id": job_id,
                "total_pages": total_pages,
                "max_pages": max_pages,
                "full_bytes_len": len(pdf_bytes),
                "gemini_bytes_len": len(pdf_for_gemini),
            },
        )
        # #endregion
        prompt = format_prompt(
            "topic.prompt",
            book_name=job["book_name"],
            class_name=job["class_name"],
            subject_name=job["subject_name"],
            subject_type=job["subject_type"],
        ) + toc_note
        data = await gemini_service.generate_json(prompt, pdf_bytes=pdf_for_gemini)
        topics = extract_response_list(data, list_key="topics", label="topic")
        if not topics:
            err = data.get("error") if isinstance(data, dict) else None
            raise ValueError(err or "Gemini returned no topics")

        await save_topics(pool, job_id, topics)
        await ai_pdf_job_service.update_job_status(
            pool,
            job_id,
            status=ai_pdf_job_service.REVIEWING_TOPICS,
            stage="review_topics",
            message=f"Extracted {len(topics)} topics",
            topic_count=len(topics),
        )
    except Exception as exc:
        logger.exception("Topic extraction failed for job %s", job_id)
        await ai_pdf_job_service.update_job_status(
            pool,
            job_id,
            status=ai_pdf_job_service.ERROR,
            stage="extract_topics",
            message="Topic extraction failed",
            error_message=str(exc),
        )
        raise
