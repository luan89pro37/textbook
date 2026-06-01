from urllib.parse import urlparse, unquote
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from minio import Minio
from minio.error import S3Error

from app.core.database import get_pg_pool
from app.core.config import get_settings


router = APIRouter(prefix="/files", tags=["Files"])


def get_minio_client() -> Minio:
    cfg = get_settings()
    endpoint = cfg.minio_endpoint or "minio:9000"
    access_key = cfg.minio_root_user or "minioadmin"
    secret_key = cfg.minio_root_password or "minioadmin"
    secure = cfg.minio_secure

    endpoint = endpoint.replace("http://", "").replace("https://", "")

    return Minio(
        endpoint,
        access_key=access_key,
        secret_key=secret_key,
        secure=secure,
    )


def parse_minio_url(minio_url: str):
    """
    Input:
    http://localhost:9000/data-edu/documents/lop-11/tin-hoc/lesson/file.pdf

    Output:
    bucket_name = data-edu
    object_name = documents/lop-11/tin-hoc/lesson/file.pdf
    """
    parsed = urlparse(minio_url)
    path = unquote(parsed.path.lstrip("/"))

    parts = path.split("/", 1)

    if len(parts) != 2:
        raise ValueError("minio_url không hợp lệ")

    bucket_name = parts[0]
    object_name = parts[1]

    return bucket_name, object_name


def safe_filename(filename: Optional[str], fallback: str) -> str:
    if not filename:
        return fallback

    filename = filename.replace("\\", "/").split("/")[-1]

    if not filename.lower().endswith(".pdf"):
        filename = f"{filename}.pdf"

    return filename


async def stream_lesson_file(lesson_id: str, download: bool = False):
    pool = await get_pg_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT lesson_id, lesson_name, minio_url
            FROM lesson
            WHERE lesson_id = $1
            """,
            lesson_id,
        )

    if not row:
        raise HTTPException(status_code=404, detail="Lesson not found")

    minio_url = row["minio_url"]

    if not minio_url:
        raise HTTPException(
            status_code=404,
            detail="Lesson does not have minio_url"
        )

    try:
        bucket_name, object_name = parse_minio_url(minio_url)
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))

    client = get_minio_client()

    try:
        obj = client.get_object(bucket_name, object_name)

        object_filename = object_name.split("/")[-1]
        filename = safe_filename(
            object_filename,
            fallback=f"{lesson_id}.pdf"
        )

        disposition_type = "attachment" if download else "inline"

        headers = {
            "Content-Disposition": f'{disposition_type}; filename="{filename}"',
            "Cache-Control": "no-cache",
        }

        return StreamingResponse(
            obj.stream(32 * 1024),
            media_type="application/pdf",
            headers=headers,
        )

    except S3Error as e:
        raise HTTPException(
            status_code=404,
            detail=f"File not found in MinIO: {e}",
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Cannot stream file: {str(e)}",
        )


@router.get("/{lesson_id}")
async def get_lesson_file(
    lesson_id: str,
    download: bool = Query(False)
):
    """
    Đọc online:
    GET /api/files/{lesson_id}

    Tải xuống:
    GET /api/files/{lesson_id}?download=true
    """
    return await stream_lesson_file(
        lesson_id=lesson_id,
        download=download,
    )


@router.get("/{lesson_id}/download")
async def download_lesson_file(lesson_id: str):
    """
    Tải xuống:
    GET /api/files/{lesson_id}/download
    """
    return await stream_lesson_file(
        lesson_id=lesson_id,
        download=True,
    )