"""Bounded validation for project reference photos."""

from __future__ import annotations

import warnings
from io import BytesIO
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
_EXTENSION_MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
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
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_REFERENCE_PHOTO_BYTES + 1)
    except OSError as exc:
        raise ReferencePhotoError("PHOTO_NOT_FOUND") from exc
    if len(raw) != size:
        raise ReferencePhotoError("PHOTO_CHANGED_DURING_READ")
    return inspect_reference_photo_bytes(raw, path.name)


def inspect_reference_photo_bytes(raw: bytes, filename: str) -> dict[str, int | str]:
    """Validate an already hash-verified project photo without reopening its path."""
    name = Path(filename).name[:120]
    size = len(raw)
    if size <= 0:
        raise ReferencePhotoError("EMPTY_PHOTO")
    if size > MAX_REFERENCE_PHOTO_BYTES:
        raise ReferencePhotoError("PHOTO_SIZE_LIMIT")
    expected_media_type = _EXTENSION_MEDIA_TYPES.get(Path(name).suffix.lower())
    if expected_media_type is None:
        raise ReferencePhotoError("UNSUPPORTED_PHOTO_TYPE")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as image:
                media_type = _FORMATS.get(image.format or "")
                if media_type is None:
                    raise ReferencePhotoError("UNSUPPORTED_PHOTO_CONTENT")
                if media_type != expected_media_type:
                    raise ReferencePhotoError("PHOTO_EXTENSION_MISMATCH")
                width, height = image.size
                if (
                    width <= 0
                    or height <= 0
                    or max(width, height) > MAX_REFERENCE_PHOTO_SIDE
                ):
                    raise ReferencePhotoError("PHOTO_DIMENSIONS_LIMIT")
                if width * height > MAX_REFERENCE_PHOTO_PIXELS:
                    raise ReferencePhotoError("PHOTO_PIXEL_LIMIT")
                image.verify()
        # Verify pixel data as well as container/header integrity.
        with Image.open(BytesIO(raw)) as image:
            image.load()
            oriented = ImageOps.exif_transpose(image)
            width, height = oriented.size
    except ReferencePhotoError:
        raise
    except (
        OSError,
        ValueError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ReferencePhotoError("INVALID_IMAGE") from exc
    return {
        "media_type": media_type,
        "width": int(width),
        "height": int(height),
        "size_bytes": int(size),
        "original_name": name,
    }
