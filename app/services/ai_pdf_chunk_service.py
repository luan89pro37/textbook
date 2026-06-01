from __future__ import annotations

import json
import logging
import os
from typing import Any
from collections import defaultdict

import asyncpg

import httpx
from datetime import datetime

from app.services import ai_pdf_job_service, ai_pdf_lesson_service, ai_pdf_topic_service, pdf_service, minio_upload_sync
from app.utils.pdf_splitter import split_pdf_by_pages
from pymongo import MongoClient
from app.core.config import get_settings
from app.services.gemini_service import extract_response_list, format_prompt, gemini_service, GeminiQuotaExceededError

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


def _chunk_dict(row: asyncpg.Record) -> dict[str, Any]:
    data = dict(row)
    out: dict[str, Any] = {
        "topic_num": data["topic_num"],
        "lesson_num": data["lesson_num"],
        "chunk_num": data["chunk_num"],
        "chunk_name": data["chunk_name"],
        "start": data.get("start_page"),
        "end": data.get("end_page"),
        "chunk_des": data.get("chunk_des"),
        "approved": bool(data.get("approved")),
        "chunk_object_key": data.get("chunk_object_key"),
        "chunk_minio_url": data.get("chunk_minio_url"),
        "minio_url": data.get("chunk_minio_url"),
        "mongo_id": data.get("mongo_id"),
        "created_at": _json_safe(data.get("created_at")),
        "updated_at": _json_safe(data.get("updated_at")),
        "chunk_id": str(data["ai_chunk_id"]),
        "id": str(data["ai_chunk_id"]),
    }

    # Try to enrich with MongoDB postprocess metadata if present
    try:
        cfg = get_settings()
        client = MongoClient(cfg.mongo_uri)
        db = client[cfg.mongo_db]
        coll = db["chunk"]
        doc = coll.find_one({"ai_chunk_id": str(data["ai_chunk_id"])})
        if doc:
            out["postprocess_status"] = doc.get("postprocess_status")
            out["postprocessed_pdf_minio_key"] = doc.get("postprocessed_pdf_minio_key") or doc.get("postprocessed_pdf_key")
            out["postprocessed_minio_url"] = doc.get("postprocessed_minio_url") or doc.get("postprocessed_minio_key") or doc.get("postprocessed_minio_url")
            out["ocr_text"] = doc.get("ocr_text")
            out["cutline_info"] = doc.get("cutline_info")
            out["mongo_id"] = str(doc.get("_id"))
            # convert any datetime values from Mongo doc to ISO
            if doc.get("created_at"):
                out["created_at"] = _json_safe(doc.get("created_at"))
            if doc.get("updated_at"):
                out["updated_at"] = _json_safe(doc.get("updated_at"))
    except Exception:
        logger.debug("Could not read chunk postprocess metadata from MongoDB", exc_info=True)
    finally:
        try:
            client.close()
        except Exception:
            pass

    return out


def _to_int(val: Any) -> int | None:
    try:
        if val is None:
            return None
        return int(val)
    except Exception:
        return None


