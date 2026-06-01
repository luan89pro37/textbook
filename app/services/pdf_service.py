from __future__ import annotations

import io
import logging
from typing import Iterator, Tuple
from urllib.parse import unquote, urlparse

from minio import Minio
from minio.error import S3Error
from pypdf import PdfReader, PdfWriter

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def get_minio_client() -> Minio:
    cfg = get_settings()
    endpoint = (cfg.minio_endpoint or "minio:9000").replace("http://", "").replace("https://", "")
    return Minio(
        endpoint,
        access_key=cfg.minio_root_user,
        secret_key=cfg.minio_root_password,
        secure=cfg.minio_secure,
    )


def ensure_bucket(client: Minio, bucket: str) -> None:
    if not client.bucket_exists(bucket):
        client.make_bucket(bucket)


def build_minio_url(bucket: str, object_key: str) -> str:
    cfg = get_settings()
    scheme = "https" if cfg.minio_secure else "http"
    return f"{scheme}://{cfg.minio_endpoint}/{bucket}/{object_key}"


def parse_minio_url(minio_url: str) -> Tuple[str, str]:
    parsed = urlparse(minio_url)
    path = unquote(parsed.path.lstrip("/"))
    parts = path.split("/", 1)
    if len(parts) != 2:
        raise ValueError("minio_url không hợp lệ")
    return parts[0], parts[1]


def job_source_key(job_id: str, filename: str = "source.pdf") -> str:
    safe = filename.replace("\\", "/").split("/")[-1] or "source.pdf"
    return f"ai-pdf/{job_id}/source/{safe}"


def job_topic_key(job_id: str, topic_num: int) -> str:
    return f"ai-pdf/{job_id}/topics/topic_{topic_num:02d}.pdf"


def job_lesson_key(job_id: str, topic_num: int, lesson_num: int) -> str:
    return f"ai-pdf/{job_id}/lessons/topic_{topic_num:02d}_lesson_{lesson_num:02d}.pdf"


def job_chunk_key(job_id: str, topic_num: int, lesson_num: int, chunk_num: int) -> str:
    return f"ai-pdf/{job_id}/chunks/topic_{topic_num:02d}_lesson_{lesson_num:02d}_chunk_{chunk_num:02d}.pdf"


def upload_bytes(object_key: str, data: bytes, content_type: str = "application/pdf") -> str:
    cfg = get_settings()
    client = get_minio_client()
    ensure_bucket(client, cfg.minio_bucket)
    client.put_object(
        cfg.minio_bucket,
        object_key,
        io.BytesIO(data),
        length=len(data),
        content_type=content_type,
    )
    return build_minio_url(cfg.minio_bucket, object_key)


def download_bytes(object_key: str) -> bytes:
    cfg = get_settings()
    client = get_minio_client()
    response = client.get_object(cfg.minio_bucket, object_key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def download_from_url(minio_url: str) -> bytes:
    bucket, object_key = parse_minio_url(minio_url)
    client = get_minio_client()
    response = client.get_object(bucket, object_key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def stream_object(object_key: str, *, chunk_size: int = 32 * 1024) -> Iterator[bytes]:
    cfg = get_settings()
    client = get_minio_client()
    response = client.get_object(cfg.minio_bucket, object_key)
    try:
        while True:
            chunk = response.read(chunk_size)
            if not chunk:
                break
            yield chunk
    finally:
        response.close()
        response.release_conn()


def get_page_count(pdf_bytes: bytes) -> int:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return len(reader.pages)


def extract_page_range(pdf_bytes: bytes, start_page: int, end_page: int) -> bytes:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    total = len(reader.pages)
    start = max(1, int(start_page))
    end = min(total, int(end_page))
    if start > end or total == 0:
        raise ValueError(f"Invalid page range {start}-{end} for PDF with {total} pages")

    writer = PdfWriter()
    for page_idx in range(start - 1, end):
        writer.add_page(reader.pages[page_idx])

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def extract_text_snippet(pdf_bytes: bytes, max_pages: int = 30) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    parts: list[str] = []
    for i, page in enumerate(reader.pages[:max_pages]):
        text = (page.extract_text() or "").strip()
        if text:
            parts.append(f"--- Page {i + 1} ---\n{text}")
    return "\n\n".join(parts)[:50000]
