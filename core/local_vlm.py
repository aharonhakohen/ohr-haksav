# -*- coding: utf-8 -*-
"""
Optional strictly-local Vision Language Model (VLM) refinement helper (e.g. Ollama localhost).

Disabled by default so Ohr HaKsav remains 100% self-contained and offline-only.
When explicitly enabled by a user running a local Ollama instance on 127.0.0.1 / localhost
with a vision model (e.g. qwen2.5vl:7b or qwen3-vl), uncertain line crops can optionally be
refined against visual context without sending any data off the machine.
"""

from __future__ import annotations

import base64
import io
import json
import os
import urllib.parse
import urllib.request
from typing import Optional
from PIL import Image

DEFAULT_LOCAL_VLM_URL = "http://127.0.0.1:11434"
DEFAULT_LOCAL_VLM_MODEL = "qwen2.5vl:7b"


def is_local_loopback_url(url: str) -> bool:
    """Strictly allow only loopback hosts so no note images can ever leave the user's PC."""
    try:
        parsed = urllib.parse.urlparse((url or "").strip())
        host = (parsed.hostname or "").lower()
        return parsed.scheme in ("http", "https") and host in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


class _LoopbackOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Rejects any HTTP redirect whose target is not a strict loopback host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_local_loopback_url(newurl):
            raise urllib.error.HTTPError(
                newurl, code, f"Blocked non-loopback redirect to {newurl}", headers, fp
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _build_loopback_opener() -> urllib.request.OpenerDirector:
    """Creates a urllib opener that bypasses system proxies and blocks non-loopback redirects."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _LoopbackOnlyRedirectHandler(),
    )


def list_local_vlm_models(
    endpoint: Optional[str] = None,
    timeout: float = 2.0,
) -> list[str]:
    """Queries a strictly loopback Ollama instance (/api/tags) and returns installed model names."""
    base_url = (endpoint or os.environ.get("OHR_HAKSAV_LOCAL_VLM_URL") or DEFAULT_LOCAL_VLM_URL).strip().rstrip("/")
    if not is_local_loopback_url(base_url):
        return []
    req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
    opener = _build_loopback_opener()
    try:
        with opener.open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = data.get("models") or []
        return [str(m.get("name", "")).strip() for m in models if isinstance(m, dict) and m.get("name")]
    except Exception:
        return []


def is_local_vlm_available(
    endpoint: Optional[str] = None,
    timeout: float = 1.5,
) -> bool:
    """Returns True only if a loopback Ollama server responds on /api/tags."""
    base_url = (endpoint or os.environ.get("OHR_HAKSAV_LOCAL_VLM_URL") or DEFAULT_LOCAL_VLM_URL).strip().rstrip("/")
    if not is_local_loopback_url(base_url):
        return False
    req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
    opener = _build_loopback_opener()
    try:
        with opener.open(req, timeout=timeout) as resp:
            return 200 <= int(getattr(resp, "status", 200)) < 300
    except Exception:
        return False


def refine_line_with_local_vlm(
    crop: Image.Image,
    draft_text: str,
    language_hint: str = "he+en",
    endpoint: Optional[str] = None,
    model_name: Optional[str] = None,
    timeout: float = 12.0,
) -> Optional[str]:
    """
    Sends a single uncertain line crop to a local Ollama-compatible /api/generate endpoint
    and returns cleaned text, or None if unavailable / rejected / non-loopback.
    """
    base_url = (endpoint or os.environ.get("OHR_HAKSAV_LOCAL_VLM_URL") or DEFAULT_LOCAL_VLM_URL).strip().rstrip("/")
    model = (model_name or os.environ.get("OHR_HAKSAV_LOCAL_VLM_MODEL") or DEFAULT_LOCAL_VLM_MODEL).strip()
    if not is_local_loopback_url(base_url) or not model:
        return None

    buf = io.BytesIO()
    crop.convert("RGB").save(buf, format="PNG")
    img_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    prompt = (
        f"Transcribe ONLY the exact handwritten line text in this image ({language_hint}). "
        f"Initial OCR draft: '{draft_text}'. Preserve Hebrew rabbinic abbreviations (e.g. רש\"י, בס\"ד, תוס', ה', ר'). "
        "Keep mixed Hebrew and English words in logical reading order. "
        "If part of the line is Wite-Out/erased or illegible, write [unclear]. "
        "Return only the corrected single line with no explanations or markdown."
    )
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "images": [img_b64],
            "stream": False,
            "options": {"temperature": 0.0, "num_predict": 160},
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = _build_loopback_opener()
    try:
        with opener.open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        cleaned = str(data.get("response", "")).strip()
        if not cleaned:
            return None
        # Keep strictly single-line output and reject runaway hallucination bloat
        first_line = next((ln.strip() for ln in cleaned.splitlines() if ln.strip()), "")
        if not first_line:
            return None
        if draft_text and len(first_line) > max(120, len(draft_text) * 4):
            return None
        return first_line
    except Exception:
        return None