def normalize_chunks(raw_chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize and validate chunk dicts from Gemini.

    - map `name` -> `chunk_name`
    - ensure `lesson_num` is int
    - assign `chunk_num` sequentially per lesson when missing
    - convert `start`/`end` to ints
    - swap start/end if end < start
    - skip chunks missing start/end after conversion
    """
    if not isinstance(raw_chunks, list):
        raise ValueError("Chunks payload is not a list")

    processed: list[dict[str, Any]] = []
    # first pass: normalize keys and ensure lesson_num
    for raw in raw_chunks:
        item = dict(raw or {})
        if "name" in item and "chunk_name" not in item:
            item["chunk_name"] = item.get("name")
        lesson_num = _to_int(item.get("lesson_num") or item.get("lesson") or 1) or 1
        item["lesson_num"] = lesson_num
        processed.append(item)

    # second pass: assign chunk_num per lesson and normalize pages
    out: list[dict[str, Any]] = []
    lesson_counters: dict[int, int] = defaultdict(int)
    for item in processed:
        lesson_num = int(item.get("lesson_num") or 1)

        # chunk_num
        raw_chunk_num = item.get("chunk_num")
        if raw_chunk_num is None:
            lesson_counters[lesson_num] += 1
            chunk_num = lesson_counters[lesson_num]
        else:
            try:
                chunk_num = int(raw_chunk_num)
            except Exception:
                lesson_counters[lesson_num] += 1
                chunk_num = lesson_counters[lesson_num]
            lesson_counters[lesson_num] = max(lesson_counters[lesson_num], chunk_num)
        item["chunk_num"] = chunk_num

        # chunk_name fallback
        item["chunk_name"] = str(item.get("chunk_name") or item.get("title") or f"Chunk {chunk_num}")

        # start/end normalization (support several key variants)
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

        item["start"] = start
        item["end"] = end

        if start is None or end is None:
            logger.warning("Skipping chunk missing start/end: lesson=%s chunk=%s name=%s", lesson_num, chunk_num, item.get("chunk_name"))
            continue

        if end < start:
            logger.warning(
                "Chunk end < start; swapping values lesson=%s chunk=%s name=%s start=%s end=%s",
                lesson_num,
                chunk_num,
                item.get("chunk_name"),
                start,
                end,
            )
            item["start"], item["end"] = min(start, end), max(start, end)

        out.append(item)

    if not out:
        raise ValueError("Gemini did not return any valid chunks after normalization")
    return out


async def list_chunks(pool: asyncpg.Pool, job_id: str) -> dict[str, Any]:
    rows = await pool.fetch(
        """
        SELECT * FROM ai_pdf_chunks
        WHERE job_id = $1
        ORDER BY lesson_num, chunk_num
        """,
        job_id,
    )
    chunks = [_chunk_dict(r) for r in rows]
    job = await pool.fetchrow(
        "SELECT chunks_approved FROM ai_pdf_jobs WHERE job_id = $1",
        job_id,
    )
    return {
        "ok": True,
        "chunks": chunks,
        "approved": bool(job["chunks_approved"]) if job else False,
        "approved_all": bool(job["chunks_approved"]) if job else False,
    }


async def save_chunks(pool: asyncpg.Pool, job_id: str, chunks: list[dict[str, Any]]) -> dict[str, Any]:
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("DELETE FROM ai_pdf_chunks WHERE job_id = $1", job_id)
            for idx, raw in enumerate(chunks):
                item = dict(raw)
                await conn.execute(
                    """
                    INSERT INTO ai_pdf_chunks (
                        job_id, topic_num, lesson_num, chunk_num, chunk_name,
                        start_page, end_page, chunk_des, approved, sort_order, raw_data
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb)
                    """,
                    job_id,
                    int(item.get("topic_num") or 1),
                    int(item.get("lesson_num") or 1),
                    int(item.get("chunk_num") or idx + 1),
                    str(item.get("chunk_name") or f"Chunk {idx + 1}"),
                    item.get("start"),
                    item.get("end"),
                    item.get("chunk_des"),
                    bool(item.get("approved")),
                    idx,
                    json.dumps(_json_safe(item), ensure_ascii=False),
                )
            await conn.execute(
                "UPDATE ai_pdf_jobs SET chunk_count = $2, updated_at = NOW() WHERE job_id = $1",
                job_id,
                len(chunks),
            )
    return await list_chunks(pool, job_id)


async def _split_chunk_pdfs(pool: asyncpg.Pool, job_id: str) -> None:
    key = await ai_pdf_job_service.get_source_object_key(pool, job_id)
    if not key:
        return
    source_bytes = pdf_service.download_bytes(key)
    rows = await pool.fetch(
        """
        SELECT ai_chunk_id, topic_num, lesson_num, chunk_num, start_page, end_page
        FROM ai_pdf_chunks WHERE job_id = $1
        """,
        job_id,
    )
    for row in rows:
        data = dict(row)
        start = data.get("start_page")
        end = data.get("end_page")
        if not start or not end:
            continue
        try:
            part = split_pdf_by_pages(source_bytes, start, end)
            object_key = pdf_service.job_chunk_key(
                job_id,
                int(data.get("topic_num") or 0),
                int(data.get("lesson_num") or 0),
                int(data.get("chunk_num") or 0),
            )
            url = pdf_service.upload_bytes(object_key, part)
            await pool.execute(
                """
                UPDATE ai_pdf_chunks
                SET chunk_object_key = $2, chunk_minio_url = $3, updated_at = NOW()
                WHERE ai_chunk_id = $1
                """,
                row["ai_chunk_id"],
                object_key,
                url,
            )
            # Sync into MongoDB and mark postprocess pending
            try:
                res = minio_upload_sync.sync_chunk_from_minio(
                    ai_chunk_id=str(data["ai_chunk_id"]),
                    job_id=job_id,
                    topic_num=int(data.get("topic_num") or 0),
                    lesson_num=int(data.get("lesson_num") or 0),
                    chunk_num=int(data.get("chunk_num") or 0),
                    chunk_name="",
                    object_key=object_key,
                    minio_url=url,
                    postprocess_status="pending",
                )
                mongo_id = res.get("mongo_id") if isinstance(res, dict) else None
                if mongo_id:
                    try:
                        await pool.execute(
                            "UPDATE ai_pdf_chunks SET mongo_id = $2, updated_at = NOW() WHERE ai_chunk_id = $1",
                            row["ai_chunk_id"],
                            mongo_id,
                        )
                    except Exception:
                        logger.exception("Failed to update ai_pdf_chunks.mongo_id for job %s lesson %s chunk %s", job_id, data.get("lesson_num"), data.get("chunk_num"))            
            except Exception:
                logger.exception("Failed to sync chunk metadata to MongoDB for job %s lesson %s chunk %s", job_id, data.get("lesson_num"), data.get("chunk_num"))            
        except Exception as exc:
            logger.warning(
                "Chunk PDF split failed job=%s lesson=%s chunk=%s: %s",
                job_id,
                data.get("lesson_num"),
                data.get("chunk_num"),
                exc,
            )


async def approve_chunks(
    pool: asyncpg.Pool,
    job_id: str,
    chunks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    job = await pool.fetchrow("SELECT lessons_approved FROM ai_pdf_jobs WHERE job_id = $1", job_id)
    if not job or not job["lessons_approved"]:
        raise ValueError("Approve lessons before approving chunks")

    if chunks:
        await save_chunks(pool, job_id, chunks)
    await pool.execute(
        "UPDATE ai_pdf_chunks SET approved = TRUE WHERE job_id = $1",
        job_id,
    )
    await _split_chunk_pdfs(pool, job_id)
    await ai_pdf_job_service.update_job_status(
        pool,
        job_id,
        status="chunks_approved",
        stage="chunks_approved",
        message="Chunks approved",
        chunks_approved=True,
    )
    # Dispatch postprocess tasks in background for newly approved chunks
    try:
        import asyncio

        asyncio.create_task(_dispatch_postprocess_tasks(job_id))
    except Exception:
        logger.exception("Failed to schedule postprocess dispatch for job %s", job_id)

    return await list_chunks(pool, job_id)


async def _dispatch_postprocess_tasks(job_id: str) -> None:
    """Find pending chunk documents in MongoDB for the job and call the external postprocess service.

    This is fire-and-forget and logs successes/failures. When the external service
    returns success=true we update the MongoDB chunk document with postprocessed keys
    and metadata fields as requested.
    """
    cfg = get_settings()
    env_url = os.getenv("KAGGLE_SERVICE_URL")
    if not env_url:
        logger.info("KAGGLE_SERVICE_URL not set; skipping postprocess dispatch for job %s", job_id)
        return

    base = env_url.rstrip("/")
    if "/postprocess" in base:
        url = base
    else:
        url = f"{base}/postprocess/chunk"

    client = None
    try:
        client = MongoClient(cfg.mongo_uri)
        coll = client[cfg.mongo_db]["chunk"]
        docs = list(coll.find({"job_id": job_id, "postprocess_status": {"$ne": "done"}}))
        for doc in docs:
            chunk_id = str(doc.get("ai_chunk_id") or doc.get("ai_chunk_id"))
            payload = {
                "chunk_id": chunk_id,
                "job_id": job_id,
                "pdf_minio_key": doc.get("pdf_minio_key"),
                "pdf_url": doc.get("minio_url"),
                "metadata": {
                    "topic_num": doc.get("topic_num"),
                    "lesson_num": doc.get("lesson_num"),
                    "chunk_num": doc.get("chunk_num"),
                    "chunk_name": doc.get("chunk_name"),
                },
            }

            logger.info("Calling postprocess URL %s for chunk=%s payload=%s", url, chunk_id, {"chunk_id": chunk_id, "job_id": job_id, "pdf_minio_key": payload.get("pdf_minio_key")})

            try:
                timeout = httpx.Timeout(120.0, connect=5.0)
                async with httpx.AsyncClient(timeout=timeout) as http_client:
                    resp = await http_client.post(url, json=payload)

                logger.info("Postprocess response for chunk=%s status=%s body=%s", chunk_id, resp.status_code, resp.text)
                j = None
                try:
                    j = resp.json()
                except Exception:
                    pass

                if resp.status_code == 200 and isinstance(j, dict) and j.get("success") is True:
                    set_update = {"postprocess_status": "done"}
                    if j.get("postprocessed_pdf_minio_key"):
                        set_update["postprocessed_pdf_minio_key"] = j.get("postprocessed_pdf_minio_key")
                    if j.get("postprocessed_minio_url"):
                        set_update["postprocessed_minio_url"] = j.get("postprocessed_minio_url")

                    # metadata fields
                    if j.get("postprocess_engine"):
                        set_update["metadata.postprocess_engine"] = j.get("postprocess_engine")
                    if j.get("ocr_status"):
                        set_update["metadata.ocr_status"] = j.get("ocr_status")
                    set_update["metadata.processed_at"] = datetime.utcnow().isoformat()

                    coll.update_one({"ai_chunk_id": chunk_id}, {"$set": set_update}, upsert=False)
                    logger.info("MongoDB updated chunk %s with postprocess results", chunk_id)
                else:
                    logger.warning("Postprocess service did not return success for chunk %s; response=%s", chunk_id, resp.text)
            except Exception:
                logger.exception("Failed to call postprocess service for chunk %s", chunk_id)
    except Exception:
        logger.exception("Failed to dispatch postprocess tasks for job %s", job_id)
    finally:
        try:
            if client:
                client.close()
        except Exception:
            pass


async def postprocess_chunk(pool: asyncpg.Pool, job_id: str, chunk_id: str) -> dict[str, Any]:
    """Run Kaggle postprocess for a single approved chunk, upload result to MinIO, and update MongoDB."""
    row = await pool.fetchrow("SELECT * FROM ai_pdf_chunks WHERE ai_chunk_id = $1 AND job_id = $2", chunk_id, job_id)
    if not row:
        raise ValueError("Chunk not found")
    data = dict(row)
    if not data.get("approved"):
        raise ValueError("Chunk must be approved before postprocess")

    # Get chunk bytes
    chunk_bytes: bytes | None = None
    if data.get("chunk_object_key"):
        try:
            chunk_bytes = pdf_service.download_bytes(data["chunk_object_key"])
        except Exception as exc:
            logger.exception("Failed to download chunk object %s: %s", data.get("chunk_object_key"), exc)
            raise
    else:
        start = data.get("start_page")
        end = data.get("end_page")
        if not start or not end:
            raise ValueError("Chunk has no source pages to postprocess")
        source_key = await ai_pdf_job_service.get_source_object_key(pool, job_id)
        if not source_key:
            raise ValueError("Job source PDF not available")
        source_bytes = pdf_service.download_bytes(source_key)
        chunk_bytes = split_pdf_by_pages(source_bytes, int(start), int(end))

    # Call kaggle postprocess service
    try:
        from app.services.kaggle_service import postprocess_chunk as _kaggle_post

        result = await _kaggle_post(job_id, chunk_id, chunk_bytes)
    except Exception as exc:
        logger.exception("Kaggle postprocess failed for chunk %s: %s", chunk_id, exc)
        raise

    post_bytes = result.get("postprocessed_pdf_bytes")
    ocr_text = result.get("ocr_text")
    cutline_info = result.get("cutline_info")

    if not post_bytes:
        raise ValueError("Kaggle postprocess returned no PDF bytes")

    # Upload postprocessed PDF
    lesson_num = int(data.get("lesson_num") or 0)
    chunk_num = int(data.get("chunk_num") or 0)
    topic_num = int(data.get("topic_num") or 0)
    post_key = f"ai-pdf/{job_id}/chunks/postprocessed/topic_{topic_num:02d}_lesson_{lesson_num:02d}_chunk_{chunk_num:02d}.pdf"
    try:
        post_url = pdf_service.upload_bytes(post_key, post_bytes)
    except Exception as exc:
        logger.exception("Failed to upload postprocessed PDF for chunk %s: %s", chunk_id, exc)
        raise

    # Update MongoDB chunk document
    try:
        cfg = get_settings()
        client = MongoClient(cfg.mongo_uri)
        db = client[cfg.mongo_db]
        coll = db["chunk"]
        update_doc = {
            "$set": {
                "postprocess_status": "done",
                "postprocessed_pdf_minio_key": post_key,
                "postprocessed_minio_url": post_url,
                "ocr_text": ocr_text,
                "cutline_info": cutline_info,
                "updated_at": __import__("datetime").datetime.utcnow(),
            }
        }
        coll.update_one({"ai_chunk_id": str(chunk_id)}, update_doc, upsert=True)
    finally:
        try:
            client.close()
        except Exception:
            pass

    return {"ok": True, "postprocessed_minio_url": post_url}


def _agent_log(hypothesis_id: str, location: str, message: str, data: dict | None = None) -> None:
    # #region agent log
    import json
    import time
    from pathlib import Path

    from app.core.config import PROJECT_ROOT

    try:
        payload = {
            "sessionId": "e218d5",
            "hypothesisId": hypothesis_id,
            "location": location,
            "message": message,
            "data": data or {},
            "timestamp": int(time.time() * 1000),
        }
        with (PROJECT_ROOT / "debug-e218d5.log").open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        pass
    # #endregion


async def extract_chunks(pool: asyncpg.Pool, job_id: str) -> None:
    job = await pool.fetchrow("SELECT * FROM ai_pdf_jobs WHERE job_id = $1", job_id)
    if not job:
        raise ValueError("Job not found")
    if not job["lessons_approved"]:
        raise ValueError("Lessons must be approved before extracting chunks")

    lesson_count = await pool.fetchval(
        "SELECT COUNT(*)::int FROM ai_pdf_lessons WHERE job_id = $1",
        job_id,
    )
    if not lesson_count:
        raise ValueError("No lessons found — extract and approve lessons before extracting chunks")

    await ai_pdf_job_service.update_job_status(
        pool,
        job_id,
        status="extracting_chunks",
        stage="gemini_chunks",
        message="Extracting chunks with Gemini",
    )

    try:
        lessons_payload = await ai_pdf_lesson_service.list_lessons(pool, job_id)
        topics_payload = await ai_pdf_topic_service.list_topics(pool, job_id)
        # #region agent log
        _agent_log(
            "E",
            "ai_pdf_chunk_service.py:extract_chunks:payload_types",
            "lessons/topics payload shapes",
            {
                "lessons_payload_type": type(lessons_payload).__name__,
                "topics_payload_type": type(topics_payload).__name__,
            },
        )
        # #endregion
        lessons = lessons_payload.get("lessons") or []
        topics = topics_payload.get("topics") or []
        # #region agent log
        _agent_log(
            "C",
            "ai_pdf_chunk_service.py:extract_chunks:list_shapes",
            "lessons/topics list element types",
            {
                "lessons_len": len(lessons),
                "topics_len": len(topics),
                "first_lesson_type": type(lessons[0]).__name__ if lessons else None,
                "first_topic_type": type(topics[0]).__name__ if topics else None,
            },
        )
        # #endregion
        if not topics:
            raise ValueError("No topics found for chunk extraction")

        source_bytes: bytes | None = None
        all_chunks: list[dict[str, Any]] = []

        for topic in topics:
            topic_num = int(topic.get("topic_num") or 0)
            topic_lessons = [l for l in lessons if int(l.get("topic_num") or 0) == topic_num]
            if not topic_lessons:
                continue

            row = await pool.fetchrow(
                """
                SELECT topic_object_key, start_page, end_page
                FROM ai_pdf_topics
                WHERE job_id = $1 AND topic_num = $2
                """,
                job_id,
                topic_num,
            )
            if row and row["topic_object_key"]:
                topic_pdf = pdf_service.download_bytes(row["topic_object_key"])
            else:
                start = int(topic.get("start") or (row["start_page"] if row else None) or 1)
                end = int(topic.get("end") or (row["end_page"] if row else None) or start)
                if source_bytes is None:
                    source_bytes = pdf_service.download_bytes(job["source_object_key"])
                topic_pdf = pdf_service.extract_page_range(source_bytes, start, end)

            topics_json = json.dumps([topic], ensure_ascii=False)

            # Batch lessons for this topic and call Gemini once per topic
            lessons_json = json.dumps(topic_lessons, ensure_ascii=False)
            prompt = format_prompt(
                "chunk.prompt",
                book_name=job["book_name"],
                class_name=job["class_name"],
                subject_name=job["subject_name"],
                lessons_json=lessons_json,
                topics_json=topics_json,
            )
            prompt = (
                f"{prompt}\n\nScope: Provide chunks for ALL lessons in this topic (topic_num={topic_num}). "
                "Return chunk objects with a `lesson_num` field when possible. "
                "Use the attached topic PDF for page ranges."
            )

            # #region agent log
            _agent_log(
                "C",
                "ai_pdf_chunk_service.py:extract_chunks:pre_gemini",
                "topic chunk extraction",
                {
                    "job_id": job_id,
                    "topic_num": topic_num,
                    "lesson_count": len(topic_lessons),
                    "topic_pdf_bytes_len": len(topic_pdf),
                },
            )
            # #endregion

            try:
                data = await gemini_service.generate_chunks_json(prompt, pdf_bytes=topic_pdf)
            except GeminiQuotaExceededError as exc:
                # Surface a clear quota error in the job status for the frontend
                await ai_pdf_job_service.update_job_status(
                    pool,
                    job_id,
                    status=ai_pdf_job_service.ERROR,
                    stage="extract_chunks",
                    message="Chunk extraction failed due to Gemini quota",
                    error_message=str(exc),
                )
                # re-raise so background task/logging behave as before
                raise

            # #region agent log
            _agent_log(
                "A",
                "ai_pdf_chunk_service.py:extract_chunks:gemini_parsed",
                "generate_chunks_json return type",
                {
                    "topic_num": topic_num,
                    "result_type": type(data).__name__,
                    "result_keys": list(data.keys()) if isinstance(data, dict) else None,
                },
            )
            # #endregion

            topic_chunks = extract_response_list(data, list_key="chunks", label="chunk")

            # Fetch lesson raw_data (to try infer lesson_num for chunks missing it)
            lesson_rows = await pool.fetch(
                "SELECT lesson_num, raw_data FROM ai_pdf_lessons WHERE job_id = $1 AND topic_num = $2",
                job_id,
                topic_num,
            )
            lesson_ranges: dict[int, tuple[int | None, int | None]] = {}
            for lr in lesson_rows:
                raw = lr.get("raw_data") or {}
                if isinstance(raw, str):
                    try:
                        raw = json.loads(raw)
                    except Exception:
                        raw = {}
                start_page = raw.get("start") or raw.get("start_page")
                end_page = raw.get("end") or raw.get("end_page")
                lesson_ranges[int(lr.get("lesson_num") or 0)] = (
                    int(start_page) if start_page is not None else None,
                    int(end_page) if end_page is not None else None,
                )

            # #region agent log
            _agent_log(
                "B",
                "ai_pdf_chunk_service.py:extract_chunks:chunks_shape",
                "topic_chunks container shape",
                {
                    "topic_num": topic_num,
                    "topic_chunks_len": len(topic_chunks),
                },
            )
            # #endregion

            for raw in topic_chunks:
                item = dict(raw)
                # enforce topic and safe lesson mapping — do not trust Gemini topic/lesson fields
                item["topic_num"] = topic_num

                # build valid lesson numbers for this topic
                valid_lesson_nums = [int(l.get("lesson_num") or 0) for l in topic_lessons if int(l.get("lesson_num") or 0) > 0]
                if not valid_lesson_nums:
                    logger.warning("No lessons found for topic %s while mapping chunks; skipping chunk", topic_num)
                    continue

                provided_lesson = _to_int(item.get("lesson_num"))
                start_page = None
                try:
                    start_page = int(item.get("start")) if item.get("start") is not None else None
                except Exception:
                    start_page = None

                mapped_lesson: int | None = None

                # If Gemini provided a lesson and it's valid, accept it
                if provided_lesson and provided_lesson in valid_lesson_nums:
                    mapped_lesson = provided_lesson

                # Try mapping by page ranges
                if mapped_lesson is None and start_page is not None:
                    for ln, (ls, le) in lesson_ranges.items():
                        if ln in valid_lesson_nums and ls is not None and le is not None and ls <= start_page <= le:
                            mapped_lesson = ln
                            break

                # If still not mapped, use numeric proximity or fallback to first lesson
                if mapped_lesson is None:
                    if provided_lesson:
                        # pick nearest lesson number by absolute difference
                        mapped_lesson = min(valid_lesson_nums, key=lambda n: abs(n - provided_lesson))
                        logger.warning(
                            "Remapped chunk topic_num=%s lesson_num=%s to lesson_num=%s",
                            topic_num,
                            provided_lesson,
                            mapped_lesson,
                        )
                    else:
                        # infer from start page proximity if possible
                        if start_page is not None:
                            distances: list[tuple[int, int]] = []
                            for ln in valid_lesson_nums:
                                ls, _ = lesson_ranges.get(ln, (None, None))
                                if ls is not None:
                                    distances.append((abs(start_page - ls), ln))
                            if distances:
                                _, mapped_lesson = min(distances)
                        if mapped_lesson is None:
                            mapped_lesson = valid_lesson_nums[0]
                            logger.warning(
                                "Mapped chunk for topic_num=%s to lesson_num=%s (fallback)",
                                topic_num,
                                mapped_lesson,
                            )

                if mapped_lesson is None or mapped_lesson not in valid_lesson_nums:
                    logger.warning(
                        "Skipping chunk — could not map to any lesson for topic %s chunk=%s",
                        topic_num,
                        item.get("chunk_name"),
                    )
                    continue

                item["lesson_num"] = int(mapped_lesson)
                all_chunks.append(item)

            # #region agent log
            _agent_log(
                "E",
                "ai_pdf_chunk_service.py:extract_chunks:post_gemini",
                "topic chunk result",
                {
                    "topic_num": topic_num,
                    "chunk_count": len(topic_chunks),
                },
            )
            # #endregion

        if not all_chunks:
            raise ValueError("Gemini returned no chunks for any topic")

        # Normalize and validate chunks before saving
        normalized_chunks = normalize_chunks(all_chunks)
        await save_chunks(pool, job_id, normalized_chunks)
        await ai_pdf_job_service.update_job_status(
            pool,
            job_id,
            status=ai_pdf_job_service.REVIEWING_CHUNKS,
            stage="review_chunks",
            message=f"Extracted {len(normalized_chunks)} chunks",
            chunk_count=len(normalized_chunks),
        )
    except Exception as exc:
        # #region agent log
        _agent_log(
            "ALL",
            "ai_pdf_chunk_service.py:extract_chunks:exception",
            "chunk extraction failed",
            {"job_id": job_id, "exc_type": type(exc).__name__, "exc_msg": str(exc)[:500]},
        )
        # #endregion
        logger.exception("Chunk extraction failed for job %s", job_id)
        await ai_pdf_job_service.update_job_status(
            pool,
            job_id,
            status=ai_pdf_job_service.ERROR,
            stage="extract_chunks",
            message="Chunk extraction failed",
            error_message=str(exc),
        )
        raise
