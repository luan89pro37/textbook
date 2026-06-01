from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import tempfile
import time
from pathlib import Path
from typing import Any

from pypdf import PdfReader

import google.generativeai as genai
from google.generativeai.types import GenerationConfig
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import PROJECT_ROOT, get_settings

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
_DEBUG_LOG = PROJECT_ROOT / "debug-e218d5.log"
_GEMINI_FILE_POLL_SECONDS = 2
_GEMINI_FILE_MAX_WAIT_SECONDS = 300
_LAST_GEMINI_FINISH_REASONS: list[str] | None = None


class GeminiQuotaExceededError(RuntimeError):
    """Raised when Gemini returns a 429/quota-exceeded and retries are exhausted."""


def _parse_429_info(exc: Exception) -> tuple[bool, int | None]:
    """Return (is_quota_429, retry_delay_seconds|None) by inspecting the exception.

    This is defensive: different genai/http libraries expose status/retry info in
    different attributes. We look for obvious signs of 429 or 'quota' in the
    message and attempt to extract a numeric retry delay if present.
    """
    msg = str(exc or "")
    retry_delay: int | None = None
    status_code: int | None = None

    # common attributes
    for attr in ("status_code", "status", "http_status", "code"):
        try:
            val = getattr(exc, attr, None)
            if isinstance(val, int) and val == 429:
                status_code = 429
                break
            if isinstance(val, str) and val.isdigit() and int(val) == 429:
                status_code = 429
                break
        except Exception:
            pass

    # check response-like attributes for headers / status
    try:
        resp = getattr(exc, "response", None)
        if resp is not None:
            sc = getattr(resp, "status_code", None) or getattr(resp, "status", None)
            try:
                if sc is not None and int(sc) == 429:
                    status_code = 429
            except Exception:
                pass
            headers = getattr(resp, "headers", None) or {}
            ra = headers.get("retry-after") or headers.get("Retry-After")
            if ra:
                try:
                    retry_delay = int(ra)
                except Exception:
                    pass
    except Exception:
        pass

    # string-based heuristics
    if status_code is None and ("429" in msg or "quota" in msg.lower() or "exceed" in msg.lower() or "too many requests" in msg.lower()):
        status_code = 429

    # explicit attributes like retry_delay/retry_after
    try:
        rd = getattr(exc, "retry_delay", None) or getattr(exc, "retry_after", None)
        if rd is not None:
            retry_delay = int(rd)
    except Exception:
        pass

    # regex fallback: "retry after 20"
    try:
        m = re.search(r"retry[_\s-]*after[:\s]*([0-9]+)", msg, re.I)
        if m:
            retry_delay = int(m.group(1))
    except Exception:
        pass

    return (status_code == 429, retry_delay)


def _agent_log(hypothesis_id: str, location: str, message: str, data: dict | None = None) -> None:
    # #region agent log
    try:
        payload = {
            "sessionId": "e218d5",
            "hypothesisId": hypothesis_id,
            "location": location,
            "message": message,
            "data": data or {},
            "timestamp": int(time.time() * 1000),
        }
        with _DEBUG_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        pass
    # #endregion


def _load_prompt(name: str) -> str:
    path = PROMPTS_DIR / name
    return path.read_text(encoding="utf-8")


def format_prompt(name: str, **kwargs: str) -> str:
    template = _load_prompt(name)
    return template.format(**kwargs)


def _validate_pdf_bytes(pdf_bytes: bytes) -> int:
    if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
        raise ValueError("Invalid or empty PDF (missing %PDF header)")
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        page_count = len(reader.pages)
    except Exception as exc:
        raise ValueError(f"PDF validation failed: {exc}") from exc
    if page_count <= 0:
        raise ValueError("PDF has no readable pages")
    return page_count


