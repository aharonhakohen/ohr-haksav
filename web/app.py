# -*- coding: utf-8 -*-
"""FastAPI web application for Ohr HaKsav (אור הכתב) online Hebrew handwriting OCR studio."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import inspect
import io
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Literal, Optional, Tuple
from urllib.parse import quote

import fitz
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import (
    english_model_exists,
    get_english_model_status,
    get_english_model_variant,
    normalize_language_mode,
)
from core.digital_pdf import extract_digital_pdf_page
from core.docx_exporter import export_notes_to_docx
from core.exporters import export_notes_to_html, export_notes_to_markdown, export_notes_to_pdf, find_libreoffice_soffice
from core.image_loader import is_heif_supported, open_image_safe
from core.logger import log
from core.ocr_engine import HANDWRITING_PRESETS, OCREngine, to_rgb_white_bg
from core.printed_ocr import printed_model_exists, sefer_model_exists
from core.resources import get_app_version
from web.rules import (
    MAX_USER_RULES_JSON_CHARS,
    StatelessLearningEngine,
    extract_corrections_with_context,
    normalize_user_rules,
)

WEB_DIR = Path(__file__).resolve().parent
STATIC_DIR = WEB_DIR / "static"
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))


def _compute_static_asset_hash() -> str:
    digest = hashlib.sha256()
    if STATIC_DIR.is_dir():
        for asset in sorted(STATIC_DIR.rglob("*")):
            if asset.is_file():
                digest.update(asset.relative_to(STATIC_DIR).as_posix().encode("utf-8"))
                digest.update(b"\0")
                digest.update(asset.read_bytes())
                digest.update(b"\0")
    return digest.hexdigest()[:12] or "dev"


ASSET_HASH = _compute_static_asset_hash()

APP_VERSION = get_app_version()
TORAH_TOOLS_HUB_URL = os.environ.get(
    "TORAH_TOOLS_HUB_URL",
    "https://davka-converter-805981380730.us-east1.run.app/",
).strip()
OHR_HAKSAV_PUBLIC_URL = os.environ.get(
    "OHR_HAKSAV_PUBLIC_URL",
    "https://ohr-haksav-web-805981380730.us-east1.run.app",
).strip().rstrip("/")
OHR_HAKSAV_WINDOWS_URL = os.environ.get(
    "OHR_HAKSAV_WINDOWS_URL",
    "https://github.com/aharonhakohen/ohr-haksav/releases/latest",
).strip()

MAX_FILES_PER_REQUEST = 20
MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MB per uploaded file
MAX_TOTAL_UPLOAD_BYTES = 80 * 1024 * 1024  # 80 MB total per request
MAX_TOTAL_PAGES = 20
MAX_IMAGE_PIXELS = 25_000_000  # 25 MP cap; oversized photos downscaled cleanly
MAX_DECODE_PIXELS = 100_000_000  # Reject >100 MP decompression bombs before decoding
MAX_PDF_RENDER_SIDE = 2400  # Cap PDF render max dimension (~5.7 MP max per page)
MAX_EXTRACT_TEXT_CHARS = 250_000
MAX_EXPORT_PAGES = 100
UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MB streaming read chunks

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif"}
ALLOWED_UPLOAD_EXTS = ALLOWED_IMAGE_EXTS | {".pdf"}
ALLOWED_EXPORT_FONTS = frozenset(
    {
        "David",
        "FrankRuehl",
        "Arial",
        "Times New Roman",
        "Calibri",
        "Georgia",
        "Miriam",
        "Narkisim",
        "Tahoma",
    }
)

app = FastAPI(
    title="Ohr HaKsav Online Studio",
    version=APP_VERSION,
    description="Online Hebrew handwriting OCR and Torah proofreading studio powered by Ohr HaKsav.",
)
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def add_security_headers(request: Request, call_next: Any) -> Any:
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; "
        "object-src 'none'; base-uri 'self'; frame-ancestors 'self'",
    )
    response.headers.setdefault(
        "Strict-Transport-Security",
        "max-age=31536000; includeSubDomains",
    )
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(self), microphone=(), geolocation=()",
    )
    return response


@app.exception_handler(StarletteHTTPException)
async def custom_http_exception_handler(request: Request, exc: StarletteHTTPException) -> Response:
    if request.url.path.startswith("/api/"):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    if exc.status_code == 404:
        html_404 = (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>404 — Page Not Found | Ohr HaKsav</title>"
            "<style>body{font-family:'Segoe UI',system-ui,sans-serif;background:#f4f6fa;color:#182635;"
            "display:grid;place-items:center;min-height:100vh;margin:0;padding:20px;}"
            ".card{background:#fff;border:1px solid #dde4ee;border-radius:14px;padding:28px 32px;"
            "max-width:440px;text-align:center;box-shadow:0 8px 24px rgba(15,41,66,0.08);}"
            "h1{margin:0 0 8px;color:#0f2942;font-size:1.5rem;}p{margin:0 0 18px;color:#5a6a7e;}"
            "a{display:inline-block;background:#0f2942;color:#fff;text-decoration:none;"
            "padding:9px 18px;border-radius:9px;font-weight:600;}</style></head>"
            "<body><div class='card'><h1>Page Not Found</h1>"
            "<p>The page you requested does not exist on Ohr HaKsav Online.</p>"
            "<a href='/'>Return to Ohr HaKsav Studio</a></div></body></html>"
        )
        return HTMLResponse(content=html_404, status_code=404)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


class _ReleasingStreamingResponse(StreamingResponse):
    """Ensures semaphore release runs even if the client disconnects before stream iteration begins."""

    def __init__(self, *args: Any, on_close: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._on_close = on_close

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            if self._on_close is not None:
                self._on_close()


_ocr_engine: Optional[OCREngine] = None
_engine_init_lock = threading.Lock()
_ocr_run_lock = threading.Lock()
_scan_semaphore = threading.BoundedSemaphore(1)


def _get_ocr_engine() -> OCREngine:
    global _ocr_engine
    if _ocr_engine is None:
        with _engine_init_lock:
            if _ocr_engine is None:
                _ocr_engine = OCREngine()
    return _ocr_engine


def _model_checkpoint_exists() -> bool:
    if _ocr_engine is not None:
        return Path(_ocr_engine.checkpoint_path).is_file()
    env_dir = os.environ.get("OHR_HAKSAV_MODEL_DIR") or os.environ.get("KSAV_KOOKER_MODEL_DIR")
    candidates = [
        Path(env_dir) / "mishkefet-v1.pt" if env_dir else None,
        ROOT_DIR / "model_assets" / "mishkefet-v1.pt",
        ROOT_DIR / "models" / "mishkefet-v1.pt",
        Path.home()
        / ".cache/huggingface/hub/models--itayinbar--Mishkefet-v1/snapshots/16380452d62839f369c36f17312c94d5d1af1768/mishkefet-v1.pt",
    ]
    return any(p is not None and p.is_file() for p in candidates)


_GENERIC_CAMERA_STEM_RE = re.compile(
    r"^(?:"
    r"\d{10,}"
    r"|[0-9a-fA-F]{16,}"
    r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    r"|(?:img|pxl|dsc|dcim|photo|media|screenshot|capture|whatsapp[\s_-]?image|signal)[-_ ]?\d{6,}.*"
    r"|(?:image|photo|blob|upload|capture)"
    r")$",
    re.IGNORECASE,
)


def _safe_filename(fname: str) -> str:
    return Path(str(fname or "upload").replace("\\", "/")).name[:120]


def _humanize_page_title(raw_stem: str, page_number: int) -> str:
    """Replaces ugly mobile-camera/share numeric or UUID stems with a clean 'Page N' title."""
    cleaned = (raw_stem or "").strip()
    if not cleaned or _GENERIC_CAMERA_STEM_RE.match(cleaned):
        return f"Page {page_number}"
    return cleaned


def _decode_data_url_image(data_url: str, max_bytes: int = 12 * 1024 * 1024) -> Image.Image:
    """Safely decodes a base64 data:image/... URL into an RGB PIL Image with size/pixel caps."""
    if not isinstance(data_url, str) or not data_url.startswith("data:image/"):
        raise HTTPException(status_code=400, detail="Invalid page image payload.")
    comma_idx = data_url.find(",")
    if comma_idx < 0 or ";base64" not in data_url[:comma_idx].lower():
        raise HTTPException(status_code=400, detail="Unsupported image encoding; expected base64 data URL.")
    b64_part = data_url[comma_idx + 1 :].strip()
    if len(b64_part) > int(max_bytes * 1.4):
        raise HTTPException(status_code=413, detail="Page image payload exceeds maximum allowed size.")
    try:
        raw = base64.b64decode(b64_part, validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not decode base64 page image.")
    if not raw or len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail="Page image payload is empty or too large.")
    try:
        with Image.open(io.BytesIO(raw)) as opened:
            w, h = opened.size
            if w <= 0 or h <= 0 or (w * h) > MAX_DECODE_PIXELS:
                raise HTTPException(status_code=400, detail="Invalid or oversized page image dimensions.")
            return to_rgb_white_bg(ImageOps.exif_transpose(opened))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Could not open page image for region scan.")


def _downscale_if_oversized(img: Image.Image) -> Image.Image:
    w, h = img.size
    if w <= 0 or h <= 0:
        return img
    pixels = w * h
    if pixels <= MAX_IMAGE_PIXELS:
        return img
    scale = math.sqrt(MAX_IMAGE_PIXELS / float(pixels))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return img.resize((new_w, new_h), Image.LANCZOS)


def _encode_preview_data_url(img: Image.Image, max_dim: int = 1600, quality: int = 82) -> str:
    preview = to_rgb_white_bg(img)
    w, h = preview.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        preview = preview.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.LANCZOS)
    buf = io.BytesIO()
    preview.save(buf, format="JPEG", quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _apply_cw_rotation(img: Image.Image, rot_deg: int) -> Image.Image:
    deg = rot_deg % 360
    if deg == 90:
        return img.rotate(-90, expand=True)
    if deg == 180:
        return img.rotate(180, expand=True)
    if deg == 270:
        return img.rotate(-270, expand=True)
    return img


def _normalize_box(box: Any, img_w: int, img_h: int) -> Optional[Dict[str, float]]:
    if not isinstance(box, dict) or img_w <= 0 or img_h <= 0:
        return None
    try:
        x = max(0.0, min(1.0, float(box.get("x", 0)) / float(img_w)))
        y = max(0.0, min(1.0, float(box.get("y", 0)) / float(img_h)))
        w = max(0.0, min(1.0 - x, float(box.get("w", 0)) / float(img_w)))
        h = max(0.0, min(1.0 - y, float(box.get("h", 0)) / float(img_h)))
        return {"x": round(x, 5), "y": round(y, 5), "w": round(w, 5), "h": round(h, 5)}
    except (TypeError, ValueError):
        return None


_PROGRESS_UNITS_RE = re.compile(r"\b(\d+)(?:\s+of\s+|\s*/\s*)(\d+)\b", re.IGNORECASE)


def _parse_progress_units(label: str) -> Tuple[Optional[int], Optional[int]]:
    if not label:
        return None, None
    m = _PROGRESS_UNITS_RE.search(str(label))
    if not m:
        return None, None
    try:
        done = int(m.group(1))
        total = int(m.group(2))
        if total > 0 and 0 <= done <= total:
            return done, total
    except ValueError:
        pass
    return None, None


def _is_engine_mode_warm(
    engine: Any,
    active_lang: str,
    is_sefer_mode: bool,
    is_printed_mode: bool,
) -> bool:
    if is_sefer_mode:
        return getattr(engine, "_sefer_recognizer", None) is not None
    if is_printed_mode:
        return getattr(engine, "_printed_recognizer", None) is not None
    he_ready = getattr(engine, "_recognizer", None) is not None
    en_ready = getattr(engine, "_english_recognizer", None) is not None
    if active_lang == "he":
        return he_ready
    if active_lang == "en":
        return en_ready
    return he_ready and en_ready


def _build_recognize_kwargs(
    engine: Any,
    stateless_le: StatelessLearningEngine,
    progress_callback: Any,
    active_lang: str,
    clean_looseleaf: bool,
    clean_shadows: bool,
    high_accuracy: bool,
    cancel_event: threading.Event,
    auto_crop_desk: bool = True,
    clean_bleedthrough: bool = False,
    handwriting_preset: str = "auto",
) -> Dict[str, Any]:
    """Build per-request kwargs for engine.recognize_page with inspect.signature fallback for mocks."""
    kwargs: Dict[str, Any] = {
        "learning_engine": stateless_le,
        "progress_callback": progress_callback,
        "auto_crop_desk": bool(auto_crop_desk),
        "auto_orient": False,
        "verify_180": True,
        "language_mode": active_lang,
    }
    optional_kwargs: Dict[str, Any] = {
        "clean_looseleaf": bool(clean_looseleaf),
        "clean_shadows_lines": bool(clean_shadows),
        "clean_bleedthrough": bool(clean_bleedthrough),
        "handwriting_preset": str(handwriting_preset or "auto"),
        "high_accuracy": bool(high_accuracy),
        "cancel_event": cancel_event,
    }
    try:
        sig = inspect.signature(engine.recognize_page)
        params = sig.parameters
        accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        for key, val in optional_kwargs.items():
            if accepts_var_kw or key in params:
                kwargs[key] = val
    except (TypeError, ValueError):
        pass
    return kwargs


def _prepare_pages_from_uploads(
    uploads: List[Tuple[str, bytes, int]],
    engine: OCREngine,
    split_spread: bool,
    auto_orient: bool,
    meta_out: Optional[List[Dict[str, Any]]] = None,
    prefer_digital_pdf: bool = False,
    stateless_le: Any = None,
    active_lang: str = "he+en",
) -> List[Tuple[str, Image.Image]]:
    """Decode uploaded images/PDFs, enforce pixel/page caps, rotate, optionally split spreads, and orient."""
    pages: List[Tuple[str, Image.Image]] = []

    def _enqueue_oriented(
        title: str,
        pil_img: Image.Image,
        src_idx: int,
        is_pdf: bool,
        base_rot_deg: int,
        is_spread_split: bool,
        digital_result: Optional[Dict[str, Any]] = None,
    ) -> None:
        if len(pages) >= MAX_TOTAL_PAGES:
            raise HTTPException(
                status_code=400,
                detail=f"Maximum of {MAX_TOTAL_PAGES} pages per web scan exceeded. Use the offline Windows app for larger batches.",
            )
        img_out = _downscale_if_oversized(pil_img)
        rotated_90 = False
        if auto_orient and digital_result is None:
            img_out, rotated_90 = engine.auto_orient_if_sideways(img_out)
        pages.append((title, img_out))
        if meta_out is not None:
            meta_out.append(
                {
                    "source_index": src_idx,
                    "source_is_pdf": is_pdf,
                    "source_rotation": (int(base_rot_deg) + (90 if rotated_90 else 0)) % 360,
                    "is_spread_split": is_spread_split,
                    "digital_result": digital_result,
                }
            )

    for upload_idx, (fname, raw, rot_deg) in enumerate(uploads):
        safe_name = _safe_filename(fname)
        ext = Path(safe_name).suffix.lower()
        raw_stem = Path(safe_name).stem or ""
        is_generic_stem = not raw_stem.strip() or bool(_GENERIC_CAMERA_STEM_RE.match(raw_stem.strip()))
        stem = _humanize_page_title(raw_stem, len(pages) + 1)
        if ext not in ALLOWED_UPLOAD_EXTS:
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {safe_name}")

        if ext == ".pdf":
            try:
                pdf_doc = fitz.open(stream=raw, filetype="pdf")
            except Exception:
                log.exception("Failed to open uploaded PDF '%s'", safe_name)
                raise HTTPException(
                    status_code=400,
                    detail=f"Could not read PDF '{safe_name}'. Please verify it is a valid, unencrypted PDF.",
                )

            try:
                num_pdf_pages = len(pdf_doc)
                if num_pdf_pages == 0:
                    raise HTTPException(status_code=400, detail=f"PDF '{safe_name}' has no pages.")
                if num_pdf_pages > MAX_TOTAL_PAGES or (len(pages) + num_pdf_pages) > MAX_TOTAL_PAGES:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Maximum of {MAX_TOTAL_PAGES} pages per web scan exceeded. Use the offline Windows app for larger batches.",
                    )

                base_scale = 200.0 / 72.0
                for p_idx in range(num_pdf_pages):
                    if len(pages) >= MAX_TOTAL_PAGES:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Maximum of {MAX_TOTAL_PAGES} pages per web scan exceeded. Use the offline Windows app for larger batches.",
                        )
                    page_obj = pdf_doc[p_idx]
                    rect = page_obj.rect
                    max_pt = max(float(rect.width), float(rect.height), 1.0)
                    # Cap rendering scale per page so huge MediaBox PDFs never exceed MAX_PDF_RENDER_SIDE
                    render_scale = max(0.05, min(base_scale, MAX_PDF_RENDER_SIDE / max_pt))
                    mat = fitz.Matrix(render_scale, render_scale)
                    pix = page_obj.get_pixmap(matrix=mat, alpha=False)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    img = _downscale_if_oversized(img)
                    img = _apply_cw_rotation(img, rot_deg)
                    if num_pdf_pages > 1:
                        base_title = f"Page {len(pages) + 1}" if is_generic_stem else f"{stem} (Page {p_idx + 1})"
                    else:
                        base_title = stem
                    digital_res = None
                    if prefer_digital_pdf and (rot_deg % 360 == 0) and not split_spread:
                        digital_res = extract_digital_pdf_page(
                            page_obj,
                            render_scale=render_scale,
                            img_size=img.size,
                            learning_engine=stateless_le,
                            language_mode=active_lang,
                        )
                    if split_spread:
                        spread = engine.detect_and_split_two_page_spread(img, force=False)
                        if spread is not None:
                            right_pg, left_pg = spread
                            _enqueue_oriented(f"{base_title} (Right)", right_pg, upload_idx, True, rot_deg, True)
                            _enqueue_oriented(f"{base_title} (Left)", left_pg, upload_idx, True, rot_deg, True)
                            continue
                    _enqueue_oriented(base_title, img, upload_idx, True, rot_deg, False, digital_result=digital_res)
            except HTTPException:
                raise
            except Exception:
                log.exception("Failed while rendering PDF '%s'", safe_name)
                raise HTTPException(
                    status_code=400,
                    detail=f"Could not render pages from PDF '{safe_name}'.",
                )
            finally:
                pdf_doc.close()
        else:
            try:
                if ext in (".heic", ".heif"):
                    img = to_rgb_white_bg(open_image_safe(raw, filename=safe_name))
                else:
                    with Image.open(io.BytesIO(raw)) as opened:
                        w, h = opened.size
                        if w <= 0 or h <= 0:
                            raise ValueError("Invalid image dimensions")
                        if (w * h) > MAX_DECODE_PIXELS:
                            raise HTTPException(
                                status_code=400,
                                detail=f"Image '{safe_name}' resolution is too large to process safely.",
                            )
                        img = to_rgb_white_bg(ImageOps.exif_transpose(opened))
                if (img.size[0] * img.size[1]) > MAX_DECODE_PIXELS:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Image '{safe_name}' resolution is too large to process safely.",
                    )
            except HTTPException:
                raise
            except RuntimeError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            except Image.DecompressionBombError:
                log.warning("Rejected decompression-bomb image '%s'", safe_name)
                raise HTTPException(
                    status_code=400,
                    detail=f"Image '{safe_name}' resolution is too large to process safely.",
                )
            except Exception:
                log.exception("Failed to read uploaded image '%s'", safe_name)
                raise HTTPException(
                    status_code=400,
                    detail=f"Could not read image '{safe_name}'. Please upload a valid JPG, PNG, WebP, HEIC, BMP, or TIFF file.",
                )

            img = _downscale_if_oversized(img)
            img = _apply_cw_rotation(img, rot_deg)
            if split_spread:
                spread = engine.detect_and_split_two_page_spread(img, force=False)
                if spread is not None:
                    right_pg, left_pg = spread
                    _enqueue_oriented(f"{stem} (Right)", right_pg, upload_idx, False, rot_deg, True)
                    _enqueue_oriented(f"{stem} (Left)", left_pg, upload_idx, False, rot_deg, True)
                    continue
            _enqueue_oriented(stem, img, upload_idx, False, rot_deg, False)

    return pages


def _build_docx_bytes(
    pages_dicts: List[Dict[str, Any]],
    document_title: str,
    document_subtitle: str,
    author_name: str,
    font_name: str,
    layout_mode: str,
    include_page_headers: bool,
    base_direction: str = "auto",
    english_font_name: Optional[str] = None,
    smart_structure: bool = False,
) -> bytes:
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / "OhrHaKsav_Notes.docx"
        export_notes_to_docx(
            pages=pages_dicts,
            output_path=str(out_path),
            document_title=document_title,
            document_subtitle=document_subtitle,
            author_name=author_name,
            font_name=font_name,
            english_font_name=english_font_name,
            layout_mode=layout_mode,
            include_page_headers=include_page_headers,
            base_direction=base_direction,
            smart_structure=smart_structure,
        )
        return out_path.read_bytes()


def _reapply_rules_sync(
    pages: List[Dict[str, Any]],
    user_rules: Any,
    language_mode: str,
) -> Dict[str, Any]:
    stateless_le = StatelessLearningEngine(normalize_user_rules(user_rules))
    active_lang = normalize_language_mode(language_mode)
    results: List[Dict[str, Any]] = []
    total_corrections = 0
    pages_changed = 0

    for idx, pg in enumerate(pages):
        raw_text = str(pg.get("raw_text") or "")
        current_text = str(pg.get("text") or "")
        source_text = raw_text if raw_text else current_text
        new_text, applied = stateless_le.apply_to_document(source_text, language_mode=active_lang)
        changed = new_text != current_text
        if changed:
            pages_changed += 1
        total_corrections += len(applied)
        results.append(
            {
                "page_index": pg.get("page_index", idx),
                "text": new_text,
                "corrections_applied": len(applied),
                "applied": [list(pair) for pair in applied],
                "changed": changed,
            }
        )

    return {
        "pages": results,
        "total_corrections": total_corrections,
        "pages_changed": pages_changed,
    }


class ExtractRulesRequest(BaseModel):
    raw_text: str = Field("", max_length=MAX_EXTRACT_TEXT_CHARS)
    corrected_text: str = Field("", max_length=MAX_EXTRACT_TEXT_CHARS)


class ReapplyPageItem(BaseModel):
    page_index: Optional[int] = None
    raw_text: str = Field("", max_length=MAX_EXTRACT_TEXT_CHARS)
    text: str = Field("", max_length=MAX_EXTRACT_TEXT_CHARS)


class ReapplyRulesRequest(BaseModel):
    pages: List[ReapplyPageItem] = Field(..., min_length=1, max_length=MAX_EXPORT_PAGES)
    user_rules: Any = Field(default_factory=list)
    language_mode: str = "he"


class NormalizedBox(BaseModel):
    x: float = Field(..., ge=0.0, le=1.0)
    y: float = Field(..., ge=0.0, le=1.0)
    w: float = Field(..., gt=0.0, le=1.0)
    h: float = Field(..., gt=0.0, le=1.0)


class ScanRegionRequest(BaseModel):
    image_data_url: str = Field(..., min_length=30, max_length=18_000_000)
    nbox: NormalizedBox
    ocr_language: str = "he+en"
    handwriting_preset: str = "auto"
    clean_looseleaf: bool = True
    clean_shadows: bool = False
    high_accuracy: bool = False
    user_rules: Any = Field(default_factory=list)


class ExportPageItem(BaseModel):
    page_num: int = 1
    title: str = Field("", max_length=300)
    text: str = Field("", max_length=MAX_EXTRACT_TEXT_CHARS)
    date: str = Field("", max_length=120)


class ExportDocxRequest(BaseModel):
    pages: List[ExportPageItem] = Field(..., min_length=1, max_length=MAX_EXPORT_PAGES)
    document_title: str = Field("שיעורי תורה וחידושים", max_length=240)
    document_subtitle: str = Field("", max_length=240)
    author_name: str = Field("", max_length=200)
    font_name: str = "David"
    english_font_name: Optional[str] = None
    layout_mode: Literal["standard", "continuous", "two_column"] = "standard"
    include_page_headers: bool = True
    base_direction: Literal["auto", "ltr", "rtl"] = "auto"
    smart_structure: bool = False


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    ico_path = ROOT_DIR / "assets" / "ohr_haksav.ico"
    if ico_path.is_file():
        return FileResponse(str(ico_path), media_type="image/x-icon")
    return Response(status_code=204)


@app.get("/assets/ohr_haksav.png", include_in_schema=False)
async def brand_png() -> Response:
    png_path = ROOT_DIR / "assets" / "ohr_haksav.png"
    if png_path.is_file():
        return FileResponse(
            str(png_path),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )
    return Response(status_code=404)


@app.get("/robots.txt", include_in_schema=False)
async def robots_txt() -> Response:
    body = "User-agent: *\nAllow: /\nDisallow: /api/\n"
    return Response(
        content=body,
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    model_avail = _model_checkpoint_exists()
    app_config = {
        "version": APP_VERSION,
        "hubUrl": TORAH_TOOLS_HUB_URL,
        "windowsDownloadUrl": OHR_HAKSAV_WINDOWS_URL,
        "modelAvailable": model_avail,
    }
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "version": APP_VERSION,
            "hub_url": TORAH_TOOLS_HUB_URL,
            "public_url": OHR_HAKSAV_PUBLIC_URL,
            "windows_download_url": OHR_HAKSAV_WINDOWS_URL,
            "model_available": model_avail,
            "asset_hash": ASSET_HASH,
            "app_config_json": app_config,
        },
    )


@app.get("/api/health")
async def health() -> JSONResponse:
    en_status = get_english_model_status()
    return JSONResponse(
        {
            "status": "ok",
            "version": APP_VERSION,
            "model_loaded": _ocr_engine is not None and _ocr_engine.is_ready(),
            "model_available": _model_checkpoint_exists(),
            "english_model_available": bool(en_status.get("available")),
            "english_model_variant": en_status.get("active_variant"),
            "english_installed_variants": en_status.get("installed_variants", []),
            "printed_model_available": printed_model_exists(),
            "sefer_model_available": sefer_model_exists(),
            "heif_supported": is_heif_supported(),
            "pdf_export_available": find_libreoffice_soffice() is not None,
        }
    )


def _scan_region_sync(payload: ScanRegionRequest) -> Dict[str, Any]:
    pil_img = _decode_data_url_image(payload.image_data_url)
    img_w, img_h = pil_img.size
    nb = payload.nbox
    px = max(0, min(img_w - 1, int(round(nb.x * img_w))))
    py = max(0, min(img_h - 1, int(round(nb.y * img_h))))
    pw = max(8, min(img_w - px, int(round(nb.w * img_w))))
    ph = max(8, min(img_h - py, int(round(nb.h * img_h))))

    active_lang = normalize_language_mode(payload.ocr_language)
    stateless_le = StatelessLearningEngine(normalize_user_rules(payload.user_rules))
    engine = _get_ocr_engine()

    preset_key = str(payload.handwriting_preset or "auto").strip().lower()
    preset_doc_mode = HANDWRITING_PRESETS.get(preset_key, {}).get("doc_mode")
    is_sefer_mode = (preset_doc_mode == "sefer") and sefer_model_exists()
    is_printed_mode = (preset_doc_mode == "printed") and printed_model_exists()

    with _ocr_run_lock:
        if is_sefer_mode:
            engine.load_sefer_model()
        elif is_printed_mode:
            engine.load_printed_model()
        else:
            if active_lang in ("he", "he+en"):
                engine.load_model()
            if active_lang == "en":
                engine.load_english_model()
        if hasattr(engine, "set_language_mode"):
            engine.set_language_mode(active_lang)
        if hasattr(engine, "set_accuracy_mode"):
            engine.set_accuracy_mode(bool(payload.high_accuracy))

        reg_kwargs: Dict[str, Any] = {
            "learning_engine": stateless_le,
            "language_mode": active_lang,
            "clean_looseleaf": bool(payload.clean_looseleaf),
            "clean_shadows_lines": bool(payload.clean_shadows),
            "high_accuracy": bool(payload.high_accuracy),
        }
        try:
            sig = inspect.signature(engine.recognize_region)
            if "handwriting_preset" in sig.parameters or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            ):
                reg_kwargs["handwriting_preset"] = preset_key
        except (TypeError, ValueError):
            pass

        result = engine.recognize_region(pil_img, (px, py, pw, ph), **reg_kwargs)

    formatted_lines: List[Dict[str, Any]] = []
    raw_lines: List[str] = []
    for line in result.get("lines", []):
        raw_lines.append(line.get("raw_text", ""))
        sub_box = line.get("box")
        if isinstance(sub_box, dict):
            full_box = {
                "x": int(sub_box.get("x", 0)) + px,
                "y": int(sub_box.get("y", 0)) + py,
                "w": int(sub_box.get("w", 0)),
                "h": int(sub_box.get("h", 0)),
            }
        else:
            full_box = {"x": px, "y": py, "w": pw, "h": ph}
        formatted_lines.append(
            {
                "index": len(formatted_lines),
                "text": line.get("text", ""),
                "raw_text": line.get("raw_text", ""),
                "confidence": round(float(line.get("confidence", 1.0)), 4),
                "box": full_box,
                "nbox": _normalize_box(full_box, img_w, img_h),
                "language": line.get("language", active_lang if active_lang != "he+en" else "he"),
                "applied": [list(pair) for pair in line.get("applied", [])],
            }
        )

    return {
        "text": result.get("full_text", ""),
        "raw_text": "\n".join(t for t in raw_lines if t),
        "lines": formatted_lines,
        "language_mode": active_lang,
        "corrections_applied": int(result.get("corrections_applied", 0)),
    }


@app.post("/api/ocr/scan-region")
async def api_scan_region(payload: ScanRegionRequest) -> JSONResponse:
    """Re-scans a user-drawn normalized region on an already-scanned page image."""
    if not _scan_semaphore.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Server busy scanning another notebook — please try again in a few seconds",
        )
    try:
        result = await asyncio.to_thread(_scan_region_sync, payload)
        return JSONResponse(result)
    except HTTPException:
        raise
    except FileNotFoundError:
        log.exception("OCR model checkpoint missing during region scan")
        raise HTTPException(
            status_code=503,
            detail="OCR recognition model is currently unavailable on this server.",
        )
    except Exception:
        log.exception("Unexpected error during web region OCR scan")
        raise HTTPException(
            status_code=500,
            detail="Region scan failed due to an unexpected server error. Please try again.",
        )
    finally:
        _scan_semaphore.release()


@app.post("/api/ocr/extract-rules")
async def api_extract_rules(payload: ExtractRulesRequest) -> JSONResponse:
    pairs = await asyncio.to_thread(
        extract_corrections_with_context,
        payload.raw_text,
        payload.corrected_text,
    )
    return JSONResponse({"pairs": pairs})


@app.post("/api/ocr/reapply-rules")
async def api_reapply_rules(payload: ReapplyRulesRequest) -> JSONResponse:
    pages_dicts = [p.model_dump() for p in payload.pages]
    result = await asyncio.to_thread(
        _reapply_rules_sync,
        pages_dicts,
        payload.user_rules,
        payload.language_mode,
    )
    return JSONResponse(result)


@app.post("/api/ocr/export-docx")
async def api_export_docx(payload: ExportDocxRequest) -> StreamingResponse:
    safe_font = payload.font_name if payload.font_name in ALLOWED_EXPORT_FONTS else "David"
    safe_en_font = (
        payload.english_font_name
        if payload.english_font_name and payload.english_font_name in ALLOWED_EXPORT_FONTS
        else None
    )
    pages_dicts = [p.model_dump() for p in payload.pages]

    try:
        docx_bytes = await asyncio.to_thread(
            _build_docx_bytes,
            pages_dicts,
            payload.document_title,
            payload.document_subtitle,
            payload.author_name,
            safe_font,
            payload.layout_mode,
            payload.include_page_headers,
            payload.base_direction,
            safe_en_font,
            payload.smart_structure,
        )
    except Exception:
        log.exception("Failed to export Word document")
        raise HTTPException(
            status_code=500,
            detail="Failed to generate Word document. Please try again.",
        )

    ascii_clean = re.sub(r"[^A-Za-z0-9._-]+", "_", payload.document_title).strip("_") or "OhrHaKsav_Notes"
    utf8_title = (payload.document_title.strip() or "OhrHaKsav_Notes").replace('"', "").replace("\r", "").replace("\n", "")
    content_disp = (
        f'attachment; filename="{ascii_clean}.docx"; '
        f"filename*=UTF-8''{quote(utf8_title + '.docx')}"
    )
    return StreamingResponse(
        io.BytesIO(docx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": content_disp},
    )


@app.post("/api/ocr/export-markdown")
async def api_export_markdown(payload: ExportDocxRequest) -> StreamingResponse:
    pages_dicts = [p.model_dump() for p in payload.pages]
    with tempfile.TemporaryDirectory() as tmpdir:
        out_p = Path(tmpdir) / "notes.md"
        export_notes_to_markdown(
            pages_dicts,
            str(out_p),
            document_title=payload.document_title,
            document_subtitle=payload.document_subtitle,
            author_name=payload.author_name,
            include_page_headers=payload.include_page_headers,
            base_direction=payload.base_direction,
        )
        md_bytes = out_p.read_bytes()
    ascii_clean = re.sub(r"[^A-Za-z0-9._-]+", "_", payload.document_title).strip("_") or "OhrHaKsav_Notes"
    utf8_title = (payload.document_title.strip() or "OhrHaKsav_Notes").replace('"', "").replace("\r", "").replace("\n", "")
    return StreamingResponse(
        io.BytesIO(md_bytes),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{ascii_clean}.md"; filename*=UTF-8\'\'{quote(utf8_title + ".md")}'},
    )


@app.post("/api/ocr/export-html")
async def api_export_html(payload: ExportDocxRequest) -> StreamingResponse:
    safe_font = payload.font_name if payload.font_name in ALLOWED_EXPORT_FONTS else "David"
    safe_en_font = (
        payload.english_font_name
        if payload.english_font_name and payload.english_font_name in ALLOWED_EXPORT_FONTS
        else None
    )
    pages_dicts = [p.model_dump() for p in payload.pages]
    with tempfile.TemporaryDirectory() as tmpdir:
        out_p = Path(tmpdir) / "notes.html"
        export_notes_to_html(
            pages_dicts,
            str(out_p),
            document_title=payload.document_title,
            document_subtitle=payload.document_subtitle,
            author_name=payload.author_name,
            font_name=safe_font,
            english_font_name=safe_en_font,
            include_page_headers=payload.include_page_headers,
            base_direction=payload.base_direction,
        )
        html_bytes = out_p.read_bytes()
    ascii_clean = re.sub(r"[^A-Za-z0-9._-]+", "_", payload.document_title).strip("_") or "OhrHaKsav_Notes"
    utf8_title = (payload.document_title.strip() or "OhrHaKsav_Notes").replace('"', "").replace("\r", "").replace("\n", "")
    return StreamingResponse(
        io.BytesIO(html_bytes),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{ascii_clean}.html"; filename*=UTF-8\'\'{quote(utf8_title + ".html")}'},
    )


@app.post("/api/ocr/export-pdf")
async def api_export_pdf(payload: ExportDocxRequest) -> StreamingResponse:
    safe_font = payload.font_name if payload.font_name in ALLOWED_EXPORT_FONTS else "David"
    safe_en_font = (
        payload.english_font_name
        if payload.english_font_name and payload.english_font_name in ALLOWED_EXPORT_FONTS
        else None
    )
    pages_dicts = [p.model_dump() for p in payload.pages]
    if find_libreoffice_soffice() is None:
        raise HTTPException(
            status_code=503,
            detail="PDF export requires LibreOffice on this server. Export Word (.docx) or HTML (.html) and use Save as PDF.",
        )

    def _build_pdf() -> bytes:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_p = Path(tmpdir) / "OhrHaKsav_Notes.pdf"
            export_notes_to_pdf(
                pages=pages_dicts,
                output_path=str(out_p),
                document_title=payload.document_title,
                document_subtitle=payload.document_subtitle,
                author_name=payload.author_name,
                font_name=safe_font,
                english_font_name=safe_en_font,
                layout_mode=payload.layout_mode,
                include_page_headers=payload.include_page_headers,
                base_direction=payload.base_direction,
                smart_structure=payload.smart_structure,
            )
            return out_p.read_bytes()

    try:
        pdf_bytes = await asyncio.to_thread(_build_pdf)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception:
        log.exception("Failed to export PDF document")
        raise HTTPException(status_code=500, detail="Failed to generate PDF document. Please try again.")

    ascii_clean = re.sub(r"[^A-Za-z0-9._-]+", "_", payload.document_title).strip("_") or "OhrHaKsav_Notes"
    utf8_title = (payload.document_title.strip() or "OhrHaKsav_Notes").replace('"', "").replace("\r", "").replace("\n", "")
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{ascii_clean}.pdf"; filename*=UTF-8\'\'{quote(utf8_title + ".pdf")}'},
    )


@app.post("/api/ocr/scan-stream")
async def scan_stream(
    request: Request,
    files: List[UploadFile] = File(...),
    rotations: str = Form("[]"),
    clean_looseleaf: bool = Form(True),
    clean_shadows: bool = Form(False),
    clean_bleedthrough: bool = Form(False),
    handwriting_preset: str = Form("auto"),
    high_accuracy: bool = Form(False),
    split_spread: bool = Form(False),
    auto_orient: bool = Form(True),
    auto_crop_desk: bool = Form(True),
    prefer_digital_pdf: bool = Form(False),
    ocr_language: str = Form("he+en"),
    user_rules: str = Form("[]"),
) -> StreamingResponse:
    """Stream real-time NDJSON progress and per-page OCR + bounding-box results."""
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum of {MAX_FILES_PER_REQUEST} files per scan request exceeded.",
        )

    if not _scan_semaphore.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Server busy scanning another notebook — please try again in a few seconds",
        )

    release_lock = threading.Lock()
    released = False

    def _release_scan_semaphore_once() -> None:
        nonlocal released
        with release_lock:
            if not released:
                released = True
                _scan_semaphore.release()

    handed_off_to_stream = False
    try:
        if len(user_rules) > MAX_USER_RULES_JSON_CHARS:
            raise HTTPException(status_code=413, detail="User rules payload exceeds maximum allowed size.")
        try:
            parsed_rotations = json.loads(rotations) if rotations.strip() else []
            if not isinstance(parsed_rotations, list):
                parsed_rotations = []
        except json.JSONDecodeError:
            parsed_rotations = []

        uploads: List[Tuple[str, bytes, int]] = []
        total_upload_bytes = 0
        for idx, up in enumerate(files):
            fname = _safe_filename(up.filename or f"page_{idx + 1}.jpg")
            ext = Path(fname).suffix.lower()
            if ext not in ALLOWED_UPLOAD_EXTS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported file '{fname}'. Upload JPG, PNG, WebP, HEIC, BMP, TIFF, or PDF.",
                )

            chunks: List[bytes] = []
            file_bytes = 0
            try:
                while True:
                    chunk = await up.read(UPLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    file_bytes += len(chunk)
                    total_upload_bytes += len(chunk)
                    if file_bytes > MAX_FILE_BYTES:
                        raise HTTPException(status_code=413, detail=f"'{fname}' exceeds 25 MB limit")
                    if total_upload_bytes > MAX_TOTAL_UPLOAD_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail="Total upload size exceeds the 80 MB per-scan limit.",
                        )
                    chunks.append(chunk)
            finally:
                await up.close()

            raw = b"".join(chunks)
            if not raw:
                raise HTTPException(status_code=400, detail=f"File '{fname}' is empty")

            rot_val = 0
            if idx < len(parsed_rotations):
                try:
                    rot_val = int(parsed_rotations[idx]) % 360
                except (TypeError, ValueError):
                    rot_val = 0
            uploads.append((fname, raw, rot_val))

        stateless_le = StatelessLearningEngine(normalize_user_rules(user_rules))
        engine = _get_ocr_engine()
        prepared_meta: List[Dict[str, Any]] = []
        prepared_pages = await asyncio.to_thread(
            _prepare_pages_from_uploads,
            uploads,
            engine,
            split_spread,
            auto_orient,
            prepared_meta,
            bool(prefer_digital_pdf),
            stateless_le,
            normalize_language_mode(ocr_language),
        )
        if not prepared_pages:
            raise HTTPException(status_code=400, detail="No pages found in uploaded files")

        async def event_stream() -> AsyncGenerator[bytes, None]:
            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[Dict[str, Any] | None] = asyncio.Queue()
            cancel_event = threading.Event()

            def emit(payload: Dict[str, Any]) -> None:
                if cancel_event.is_set():
                    return
                try:
                    loop.call_soon_threadsafe(queue.put_nowait, payload)
                except RuntimeError:
                    pass

            def worker() -> None:
                worker_t0 = time.monotonic()
                try:
                    total_pages = len(prepared_pages)
                    active_lang = normalize_language_mode(ocr_language)
                    preset_key = str(handwriting_preset or "auto").strip().lower()
                    preset_doc_mode = HANDWRITING_PRESETS.get(preset_key, {}).get("doc_mode")
                    is_sefer_mode = (preset_doc_mode == "sefer") and sefer_model_exists()
                    is_printed_mode = (preset_doc_mode == "printed") and printed_model_exists()
                    all_digital = bool(prepared_meta) and all(
                        m.get("digital_result") is not None for m in prepared_meta
                    )
                    model_warm = True if all_digital else _is_engine_mode_warm(
                        engine, active_lang, is_sefer_mode, is_printed_mode
                    )
                    stage_msg = (
                        "Extracting embedded Unicode text from digital PDF..."
                        if all_digital
                        else (
                            "Loading offline Sefer / Rashi / Niqqud OCR engine..."
                            if is_sefer_mode
                            else (
                                "Loading offline typed/printed Hebrew & English OCR engine..."
                                if is_printed_mode
                                else {
                                    "he": "Loading Hebrew handwriting recognition model...",
                                    "he+en": "Loading automatic Hebrew & English OCR engine...",
                                    "en": "Loading offline English OCR model...",
                                }.get(active_lang, "Loading OCR model...")
                            )
                        )
                    )
                    emit(
                        {
                            "type": "progress",
                            "pct": 5,
                            "stage": stage_msg,
                            "phase": "digital" if all_digital else "model_load",
                            "page_index": 0,
                            "total_pages": total_pages,
                            "model_warm": model_warm,
                            "is_digital_pdf": all_digital,
                            "elapsed_ms": int(round((time.monotonic() - worker_t0) * 1000)),
                        }
                    )

                    if cancel_event.is_set():
                        return

                    with _ocr_run_lock:
                        if cancel_event.is_set():
                            return
                        if not all_digital:
                            if is_sefer_mode:
                                engine.load_sefer_model()
                            elif is_printed_mode:
                                engine.load_printed_model()
                            else:
                                if active_lang in ("he", "he+en"):
                                    engine.load_model()
                                if active_lang == "en":
                                    engine.load_english_model()
                            emit(
                                {
                                    "type": "progress",
                                    "pct": 7,
                                    "stage": "Model ready — preparing page...",
                                    "phase": "preprocess",
                                    "page_index": 0,
                                    "total_pages": total_pages,
                                    "model_warm": True,
                                    "is_digital_pdf": False,
                                    "elapsed_ms": int(round((time.monotonic() - worker_t0) * 1000)),
                                }
                            )
                        if hasattr(engine, "set_language_mode"):
                            engine.set_language_mode(active_lang)
                        engine.clean_looseleaf = bool(clean_looseleaf)
                        engine.clean_shadows_lines = bool(clean_shadows)
                        engine.check_upside_down = True
                        if hasattr(engine, "set_accuracy_mode"):
                            engine.set_accuracy_mode(bool(high_accuracy))

                        for page_idx, (page_title, pil_img) in enumerate(prepared_pages):
                            if cancel_event.is_set():
                                break

                            slice_start = 8 + int(round((page_idx / total_pages) * 90))
                            slice_span = max(1, int(round(90.0 / total_pages)))
                            page_meta_early = prepared_meta[page_idx] if page_idx < len(prepared_meta) else {}
                            digital_res = page_meta_early.get("digital_result")
                            page_is_digital = digital_res is not None

                            def on_page_progress(done: int, total: int, label: str) -> None:
                                if cancel_event.is_set():
                                    return
                                frac = done / float(max(1, total))
                                pct = min(98, slice_start + int(round(frac * slice_span)))
                                page_pct = max(0, min(100, int(round(frac * 100))))
                                unit_done, unit_total = _parse_progress_units(label)
                                if page_is_digital:
                                    phase = "digital"
                                elif page_pct <= 12:
                                    phase = "preprocess"
                                elif page_pct >= 96:
                                    phase = "post"
                                else:
                                    phase = "ocr"
                                payload_ev: Dict[str, Any] = {
                                    "type": "progress",
                                    "pct": pct,
                                    "stage": f"Page {page_idx + 1}/{total_pages} ({page_title}): {label}",
                                    "phase": phase,
                                    "page_index": page_idx,
                                    "page_pct": page_pct,
                                    "total_pages": total_pages,
                                    "model_warm": True,
                                    "is_digital_pdf": page_is_digital,
                                    "elapsed_ms": int(round((time.monotonic() - worker_t0) * 1000)),
                                }
                                if unit_done is not None and unit_total is not None:
                                    payload_ev["unit_done"] = unit_done
                                    payload_ev["unit_total"] = unit_total
                                emit(payload_ev)

                            if page_is_digital:
                                on_page_progress(100, 100, "Extracted digital PDF text!")
                                result = digital_res
                            else:
                                on_page_progress(0, 100, "Preparing page...")
                                rec_kwargs = _build_recognize_kwargs(
                                    engine=engine,
                                    stateless_le=stateless_le,
                                    progress_callback=on_page_progress,
                                    active_lang=active_lang,
                                    clean_looseleaf=clean_looseleaf,
                                    clean_shadows=clean_shadows,
                                    high_accuracy=high_accuracy,
                                    cancel_event=cancel_event,
                                    auto_crop_desk=auto_crop_desk,
                                    clean_bleedthrough=clean_bleedthrough,
                                    handwriting_preset=handwriting_preset,
                                )
                                result = engine.recognize_page(pil_img, **rec_kwargs)
                            if cancel_event.is_set() or not isinstance(result, dict):
                                break

                            img_w, img_h = result.get("image_size", pil_img.size)
                            flipped_180 = bool(result.get("flipped_180"))
                            preview_img = pil_img.rotate(180) if flipped_180 else pil_img
                            formatted_lines: List[Dict[str, Any]] = []
                            raw_lines: List[str] = []
                            for line in result.get("lines", []):
                                raw_lines.append(line.get("raw_text", ""))
                                lbox = line.get("box")
                                if flipped_180 and isinstance(lbox, dict) and img_w > 0 and img_h > 0:
                                    lbox = {
                                        "x": max(0, int(img_w) - int(lbox.get("x", 0)) - int(lbox.get("w", 0))),
                                        "y": max(0, int(img_h) - int(lbox.get("y", 0)) - int(lbox.get("h", 0))),
                                        "w": int(lbox.get("w", 0)),
                                        "h": int(lbox.get("h", 0)),
                                    }
                                formatted_lines.append(
                                    {
                                        "index": line.get("index", len(formatted_lines)),
                                        "text": line.get("text", ""),
                                        "raw_text": line.get("raw_text", ""),
                                        "confidence": round(float(line.get("confidence", 1.0)), 4),
                                        "box": lbox,
                                        "nbox": _normalize_box(lbox, img_w, img_h),
                                        "language": line.get("language", active_lang if active_lang != "he+en" else "he"),
                                        "applied": [list(pair) for pair in line.get("applied", [])],
                                    }
                                )

                            page_meta = prepared_meta[page_idx] if page_idx < len(prepared_meta) else {}
                            emit(
                                {
                                    "type": "page_result",
                                    "page_index": page_idx,
                                    "page_num": page_idx + 1,
                                    "title": page_title,
                                    "language_mode": active_lang,
                                    "handwriting_preset": preset_key,
                                    "image_data_url": _encode_preview_data_url(preview_img),
                                    "image_width": img_w,
                                    "image_height": img_h,
                                    "source_index": page_meta.get("source_index", page_idx),
                                    "source_is_pdf": bool(page_meta.get("source_is_pdf", False)),
                                    "source_rotation": int(page_meta.get("source_rotation", 0)),
                                    "is_spread_split": bool(page_meta.get("is_spread_split", False)),
                                    "flipped_180": bool(flipped_180),
                                    "lines": formatted_lines,
                                    "full_text": result.get("full_text", ""),
                                    "raw_text": "\n".join(t for t in raw_lines if t),
                                    "corrections_applied": int(result.get("corrections_applied", 0)),
                                }
                            )

                    if not cancel_event.is_set():
                        emit(
                            {
                                "type": "done",
                                "pct": 100,
                                "stage": "Scan complete!",
                                "phase": "done",
                                "total_pages": len(prepared_pages),
                                "elapsed_ms": int(round((time.monotonic() - worker_t0) * 1000)),
                            }
                        )
                except HTTPException as exc:
                    emit({"type": "error", "detail": str(exc.detail)})
                except FileNotFoundError:
                    log.exception("OCR model checkpoint missing during web scan")
                    emit(
                        {
                            "type": "error",
                            "detail": "OCR recognition model is currently unavailable on this server.",
                        }
                    )
                except Exception:
                    log.exception("Unexpected error during web OCR scan")
                    emit(
                        {
                            "type": "error",
                            "detail": "OCR scan failed due to an unexpected server error. Please try again.",
                        }
                    )
                finally:
                    try:
                        loop.call_soon_threadsafe(queue.put_nowait, None)
                    except RuntimeError:
                        pass

            task = asyncio.create_task(asyncio.to_thread(worker))
            try:
                while True:
                    if await request.is_disconnected():
                        cancel_event.set()
                        break
                    try:
                        item = await asyncio.wait_for(queue.get(), timeout=0.5)
                    except asyncio.TimeoutError:
                        continue
                    if item is None:
                        break
                    yield (json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8")
            finally:
                cancel_event.set()
                try:
                    await task
                except Exception:
                    pass
                _release_scan_semaphore_once()

        handed_off_to_stream = True
        return _ReleasingStreamingResponse(
            event_stream(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            on_close=_release_scan_semaphore_once,
        )
    finally:
        if not handed_off_to_stream:
            _release_scan_semaphore_once()
