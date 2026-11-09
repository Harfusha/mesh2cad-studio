"""Bounded validation for project reference photos."""
from __future__ import annotations

import warnings
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError


MAX_REFERENCE_PHOTO_BYTES = 10 * 1024 * 1024
MAX_REFERENCE_PHOTO_PIXELS = 40_000_000
MAX_REFERENCE_PHOTO_SIDE = 12_000
_FORMATS = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


class ReferencePhotoError(ValueError):
    """Photo failed the bounded, content-based validation rules."""


def inspect_reference_photo(path: Path) -> dict[str, int | str]:
    """Return safe display metadata; reject disguised, oversized, or unsafe images."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ReferencePhotoError("PHOTO_NOT_FOUND")
    size = path.stat().st_size
    if size <= 0:
        raise ReferencePhotoError("EMPTY_PHOTO")
    if size > MAX_REFERENCE_PHOTO_BYTES:
        raise ReferencePhotoError("PHOTO_SIZE_LIMIT")
    if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise ReferencePhotoError("UNSUPPORTED_PHOTO_TYPE")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as image:
                media_type = _FORMATS.get(image.format or "")
                if media_type is None:
                    raise ReferencePhotoError("UNSUPPORTED_PHOTO_CONTENT")
                width, height = image.size
                if width <= 0 or height <= 0 or max(width, height) > MAX_REFERENCE_PHOTO_SIDE:
                    raise ReferencePhotoError("PHOTO_DIMENSIONS_LIMIT")
                if width * height > MAX_REFERENCE_PHOTO_PIXELS:
                    raise ReferencePhotoError("PHOTO_PIXEL_LIMIT")
                image.verify()
        # Verify pixel data as well as container/header integrity.
        with Image.open(path) as image:
            image.load()
            image = ImageOps.exif_transpose(image)
            width, height = image.size
    except ReferencePhotoError:
        raise
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ReferencePhotoError("INVALID_IMAGE") from exc
    return {
        "media_type": media_type,
        "width": int(width),
        "height": int(height),
        "size_bytes": int(size),
        "original_name": path.name[:120],
    }
