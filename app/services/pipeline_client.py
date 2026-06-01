# LEGACY: This file belongs to the old external gemini-pdf-pipeline-service flow.
# Current AI PDF flow uses /api/ai-pdf via routes_ai_pdf.py.
# Keep this file only for backward compatibility.

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
from fastapi import HTTPException

from app.core.config import get_settings


class PipelineClient:
    """HTTP client for gemini-pdf-pipeline-service (no internal imports)."""

    def __init__(self) -> None:
        cfg = get_settings()
        self.base_url = cfg.pipeline_service_url
        self.default_timeout = cfg.pipeline_timeout_seconds
        self.poll_interval = cfg.pipeline_poll_interval_seconds
        self.max_stage_wait = cfg.pipeline_max_stage_wait_seconds

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        try:
            async with httpx.AsyncClient(timeout=timeout or self.default_timeout) as client:
                response = await client.request(
                    method,
                    self._url(path),
                    params=params,
                    json=json,
                    files=files,
                    data=data,
                )
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=502,
                detail={
                    "message": "Pipeline service is not reachable.",
                    "pipeline_service_url": self.base_url,
                    "error": str(exc),
                },
            ) from exc

        if response.status_code >= 400:
            try:
                body: Any = response.json()
            except Exception:
                body = response.text
            raise HTTPException(
                status_code=response.status_code,
                detail={
                    "message": "Pipeline service returned an error.",
                    "pipeline_status_code": response.status_code,
                    "pipeline_response": body,
                },
            )

        try:
            return response.json()
        except Exception:
            return {"raw": response.text}

    async def health(self) -> dict[str, Any]:
        return await self._request("GET", "/health", timeout=10.0)

    async def create_job(
        self,
        *,
        filename: str,
        content: bytes,
        content_type: str,
        book_name: str,
        class_name: str,
        subject_name: str,
        subject_type: str | None,
        enable_keywords: bool,
        enable_kaggle: bool,
    ) -> dict[str, Any]:
        files = {
            "file": (filename, content, content_type or "application/pdf"),
        }
        data = {
            "book_name": book_name,
            "class_name": class_name,
            "subject_name": subject_name,
            "subject_type": subject_type or "",
            "pipeline_mode": "review_first",
            "enable_keywords": str(enable_keywords).lower(),
            "enable_kaggle": str(enable_kaggle).lower(),
        }
        return await self._request("POST", "/api/jobs", files=files, data=data, timeout=120.0)

    async def get_job(self, job_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/api/jobs/{job_id}")

    async def get_status(self, job_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/api/jobs/{job_id}/status")

    async def get_logs(self, job_id: str, lines: int = 100) -> dict[str, Any]:
        return await self._request("GET", f"/api/jobs/{job_id}/logs", params={"lines": lines})

    async def extract_topics(self, job_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/api/jobs/{job_id}/extract/topics")

    async def get_topics(self, job_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/api/jobs/{job_id}/topics")

    async def approve_topics(self, job_id: str) -> dict[str, Any]:
        topics = await self.get_topics(job_id)
        return await self._request(
            "POST",
            f"/api/jobs/{job_id}/topics/approve",
            json={"topics": topics.get("topics", [])},
        )

    async def extract_lessons(self, job_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/api/jobs/{job_id}/extract/lessons")

    async def get_lessons(self, job_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/api/jobs/{job_id}/lessons")

    async def approve_lessons(self, job_id: str) -> dict[str, Any]:
        lessons = await self.get_lessons(job_id)
        return await self._request(
            "POST",
            f"/api/jobs/{job_id}/lessons/approve",
            json={"lessons": lessons.get("lessons", [])},
        )

    async def extract_chunks(self, job_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/api/jobs/{job_id}/extract/chunks")

    async def get_chunks(self, job_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/api/jobs/{job_id}/chunks")

    async def approve_chunks(self, job_id: str) -> dict[str, Any]:
        chunks = await self.get_chunks(job_id)
        return await self._request(
            "POST",
            f"/api/jobs/{job_id}/chunks/approve",
            json={"chunks": chunks.get("chunks", [])},
        )

    async def prepare_bundle(
        self,
        job_id: str,
        *,
        skip_kaggle: bool = True,
        skip_keywords: bool = False,
        retry_failed_keywords_only: bool = False,
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/api/jobs/{job_id}/prepare-bundle",
            params={
                "skip_kaggle": str(skip_kaggle).lower(),
                "skip_keywords": str(skip_keywords).lower(),
                "retry_failed_keywords_only": str(retry_failed_keywords_only).lower(),
            },
            timeout=600.0,
        )

    async def get_bundle(self, job_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/api/jobs/{job_id}/bundle")

    async def import_mongodb(self, job_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/api/jobs/{job_id}/import-mongodb", timeout=300.0)

    async def wait_for_status(
        self,
        job_id: str,
        target_statuses: set[str],
        stage_name: str,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + self.max_stage_wait
        last_status: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            last_status = await self.get_status(job_id)
            status = last_status.get("status")
            if status in target_statuses:
                return last_status
            if status == "error":
                raise HTTPException(
                    status_code=502,
                    detail={
                        "message": f"Pipeline stage failed: {stage_name}",
                        "stage": stage_name,
                        "pipeline_status": last_status,
                    },
                )
            await asyncio.sleep(self.poll_interval)

        raise HTTPException(
            status_code=504,
            detail={
                "message": f"Timed out waiting for pipeline stage: {stage_name}",
                "stage": stage_name,
                "last_status": last_status,
            },
        )

    async def run_until_bundle_ready(
        self,
        job_id: str,
        *,
        skip_keywords: bool = True,
    ) -> dict[str, Any]:
        """Auto-approve each stage (integration / dev only, not full_auto)."""
        summary: dict[str, Any] = {"job_id": job_id, "steps": []}

        await self.extract_topics(job_id)
        summary["topics_status"] = await self.wait_for_status(
            job_id, {"reviewing_topics"}, "extract_topics"
        )
        summary["approve_topics"] = await self.approve_topics(job_id)

        await self.extract_lessons(job_id)
        summary["lessons_status"] = await self.wait_for_status(
            job_id, {"reviewing_lessons"}, "extract_lessons"
        )
        summary["approve_lessons"] = await self.approve_lessons(job_id)

        await self.extract_chunks(job_id)
        summary["chunks_status"] = await self.wait_for_status(
            job_id, {"reviewing_chunks"}, "extract_chunks"
        )
        summary["approve_chunks"] = await self.approve_chunks(job_id)

        await self.prepare_bundle(job_id, skip_kaggle=True, skip_keywords=skip_keywords)
        summary["bundle_status"] = await self.wait_for_status(
            job_id, {"bundle_ready"}, "prepare_bundle"
        )
        summary["bundle"] = await self.get_bundle(job_id)
        return summary


_client: PipelineClient | None = None


def get_pipeline_client() -> PipelineClient:
    global _client
    if _client is None:
        _client = PipelineClient()
    return _client
