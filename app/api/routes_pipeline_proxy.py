# LEGACY: This file belongs to the old external gemini-pdf-pipeline-service flow.
# Current AI PDF flow uses /api/ai-pdf via routes_ai_pdf.py.
# Keep this file only for backward compatibility.

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from asyncpg import Pool

from app.api.routes_pipeline import (
    get_pool,
    pipeline_import_postgres,
    pipeline_upload_and_run,
)
from app.services.pipeline_proxy import proxy_pipeline_request
from app.services import ai_pdf_chunk_service
from app.core.config import get_settings
from minio import Minio
from minio.error import S3Error
from fastapi.responses import StreamingResponse
from urllib.parse import urlparse, unquote

jobs_router = APIRouter(prefix="/api/jobs", tags=["PDF Pipeline Jobs"])
assets_router = APIRouter(prefix="/api/assets", tags=["PDF Pipeline Assets"])
search_pipeline_router = APIRouter(prefix="/api/search", tags=["PDF Pipeline Search"])

_PROXY_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]


@jobs_router.api_route("", methods=_PROXY_METHODS, include_in_schema=False)
@jobs_router.api_route("/", methods=_PROXY_METHODS, include_in_schema=False)
async def proxy_jobs_root(request: Request):
    return await proxy_pipeline_request(request, "/api/jobs")


@jobs_router.api_route("/{path:path}", methods=_PROXY_METHODS, include_in_schema=False)
async def proxy_jobs_path(request: Request, path: str):
    return await proxy_pipeline_request(request, f"/api/jobs/{path}")
 


def _make_minio_client() -> Minio:
    cfg = get_settings()
    endpoint = (cfg.minio_endpoint or "minio:9000").replace("http://", "").replace("https://", "")
    return Minio(endpoint, access_key=cfg.minio_root_user, secret_key=cfg.minio_root_password, secure=cfg.minio_secure)


@assets_router.api_route("", methods=_PROXY_METHODS, include_in_schema=False)
@assets_router.api_route("/", methods=_PROXY_METHODS, include_in_schema=False)
async def proxy_assets_root(request: Request):
    return await proxy_pipeline_request(request, "/api/assets")


@assets_router.get("/preview", include_in_schema=False)
async def assets_preview(object_key: str):
    """Serve preview for a MinIO object_key using local MinIO as a fallback if pipeline is unavailable.

    - If `object_key` is a full URL (http(s)://...), parse bucket/object accordingly.
    - Otherwise assume `object_key` is the object name in the configured bucket.
    """
    cfg = get_settings()
    try:
        # Parse full URL (http://host:port/bucket/object...) if given
        if object_key.startswith("http://") or object_key.startswith("https://"):
            parsed = urlparse(object_key)
            path = unquote(parsed.path.lstrip("/"))
            parts = path.split("/", 1)
            if len(parts) != 2:
                raise ValueError("Invalid MinIO URL for preview")
            bucket_name, object_name = parts[0], parts[1]
        else:
            bucket_name = cfg.minio_bucket
            object_name = object_key.lstrip("/")

        client = _make_minio_client()
        obj = client.get_object(bucket_name, object_name)
        return StreamingResponse(obj.stream(32 * 1024), media_type="application/pdf")
    except S3Error as e:
        raise HTTPException(status_code=404, detail=f"File not found in MinIO: {e}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@assets_router.api_route("/{path:path}", methods=_PROXY_METHODS, include_in_schema=False)
async def proxy_assets_path(request: Request, path: str):
    # Forward asset-related requests to the configured pipeline service.
    # This preserves compatibility for clients expecting /api/assets/*.
    return await proxy_pipeline_request(request, f"/api/assets/{path}")


@search_pipeline_router.api_route("/topic-probe", methods=["GET"], include_in_schema=False)
async def proxy_search_topic_probe(request: Request):
    return await proxy_pipeline_request(request, "/api/search/topic-probe")


# Textbook-only extensions (same paths as proxy but handled by FastAPI first if registered before catch-all)
textbook_router = APIRouter(prefix="/api/jobs", tags=["PDF Pipeline Edu"])


@textbook_router.post("/{job_id}/import-postgres")
async def import_postgres(
    job_id: str,
    background_tasks: BackgroundTasks,
    sync_neo4j: bool = Query(default=True),
    pool: Pool = Depends(get_pool),
):
    return await pipeline_import_postgres(
        job_id,
        background_tasks,
        sync_neo4j=sync_neo4j,
        pool=pool,
    )


@textbook_router.post("/upload-and-run", include_in_schema=True)
async def upload_and_run(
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


@textbook_router.post("/{job_id}/chunks/{chunk_id}/postprocess")
async def postprocess_chunk_endpoint(job_id: str, chunk_id: str, pool: Pool = Depends(get_pool)):
    try:
        return await ai_pdf_chunk_service.postprocess_chunk(pool, job_id, chunk_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
