from __future__ import annotations

import base64
import logging
import os
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


async def postprocess_chunk(job_id: str, chunk_id: str, pdf_bytes: bytes) -> dict[str, Any]:
  """Run OCR/cutline/postprocessing via external Kaggle/postprocess service.

  Strategy:
  - If `KAGGLE_SERVICE_URL` env var is set, POST the PDF there.
  - Otherwise try the configured `pipeline_service_url` endpoints:
    `/api/jobs/{job_id}/chunks/{chunk_id}/postprocess` and
    `/api/kaggle/postprocess`.

  The endpoint may return:
  - `application/pdf` (raw PDF bytes)
  - `application/json` with one of:
    - `postprocessed_pdf_base64` (base64 string)
    - `postprocessed_pdf_url` (URL to download PDF)
    - `postprocessed_pdf` (base64 string)
    - `ocr_text`, `cutline_info` fields

  On success returns dict with keys:
    - `postprocessed_pdf_bytes`: bytes
    - `ocr_text`: Optional[str]
    - `cutline_info`: Optional[dict]

  On any failure the function falls back to returning the original PDF bytes
  with `ocr_text`/`cutline_info` set to None.
  """
  cfg = get_settings()

  # Build candidate endpoints to try (order matters)
  candidates: list[str] = []
  env_url = os.getenv("KAGGLE_SERVICE_URL")
  if env_url:
    u = env_url.rstrip("/")
    if "/postprocess" in u:
      candidates.append(u)
    else:
      candidates.append(f"{u}/postprocess/chunk")

  # Try pipeline-specific chunk postprocess endpoint on configured pipeline service
  try:
    base = cfg.pipeline_service_url.rstrip("/")
    candidates.append(f"{base}/api/jobs/{job_id}/chunks/{chunk_id}/postprocess")
    candidates.append(f"{base}/api/kaggle/postprocess")
  except Exception:
    pass

  # De-duplicate while preserving order
  seen = set()
  deduped: list[str] = []
  for u in candidates:
    if u and u not in seen:
      seen.add(u)
      deduped.append(u)
  candidates = deduped

  timeout = httpx.Timeout(600.0, connect=10.0)
  files = {"file": ("chunk.pdf", pdf_bytes, "application/pdf")}

  for url in candidates:
    try:
      logger.info("Calling Kaggle postprocess URL %s for job=%s chunk=%s", url, job_id, chunk_id)
      async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, files=files)

      if resp.status_code >= 400:
        logger.warning(
          "Kaggle service at %s returned status %s; trying next candidate",
          url,
          resp.status_code,
        )
        continue

      ctype = (resp.headers.get("content-type") or "").lower()
      # Raw PDF
      if ctype.startswith("application/pdf") or resp.content.startswith(b"%PDF"):
        return {
          "postprocessed_pdf_bytes": resp.content,
          "ocr_text": None,
          "cutline_info": None,
        }

      # Try JSON response
      try:
        j = resp.json()
      except Exception:
        logger.warning("Kaggle service at %s returned non-json/non-pdf response", url)
        continue

      post_bytes: bytes | None = None
      ocr_text = None
      cutline_info = None

      if isinstance(j, dict):
        ocr_text = j.get("ocr_text")
        cutline_info = j.get("cutline_info")

        # Common places for PDF bytes
        if j.get("postprocessed_pdf_base64"):
          try:
            post_bytes = base64.b64decode(j["postprocessed_pdf_base64"])
          except Exception:
            logger.exception("Failed to decode postprocessed_pdf_base64 from Kaggle response")

        if post_bytes is None and j.get("postprocessed_pdf"):
          try:
            post_bytes = base64.b64decode(j["postprocessed_pdf"])
          except Exception:
            logger.exception("Failed to decode postprocessed_pdf from Kaggle response")

        if post_bytes is None and j.get("postprocessed_pdf_url"):
          try:
            async with httpx.AsyncClient(timeout=timeout) as client:
              r2 = await client.get(j.get("postprocessed_pdf_url"))
            if r2.status_code == 200:
              post_bytes = r2.content
          except Exception:
            logger.exception("Failed to download postprocessed PDF from URL provided by Kaggle response")

        # Accept an opaque `raw` field (legacy pipeline client)
        if post_bytes is None and isinstance(j.get("raw"), str):
          try:
            post_bytes = base64.b64decode(j.get("raw"))
          except Exception:
            pass

        if post_bytes:
          return {"postprocessed_pdf_bytes": post_bytes, "ocr_text": ocr_text, "cutline_info": cutline_info}

        # If no PDF but metadata present, return original pdf with metadata
        if ocr_text or cutline_info:
          return {"postprocessed_pdf_bytes": pdf_bytes, "ocr_text": ocr_text, "cutline_info": cutline_info}

    except Exception:
      logger.exception("Kaggle postprocess call failed for job=%s chunk=%s (url=%s)", job_id, chunk_id, url)
      continue

  logger.warning("Kaggle postprocess unavailable; returning original PDF for job=%s chunk=%s", job_id, chunk_id)
  return {"postprocessed_pdf_bytes": pdf_bytes, "ocr_text": None, "cutline_info": None}

