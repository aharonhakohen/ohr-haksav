# -*- coding: utf-8 -*-
"""
Ohr HaKsav - Safe Image Loader with optional iPhone HEIC/HEIF support.
Falls back cleanly with a clear plain-English message if pillow-heif is not installed.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import BinaryIO, Union

from PIL import Image, ImageOps

HEIF_EXTENSIONS = frozenset({".heic", ".heif"})
SUPPORTED_IMAGE_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif",
})

_HEIF_REGISTERED = False
_HEIF_AVAILABLE: bool | None = None


def is_heif_supported() -> bool:
    """Attempts to register pillow-heif once and reports whether HEIC/HEIF decoding is available."""
    global _HEIF_REGISTERED, _HEIF_AVAILABLE
    if _HEIF_AVAILABLE is not None:
        return _HEIF_AVAILABLE
    try:
        import pillow_heif

        if not _HEIF_REGISTERED:
            pillow_heif.register_heif_opener()
            _HEIF_REGISTERED = True
        _HEIF_AVAILABLE = True
    except Exception:
        _HEIF_AVAILABLE = False
    return _HEIF_AVAILABLE


def is_heif_filename(name: str) -> bool:
    return Path(name or "").suffix.lower() in HEIF_EXTENSIONS


def open_image_safe(source: Union[str, os.PathLike, bytes, BinaryIO], filename: str = "") -> Image.Image:
    """Opens any supported image (including HEIC/HEIF when pillow-heif is installed) and applies EXIF rotation."""
    label = filename or (str(source) if isinstance(source, (str, os.PathLike)) else "image")
    is_heif = is_heif_filename(label)
    if is_heif and not is_heif_supported():
        raise RuntimeError(
            f"'{os.path.basename(label)}' is an iPhone HEIC/HEIF photo. "
            "Install optional support with 'pip install pillow-heif', or export/share the photo as JPG/PNG."
        )
    if is_heif:
        is_heif_supported()
    stream: Union[str, os.PathLike, BinaryIO]
    if isinstance(source, (bytes, bytearray)):
        stream = io.BytesIO(source)
    else:
        stream = source
    with Image.open(stream) as opened:
        img = ImageOps.exif_transpose(opened).copy()
    return img