def _wait_gemini_file_active(uploaded: Any) -> Any:
    """Poll until Gemini File API marks upload ACTIVE (required before generate_content)."""
    name = uploaded.name
    deadline = time.time() + _GEMINI_FILE_MAX_WAIT_SECONDS
    last_state = getattr(getattr(uploaded, "state", None), "name", None)
    polls = 0
    while time.time() < deadline:
        state = getattr(getattr(uploaded, "state", None), "name", None)
        last_state = state
        if state == "ACTIVE":
            # #region agent log
            _agent_log(
                "B",
                "gemini_service.py:_wait_gemini_file_active:ready",
                "file ACTIVE",
                {"file_name": name, "polls": polls, "size_bytes": getattr(uploaded, "size_bytes", None)},
            )
            # #endregion
            return uploaded
        if state == "FAILED":
            raise ValueError(f"Gemini file processing failed for {name}")
        polls += 1
        # #region agent log
        _agent_log(
            "B",
            "gemini_service.py:_wait_gemini_file_active:poll",
            "waiting for file processing",
            {"file_name": name, "state": state, "poll": polls},
        )
        # #endregion
        time.sleep(_GEMINI_FILE_POLL_SECONDS)
        uploaded = genai.get_file(name)
    raise TimeoutError(
        f"Gemini file {name} not ACTIVE within {_GEMINI_FILE_MAX_WAIT_SECONDS}s (last state={last_state})"
    )


CHUNKS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "chunks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "topic_num": {"type": "integer"},
                    "lesson_num": {"type": "integer"},
                    "chunk_num": {"type": "integer"},
                    "chunk_name": {"type": "string"},
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                    "chunk_des": {"type": "string"},
                },
                "required": [
                    "topic_num",
                    "lesson_num",
                    "chunk_num",
                    "chunk_name",
                    "start",
                    "end",
                ],
            },
        }
    },
    "required": ["chunks"],
}

CHUNK_JSON_MAX_OUTPUT_TOKENS = 65536

LESSON_JSON_MAX_OUTPUT_TOKENS = 8192

LESSONS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "lessons": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "topic_num": {"type": "integer"},
                    "lesson_num": {"type": "integer"},
                    "lesson_name": {"type": "string"},
                    "lesson_type": {"type": "string"},
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                },
                "required": [
                    "topic_num",
                    "lesson_num",
                    "lesson_name",
                    "lesson_type",
                    "start",
                    "end",
                ],
            },
        }
    },
    "required": ["lessons"],
}


def _generation_config(
    *,
    response_schema: dict[str, Any] | None = None,
    max_output_tokens: int | None = None,
) -> GenerationConfig:
    cfg: dict[str, Any] = {
        "temperature": 0.1,
        "max_output_tokens": max_output_tokens or 8192,
        "top_p": 0.95,
        "top_k": 40,
    }
    if response_schema:
        cfg["response_mime_type"] = "application/json"
        cfg["response_schema"] = response_schema
    return GenerationConfig(**cfg)


def _is_invalid_argument_error(exc: Exception) -> bool:
    message = str(exc or "").lower()
    return "invalid argument" in message or "invalid_argument" in message


def _extract_balanced_object(text: str, start: int) -> tuple[str | None, int]:
    if start >= len(text) or text[start] != "{":
        return None, start
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1], i + 1
    return None, len(text)


def salvage_chunks_from_text(text: str) -> list[dict[str, Any]]:
    """Recover complete chunk objects from truncated or slightly malformed JSON."""
    cleaned = (text or "").strip()
    match = re.search(r'"chunks"\s*:\s*\[', cleaned, re.I)
    if not match:
        raise ValueError("No chunks array found in Gemini response")

    pos = match.end()
    chunks: list[dict[str, Any]] = []
    while pos < len(cleaned):
        while pos < len(cleaned) and cleaned[pos] in " \t\r\n,":
            pos += 1
        if pos >= len(cleaned) or cleaned[pos] == "]":
            break
        if cleaned[pos] != "{":
            pos += 1
            continue
        obj_text, pos = _extract_balanced_object(cleaned, pos)
        if not obj_text:
            break
        try:
            item = json.loads(obj_text)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            chunks.append(item)

    if not chunks:
        raise ValueError("Could not salvage any chunk objects from Gemini response")
    # #region agent log
    _agent_log(
        "A",
        "gemini_service.py:salvage_chunks_from_text",
        "salvaged chunks from malformed JSON",
        {"chunk_count": len(chunks), "text_len": len(cleaned)},
    )
    # #endregion
    return chunks


