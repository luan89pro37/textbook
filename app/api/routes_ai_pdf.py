from __future__ import annotations

import logging

from asyncpg import Pool
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.core import database
from app.models.ai_pdf_models import (
    AiPdfChunksPayload,
    AiPdfGenericResponse,
    AiPdfImportResponse,
    AiPdfJobResponse,
    AiPdfLessonsPayload,
    AiPdfStatusResponse,
    AiPdfTopicsPayload,
)
from app.services import (
    ai_pdf_chunk_service,
    ai_pdf_import_service,
    ai_pdf_job_service,
    ai_pdf_lesson_service,
    ai_pdf_topic_service,
    pdf_service,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai-pdf", tags=["AI PDF"])


async def get_pool() -> Pool:
    if database.pool is None:
        raise HTTPException(status_code=503, detail="Database not ready")
    return database.pool


def _ensure_job(job: AiPdfJobResponse | None, job_id: str) -> AiPdfJobResponse:
    if not job:
        raise HTTPException(status_code=404, detail="AI PDF job not found")
    return job


@router.get("/jobs", response_model=list[AiPdfJobResponse])
async def list_jobs(pool: Pool = Depends(get_pool)):
    return await ai_pdf_job_service.list_jobs(pool)


@router.post("/jobs", response_model=AiPdfJobResponse, status_code=201)
async def create_job(
    file: UploadFile = File(...),
    book_name: str = Form(...),
    class_name: str = Form(...),
    subject_name: str = Form(...),
    subject_type: str = Form("schoolbook"),
    pool: Pool = Depends(get_pool),
):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty PDF file")
    filename = file.filename or "source.pdf"
    return await ai_pdf_job_service.create_job(
        pool,
        book_name=book_name.strip(),
        class_name=class_name.strip(),
        subject_name=subject_name.strip(),
        subject_type=(subject_type or "schoolbook").strip(),
        pdf_bytes=content,
        filename=filename,
    )


@router.get("/jobs/{job_id}", response_model=AiPdfJobResponse)
async def get_job(job_id: str, pool: Pool = Depends(get_pool)):
    return _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)


@router.get("/jobs/{job_id}/status", response_model=AiPdfStatusResponse)
async def get_status(job_id: str, pool: Pool = Depends(get_pool)):
    status = await ai_pdf_job_service.get_status(pool, job_id)
    if not status:
        raise HTTPException(status_code=404, detail="AI PDF job not found")
    return status


@router.get("/jobs/{job_id}/source/preview")
async def preview_source(job_id: str, pool: Pool = Depends(get_pool)):
    key = await ai_pdf_job_service.get_source_object_key(pool, job_id)
    if not key:
        raise HTTPException(status_code=404, detail="Source PDF not found")
    return StreamingResponse(
        pdf_service.stream_object(key),
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="source.pdf"'},
    )


@router.get("/jobs/{job_id}/topics/{topic_num}/preview")
async def preview_topic(job_id: str, topic_num: int, pool: Pool = Depends(get_pool)):
    row = await pool.fetchrow(
        """
        SELECT topic_object_key FROM ai_pdf_topics
        WHERE job_id = $1 AND topic_num = $2
        """,
        job_id,
        topic_num,
    )
    if not row or not row["topic_object_key"]:
        raise HTTPException(status_code=404, detail="Topic PDF preview not available")
    return StreamingResponse(
        pdf_service.stream_object(row["topic_object_key"]),
        media_type="application/pdf",
    )


async def _bg_extract_topics(job_id: str) -> None:
    pool = database.pool
    if pool is None:
        return
    try:
        await ai_pdf_topic_service.extract_topics(pool, job_id)
    except Exception:
        logger.exception("Background topic extraction failed for job %s", job_id)


async def _bg_extract_lessons(job_id: str) -> None:
    pool = database.pool
    if pool is None:
        return
    try:
        await ai_pdf_lesson_service.extract_lessons(pool, job_id)
    except Exception:
        logger.exception("Background lesson extraction failed for job %s", job_id)


async def _bg_extract_chunks(job_id: str) -> None:
    pool = database.pool
    if pool is None:
        return
    try:
        await ai_pdf_chunk_service.extract_chunks(pool, job_id)
    except Exception:
        logger.exception("Background chunk extraction failed for job %s", job_id)


