# LEGACY: This file belongs to the old external gemini-pdf-pipeline-service flow.
# Current AI PDF flow uses /api/ai-pdf via routes_ai_pdf.py.
# Keep this file only for backward compatibility.

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from asyncpg import Pool

from app.core import database
from app.services.pipeline_client import get_pipeline_client
from app.services.pipeline_import_service import import_pipeline_job_to_postgres
from app.services.pg_to_neo_sync import sync_all

router = APIRouter(prefix="/pipeline", tags=["PDF Pipeline (legacy)"])


async def get_pool() -> Pool:
    if database.pool is None:
        raise HTTPException(status_code=503, detail="Database not ready")
    return database.pool


@router.get("/health")
async def pipeline_health():
    """Kiểm tra kết nối tới gemini-pdf-pipeline-service."""
    client = get_pipeline_client()
    payload = await client.health()
    return {
        "ok": True,
        "pipeline_service_url": client.base_url,
        "pipeline": payload,
    }


async def pipeline_import_postgres(
    job_id: str,
    background_tasks: BackgroundTasks,
    *,
    sync_neo4j: bool = True,
    pool: Pool,
) -> dict:
    """Đưa topic/lesson/chunk đã duyệt từ pipeline vào PostgreSQL Edu Platform."""
    try:
        result = await import_pipeline_job_to_postgres(pool, job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if sync_neo4j:
        background_tasks.add_task(sync_all)
        result["neo4j_sync"] = "started_in_background"

    return result


async def pipeline_upload_and_run(
    background_tasks: BackgroundTasks,
    *,
    file: UploadFile,
    book_name: str,
    class_name: str,
    subject_name: str,
    subject_type: str | None,
    enable_keywords: bool,
    enable_kaggle: bool,
    skip_keywords: bool,
    import_postgres: bool,
    import_mongodb: bool,
    sync_neo4j: bool,
    pool: Pool,
) -> dict:
    """Upload PDF → chạy pipeline auto → (tuỳ chọn) import Postgres và/hoặc MongoDB pipeline."""
    content = await file.read()
    client = get_pipeline_client()
    created = await client.create_job(
        filename=file.filename or "source.pdf",
        content=content,
        content_type=file.content_type or "application/pdf",
        book_name=book_name,
        class_name=class_name,
        subject_name=subject_name,
        subject_type=subject_type,
        enable_keywords=enable_keywords,
        enable_kaggle=enable_kaggle,
    )
    job_id = created["job_id"]
    summary = await client.run_until_bundle_ready(job_id, skip_keywords=skip_keywords)

    out: dict = {"ok": True, "created": created, "summary": summary}

    if import_mongodb:
        out["mongo_import"] = await client.import_mongodb(job_id)

    if import_postgres:
        try:
            out["postgres_import"] = await pipeline_import_postgres(
                job_id,
                background_tasks,
                sync_neo4j=sync_neo4j,
                pool=pool,
            )
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
            out["postgres_import"] = {"ok": False, "error": detail}

    return out


@router.post("/jobs/{job_id}/import-postgres")
async def legacy_import_postgres(
    job_id: str,
    background_tasks: BackgroundTasks,
    sync_neo4j: bool = Query(default=True),
    pool: Pool = Depends(get_pool),
):
    return await pipeline_import_postgres(
        job_id, background_tasks, sync_neo4j=sync_neo4j, pool=pool
    )


@router.post("/upload-and-run")
async def legacy_upload_and_run(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    book_name: str = Form(...),
    class_name: str = Form(...),
    subject_name: str = Form(...),
    subject_type: str | None = Form(default=None),
    enable_keywords: bool = Form(default=False),
    enable_kaggle: bool = Form(default=False),
    skip_keywords: bool = Query(default=True),
    import_postgres: bool = Query(default=False),
    import_mongodb: bool = Query(default=False),
    sync_neo4j: bool = Query(default=True),
    pool: Pool = Depends(get_pool),
):
    return await pipeline_upload_and_run(
        background_tasks,
        file=file,
        book_name=book_name,
        class_name=class_name,
        subject_name=subject_name,
        subject_type=subject_type,
        enable_keywords=enable_keywords,
        enable_kaggle=enable_kaggle,
        skip_keywords=skip_keywords,
        import_postgres=import_postgres,
        import_mongodb=import_mongodb,
        sync_neo4j=sync_neo4j,
        pool=pool,
    )