def parse_chunks_json_from_text(text: str) -> dict[str, Any]:
    """
    Parse Gemini response text into a dict with a `chunks` list.
    Tries flexible recovery strategies for common malformed outputs:
    - direct JSON parse
    - salvage chunk objects from a bare `"chunks": [...]` string
    - wrap a top-level list into {"chunks": [...]} 
    On failure raises ValueError("Gemini did not return valid chunks JSON")
    """
    try:
        data = parse_json_from_text(text)
    except Exception as exc:
        # Try to salvage chunk objects from noisy or partial output (e.g. '"chunks": [...]' or fenced markdown)
        try:
            chunks = salvage_chunks_from_text(text)
            return {"chunks": chunks}
        except Exception as salvage_exc:
            _agent_log(
                "X",
                "gemini_service.py:parse_chunks_json_from_text:salvage_fail",
                "Gemini did not return valid chunks JSON",
                {
                    "parse_err": str(exc)[:1000],
                    "salvage_err": str(salvage_exc)[:1000],
                    "text_snippet": (text or "")[:2000],
                    "finish_reasons": _LAST_GEMINI_FINISH_REASONS,
                },
            )
            raise ValueError("Gemini did not return valid chunks JSON") from exc

    # If parsed successfully, normalize root types
    if isinstance(data, dict) and isinstance(data.get("chunks"), list):
        return data
    if isinstance(data, list):
        return {"chunks": data}

    # If we got a dict but it doesn't contain 'chunks', attempt to salvage as last resort
    if isinstance(data, dict):
        try:
            chunks = salvage_chunks_from_text(text)
            return {"chunks": chunks}
        except Exception:
            _agent_log(
                "X",
                "gemini_service.py:parse_chunks_json_from_text:no_chunks_key",
                "Parsed JSON missing 'chunks' key and salvage failed",
                {"parsed_keys": list(data.keys())[:20], "text_snippet": (text or "")[:2000]},
            )
            raise ValueError("Gemini did not return valid chunks JSON: missing 'chunks' key")
    raise ValueError(f"Invalid chunk response type: {type(data)}")


def parse_json_from_text(text: str) -> dict[str, Any] | list[Any]:
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("Empty Gemini response")

    fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.I)
    if fence:
        cleaned = fence.group(1).strip()

    had_fence = bool(fence)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as first_err:
        # Detailed logging for JSON errors (include position, line/col, large snippets and finish_reason)
        err_pos = getattr(first_err, "pos", None)
        err_line = getattr(first_err, "lineno", None)
        err_col = getattr(first_err, "colno", None)
        snippet_start = max(0, (err_pos or 0) - 300)
        snippet_end = min(len(cleaned), (err_pos or 0) + 300)
        _agent_log(
            "A",
            "gemini_service.py:parse_json_from_text:first_decode_fail",
            "initial json.loads failed",
            {
                "had_fence": had_fence,
                "cleaned_len": len(cleaned),
                "line_count": cleaned.count("\n") + 1,
                "err_msg": str(first_err)[:1000],
                "err_pos": err_pos,
                "err_line": err_line,
                "err_col": err_col,
                "snippet": cleaned[snippet_start:snippet_end],
                "tail_1000": cleaned[-1000:],
                "finish_reasons": _LAST_GEMINI_FINISH_REASONS,
            },
        )

        # If Gemini finished due to token limits, surface a clear error
        if _LAST_GEMINI_FINISH_REASONS and any("MAX_TOK" in str(fr).upper() for fr in _LAST_GEMINI_FINISH_REASONS):
            raise json.JSONDecodeError("Gemini response appears truncated (finish_reason=MAX_TOKENS)", cleaned, err_pos or 0)

        # Attempt to slice out a balanced JSON object/array; if that fails, re-raise with context
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            sliced = cleaned[start : end + 1]
            try:
                parsed = json.loads(sliced)
            except json.JSONDecodeError as slice_err:
                _agent_log(
                    "D",
                    "gemini_service.py:parse_json_from_text:brace_slice_fail",
                    "brace-slice json.loads failed",
                    {
                        "slice_len": len(sliced),
                        "slice_start": start,
                        "slice_end": end,
                        "err_msg": str(slice_err)[:1000],
                        "slice_tail_1000": sliced[-1000:],
                        "finish_reasons": _LAST_GEMINI_FINISH_REASONS,
                    },
                )
                raise slice_err from first_err
        else:
            start = cleaned.find("[")
            end = cleaned.rfind("]")
            if start >= 0 and end > start:
                sliced = cleaned[start : end + 1]
                try:
                    parsed = json.loads(sliced)
                except json.JSONDecodeError as slice_err:
                    _agent_log(
                        "D",
                        "gemini_service.py:parse_json_from_text:bracket_slice_fail",
                        "bracket-slice json.loads failed",
                        {
                            "slice_len": len(sliced),
                            "err_msg": str(slice_err)[:1000],
                            "slice_tail_1000": sliced[-1000:],
                            "finish_reasons": _LAST_GEMINI_FINISH_REASONS,
                        },
                    )
                    raise slice_err from first_err
            else:
                raise
    if not isinstance(parsed, (dict, list)):
        raise ValueError(f"Invalid JSON root type: {type(parsed)}")
    # #region agent log
    _agent_log(
        "A",
        "gemini_service.py:parse_json_from_text:parsed",
        "parsed JSON root type",
        {
            "parsed_type": type(parsed).__name__,
            "parsed_keys": list(parsed.keys())[:20] if isinstance(parsed, dict) else None,
            "parsed_len": len(parsed) if isinstance(parsed, list) else None,
            "text_len": len(text or ""),
        },
    )
    # #endregion
    return parsed