@router.post("/jobs/{job_id}/extract/topics", response_model=AiPdfGenericResponse)
async def extract_topics(
    job_id: str,
    background_tasks: BackgroundTasks,
    pool: Pool = Depends(get_pool),
):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    background_tasks.add_task(_bg_extract_topics, job_id)
    return AiPdfGenericResponse(ok=True, message="Topic extraction started")


@router.get("/jobs/{job_id}/topics")
async def get_topics(job_id: str, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    return await ai_pdf_topic_service.list_topics(pool, job_id)


@router.put("/jobs/{job_id}/topics")
async def save_topics(job_id: str, body: AiPdfTopicsPayload, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    topics = [t.model_dump() for t in body.topics]
    return await ai_pdf_topic_service.save_topics(pool, job_id, topics)


@router.post("/jobs/{job_id}/topics/approve")
async def approve_topics(job_id: str, body: AiPdfTopicsPayload | None = None, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    topics = [t.model_dump() for t in body.topics] if body else None
    return await ai_pdf_topic_service.approve_topics(pool, job_id, topics)


@router.post("/jobs/{job_id}/extract/lessons", response_model=AiPdfGenericResponse)
async def extract_lessons(
    job_id: str,
    background_tasks: BackgroundTasks,
    pool: Pool = Depends(get_pool),
):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    background_tasks.add_task(_bg_extract_lessons, job_id)
    return AiPdfGenericResponse(ok=True, message="Lesson extraction started")


@router.get("/jobs/{job_id}/lessons")
async def get_lessons(job_id: str, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    return await ai_pdf_lesson_service.list_lessons(pool, job_id)


@router.put("/jobs/{job_id}/lessons")
async def save_lessons(job_id: str, body: AiPdfLessonsPayload, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    lessons = [l.model_dump() for l in body.lessons]
    return await ai_pdf_lesson_service.save_lessons(pool, job_id, lessons)


@router.post("/jobs/{job_id}/lessons/approve")
async def approve_lessons(job_id: str, body: AiPdfLessonsPayload | None = None, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    lessons = [l.model_dump() for l in body.lessons] if body else None
    try:
        return await ai_pdf_lesson_service.approve_lessons(pool, job_id, lessons)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/jobs/{job_id}/lessons/repair")
async def repair_lessons(job_id: str, pool: Pool = Depends(get_pool)):
    """Repair lessons missing minio_url and/or mongo_id by running PDF split and MongoDB sync."""
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    try:
        return await ai_pdf_lesson_service.repair_lessons_missing_assets(pool, job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/jobs/{job_id}/extract/chunks", response_model=AiPdfGenericResponse)
async def extract_chunks(
    job_id: str,
    background_tasks: BackgroundTasks,
    pool: Pool = Depends(get_pool),
):
    job = _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    # Immediate validation: lessons must be approved before starting extraction
    if not job.lessons_approved:
        raise HTTPException(status_code=400, detail="Approve lessons before extracting chunks")
    background_tasks.add_task(_bg_extract_chunks, job_id)
    return AiPdfGenericResponse(ok=True, message="Chunk extraction started")


@router.get("/jobs/{job_id}/chunks")
async def get_chunks(job_id: str, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    return await ai_pdf_chunk_service.list_chunks(pool, job_id)


@router.put("/jobs/{job_id}/chunks")
async def save_chunks(job_id: str, body: AiPdfChunksPayload, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    chunks = [c.model_dump() for c in body.chunks]
    return await ai_pdf_chunk_service.save_chunks(pool, job_id, chunks)


@router.post("/jobs/{job_id}/chunks/approve")
async def approve_chunks(job_id: str, body: AiPdfChunksPayload | None = None, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    chunks = [c.model_dump() for c in body.chunks] if body else None
    try:
        return await ai_pdf_chunk_service.approve_chunks(pool, job_id, chunks)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/jobs/{job_id}/import-postgres", response_model=AiPdfImportResponse)
async def import_postgres(job_id: str, pool: Pool = Depends(get_pool)):
    _ensure_job(await ai_pdf_job_service.get_job(pool, job_id), job_id)
    try:
        result = await ai_pdf_import_service.import_job_to_postgres(pool, job_id)
        return AiPdfImportResponse(**result)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
