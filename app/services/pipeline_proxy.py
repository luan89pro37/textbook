# LEGACY: This file belongs to the old external gemini-pdf-pipeline-service flow.
# Current AI PDF flow uses /api/ai-pdf via routes_ai_pdf.py.
# Keep this file only for backward compatibility.

from __future__ import annotations

import httpx
from fastapi import HTTPException, Request
from starlette.responses import Response, StreamingResponse

from app.services.pipeline_client import get_pipeline_client

_HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}


def _forward_headers(request: Request) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in request.headers.items():
        if key.lower() in _HOP_BY_HOP:
            continue
        out[key] = value
    return out


def _response_headers(headers: httpx.Headers) -> dict[str, str]:
    return {
        key: value
        for key, value in headers.items()
        if key.lower() not in _HOP_BY_HOP
    }


async def proxy_pipeline_request(
    request: Request,
    upstream_path: str,
    *,
    timeout: float | None = None,
) -> Response:
    """Forward an HTTP request to gemini-pdf-pipeline-service unchanged."""
    client = get_pipeline_client()
    query = request.url.query
    url = client._url(upstream_path)
    if query:
        url = f"{url}?{query}"

    body = await request.body()
    headers = _forward_headers(request)
    effective_timeout = timeout or client.default_timeout

    try:
        async with httpx.AsyncClient(timeout=effective_timeout) as http:
            upstream = await http.request(
                request.method,
                url,
                content=body if body else None,
                headers=headers,
            )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail={
                "message": "Pipeline service is not reachable.",
                "pipeline_service_url": client.base_url,
                "error": str(exc),
            },
        ) from exc

    content_type = upstream.headers.get("content-type", "")
    if upstream.headers.get("content-type", "").startswith(
        ("application/pdf", "application/octet-stream", "image/")
    ) or "text/event-stream" in content_type:
        return StreamingResponse(
            upstream.aiter_bytes(),
            status_code=upstream.status_code,
            headers=_response_headers(upstream.headers),
            media_type=content_type or None,
        )

    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=_response_headers(upstream.headers),
        media_type=content_type or None,
    )