def extract_response_list(
    data: dict[str, Any] | list[Any],
    *,
    list_key: str,
    label: str,
) -> list[Any]:
    """Normalize Gemini JSON: root may be a list or a dict with a named array field."""
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get(list_key, [])
    else:
        raise ValueError(f"Invalid {label} response type: {type(data)}")

    if not isinstance(items, list):
        raise ValueError(
            f"Invalid {label} container type: {type(items)} (expected list)"
        )
    if not items:
        logger.warning("Gemini returned empty %s list (key=%s)", label, list_key)
    # #region agent log
    _agent_log(
        "A",
        "gemini_service.py:extract_response_list",
        f"extracted {label} list",
        {
            "label": label,
            "list_key": list_key,
            "root_type": type(data).__name__,
            "items_len": len(items),
        },
    )
    # #endregion
    return items


class GeminiService:
    """Direct Gemini API for internal AI PDF extraction."""

    def __init__(self, api_key: str | None = None) -> None:
        cfg = get_settings()
        self.model_name = cfg.gemini_model
        key = api_key or cfg.gemini_api_key
        self.model = None
        if key:
            genai.configure(api_key=key)
            self.model = genai.GenerativeModel(
                model_name=self.model_name,
                generation_config=GenerationConfig(
                    temperature=0.1,
                    max_output_tokens=8192,
                    top_p=0.95,
                    top_k=40,
                ),
            )

    async def generate_text(
        self,
        prompt: str,
        *,
        timeout_seconds: int = 120,
        response_schema: dict[str, Any] | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        if self.model is None:
            raise ValueError("GEMINI_API_KEY is not configured")

        gen_config = _generation_config(
            response_schema=response_schema,
            max_output_tokens=max_output_tokens,
        )
        # #region agent log
        _agent_log(
            "A",
            "gemini_service.py:generate_text:entry",
            "generate_text start",
            {
                "model_name": self.model_name,
                "prompt_len": len(prompt),
                "json_mode": bool(response_schema),
                "max_output_tokens": gen_config.max_output_tokens,
            },
        )
        # #endregion

        max_attempts = 3
        attempt = 0
        while True:
            attempt += 1
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        self.model.generate_content,
                        prompt,
                        generation_config=gen_config,
                    ),
                    timeout=timeout_seconds,
                )
                text = (getattr(response, "text", "") or "").strip()
                # #region agent log
                _agent_log(
                    "E",
                    "gemini_service.py:generate_text:ok",
                    "generate_text returned",
                    {"text_len": len(text)},
                )
                # #endregion
                try:
                    finish_reasons = []
                    for cand in getattr(response, "candidates", []) or []:
                        fr = getattr(getattr(cand, "finish_reason", None), "name", None)
                        if fr is None:
                            fr = getattr(cand, "finish_reason", None)
                        finish_reasons.append(fr)
                    global _LAST_GEMINI_FINISH_REASONS
                    _LAST_GEMINI_FINISH_REASONS = finish_reasons
                except Exception:
                    pass
                return text
            except Exception as exc:
                # #region agent log
                _agent_log(
                    "ALL",
                    "gemini_service.py:generate_text:exception",
                    "generate_text failed",
                    {"exc_type": type(exc).__name__, "exc_msg": str(exc)[:500], "attempt": attempt},
                )
                # #endregion

                is_quota, retry_delay = _parse_429_info(exc)
                if is_quota and attempt < max_attempts:
                    delay = retry_delay if retry_delay is not None else min(2 ** attempt, 30)
                    _agent_log(
                        "ALL",
                        "gemini_service.py:generate_text:quota_retry",
                        "Gemini returned quota/429 — retrying",
                        {"attempt": attempt, "delay": delay},
                    )
                    await asyncio.sleep(delay)
                    continue
                if is_quota:
                    msg = "Gemini quota exceeded. Please wait, reduce requests, or enable billing."
                    _agent_log(
                        "ALL",
                        "gemini_service.py:generate_text:quota_exceeded",
                        "Gemini quota exhausted",
                        {"attempts": attempt},
                    )
                    raise GeminiQuotaExceededError(msg) from exc
                raise

    async def generate_with_pdf(
        self,
        pdf_bytes: bytes,
        prompt: str,
        *,
        timeout_seconds: int = 180,
        response_schema: dict[str, Any] | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        if self.model is None:
            raise ValueError("GEMINI_API_KEY is not configured")

        gen_config = _generation_config(
            response_schema=response_schema,
            max_output_tokens=max_output_tokens,
        )

        def _run() -> str:
            page_count = _validate_pdf_bytes(pdf_bytes)
            # #region agent log
            _agent_log(
                "A",
                "gemini_service.py:generate_with_pdf:entry",
                "generate_with_pdf start",
                {
                    "model_name": self.model_name,
                    "pdf_bytes_len": len(pdf_bytes),
                    "pdf_page_count": page_count,
                    "prompt_len": len(prompt),
                    "has_api_key": self.model is not None,
                    "json_mode": bool(response_schema),
                    "max_output_tokens": gen_config.max_output_tokens,
                },
            )
            # #endregion
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(pdf_bytes)
                tmp_path = tmp.name
            uploaded = None
            try:
                uploaded = genai.upload_file(tmp_path, mime_type="application/pdf")
                state_name = getattr(getattr(uploaded, "state", None), "name", None)
                # #region agent log
                _agent_log(
                    "B",
                    "gemini_service.py:generate_with_pdf:after_upload",
                    "file uploaded to Gemini",
                    {
                        "file_name": getattr(uploaded, "name", None),
                        "state": state_name,
                        "mime_type": getattr(uploaded, "mime_type", None),
                        "size_bytes": getattr(uploaded, "size_bytes", None),
                    },
                )
                # #endregion
                if not getattr(uploaded, "mime_type", None):
                    raise ValueError("Gemini upload returned empty mime_type; retry upload")
                uploaded = _wait_gemini_file_active(uploaded)

                # attempt generate_content with quota-aware retries
                max_attempts = 3
                attempt = 0
                while True:
                    attempt += 1
                    try:
                        # Gemini generate_content expects a list of Content/Part objects.
                        # A file object may be passed directly and will be wrapped as a file part.
                        response = self.model.generate_content(
                            [uploaded, prompt],
                            generation_config=gen_config,
                        )
                        # #region agent log
                        finish_reasons = []
                        for cand in getattr(response, "candidates", []) or []:
                            fr = getattr(getattr(cand, "finish_reason", None), "name", None)
                            if fr is None:
                                fr = getattr(cand, "finish_reason", None)
                            finish_reasons.append(fr)
                        # record last finish reasons for JSON parse diagnostics
                        try:
                            global _LAST_GEMINI_FINISH_REASONS
                            _LAST_GEMINI_FINISH_REASONS = finish_reasons
                        except Exception:
                            pass
                        _agent_log(
                            "E",
                            "gemini_service.py:generate_with_pdf:after_generate",
                            "generate_content returned",
                            {
                                "has_text": bool(getattr(response, "text", None)),
                                "text_len": len(getattr(response, "text", "") or ""),
                                "candidates_count": len(getattr(response, "candidates", []) or []),
                                "finish_reasons": finish_reasons,
                            },
                        )
                        # #endregion
                        return (getattr(response, "text", "") or "").strip()
                    except Exception as exc:
                        if _is_invalid_argument_error(exc) and attempt == 1:
                            # Some Gemini models reject direct file+prompt multimodal input.
                            # Retry with text-only prompt to allow the flow to continue.
                            _agent_log(
                                "W",
                                "gemini_service.py:generate_with_pdf:invalid_argument",
                                "Invalid argument using file+prompt; retrying as text-only",
                                {
                                    "model_name": self.model_name,
                                    "attempt": attempt,
                                    "error": str(exc)[:1000],
                                },
                            )
                            try:
                                text_resp = self.model.generate_content(
                                    prompt,
                                    generation_config=gen_config,
                                )
                                return (getattr(text_resp, "text", "") or "").strip()
                            except Exception as exc2:
                                _agent_log(
                                    "W",
                                    "gemini_service.py:generate_with_pdf:fallback_failed",
                                    "text-only fallback generate_content failed",
                                    {"exc": str(exc2)[:1000]},
                                )
                                # replace exc with fallback error so downstream retry/quota logic applies
                                exc = exc2
                        _agent_log(
                            "ALL",
                            "gemini_service.py:generate_with_pdf:exception",
                            "generate_with_pdf failed",
                            {
                                "exc_type": type(exc).__name__,
                                "exc_msg": str(exc)[:500],
                                "upload_state": getattr(
                                    getattr(uploaded, "state", None), "name", None
                                )
                                if uploaded is not None
                                else None,
                                "attempt": attempt,
                            },
                        )
                        is_quota, retry_delay = _parse_429_info(exc)
                        if is_quota and attempt < max_attempts:
                            delay = retry_delay if retry_delay is not None else min(2 ** attempt, 30)
                            _agent_log(
                                "ALL",
                                "gemini_service.py:generate_with_pdf:quota_retry",
                                "Gemini returned quota/429 — retrying",
                                {"attempt": attempt, "delay": delay},
                            )
                            time.sleep(delay)
                            continue
                        if is_quota:
                            msg = "Gemini quota exceeded. Please wait, reduce requests, or enable billing."
                            _agent_log(
                                "ALL",
                                "gemini_service.py:generate_with_pdf:quota_exceeded",
                                "Gemini quota exhausted",
                                {"attempts": attempt},
                            )
                            raise GeminiQuotaExceededError(msg) from exc
                        raise
            except Exception:
                raise
            finally:
                Path(tmp_path).unlink(missing_ok=True)
                if uploaded is not None:
                    try:
                        genai.delete_file(uploaded.name)
                    except Exception:
                        logger.debug("Could not delete uploaded Gemini file", exc_info=True)

        return await asyncio.wait_for(asyncio.to_thread(_run), timeout=timeout_seconds)

    async def generate_json(
        self,
        prompt: str,
        *,
        pdf_bytes: bytes | None = None,
        timeout_seconds: int = 180,
        response_schema: dict[str, Any] | None = None,
        max_output_tokens: int | None = None,
        parse_chunks: bool = False,
    ) -> dict[str, Any] | list[Any]:
        if pdf_bytes:
            text = await self.generate_with_pdf(
                pdf_bytes,
                prompt,
                timeout_seconds=timeout_seconds,
                response_schema=response_schema,
                max_output_tokens=max_output_tokens,
            )
        else:
            text = await self.generate_text(
                prompt,
                timeout_seconds=timeout_seconds,
                response_schema=response_schema,
                max_output_tokens=max_output_tokens,
            )
        if parse_chunks:
            return parse_chunks_json_from_text(text)
        return parse_json_from_text(text)

    async def generate_chunks_json(
        self,
        prompt: str,
        *,
        pdf_bytes: bytes,
        timeout_seconds: int = 300,
    ) -> dict[str, Any]:
        return await self.generate_json(
            prompt,
            pdf_bytes=pdf_bytes,
            timeout_seconds=timeout_seconds,
            response_schema=CHUNKS_RESPONSE_SCHEMA,
            max_output_tokens=CHUNK_JSON_MAX_OUTPUT_TOKENS,
            parse_chunks=True,
        )

    async def generate_lessons_json(
        self,
        prompt: str,
        *,
        pdf_bytes: bytes | None = None,
        timeout_seconds: int = 300,
    ) -> dict[str, Any]:
        """Generate a strict JSON response containing a top-level `lessons` array.

        The model is requested to return only JSON (no markdown) and each lesson
        object must include absolute `start` and `end` page numbers.
        """
        return await self.generate_json(
            prompt,
            pdf_bytes=pdf_bytes,
            timeout_seconds=timeout_seconds,
            response_schema=LESSONS_RESPONSE_SCHEMA,
            max_output_tokens=LESSON_JSON_MAX_OUTPUT_TOKENS,
            parse_chunks=False,
        )


gemini_service = GeminiService()
