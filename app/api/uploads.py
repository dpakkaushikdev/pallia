"""The one way a photo or a PDF comes in (Q-8, 24 Dec 2026): read, sized, checked, shrunk, named and kept.

Sixteen routers each did this by hand, with limits of 3, 4 and 5 MB. The limit is one now, ``MAX_UPLOAD_MB`` (4): Vercel
refuses a request over about 4.5 MB before the app sees it, so 5 never worked. Everything here is blocking work, so an
endpoint that takes a file is a plain ``def`` and runs on a worker thread; in an ``async def`` one photo being shrunk
would hold up every other request of the instance.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from hashlib import sha256

from fastapi import HTTPException, UploadFile

from app.config import settings
from app.services.eee_taxi_files import shrink_image, store_proof

MAX_MB = settings.max_upload_mb
MAX_BYTES = MAX_MB * 1024 * 1024
PDF = ("application/pdf", ".pdf")
PICTURES = {"PNG": ("image/png", ".png"), "JPEG": ("image/jpeg", ".jpg"), "WEBP": ("image/webp", ".webp")}


@dataclass(frozen=True)
class Kept:
    """A file ready to keep: a picture already shrunk, the name with the suffix it now has."""
    data: bytes
    content_type: str
    suffix: str
    name: str
    digest: str   # of the file as it was sent, so the same file sent again is known after shrinking

    def store(self, row, folder: str, thumb: bool = False) -> list[str]:
        """On a row with proof_* columns and its id set. Returns the storage keys it replaces, to delete after the commit."""
        stale = store_proof(row, folder, self.data, self.content_type, self.suffix, thumb=thumb)
        row.proof_name, row.proof_type = self.name, self.content_type
        return stale


def validate_file(data: bytes) -> tuple[str, str]:
    """The kind of a file by opening it, never by its name: (content type, suffix), or a 400."""
    if data.startswith(b"%PDF-"):
        from pypdf import PdfReader
        try:
            if not PdfReader(io.BytesIO(data)).pages:
                raise ValueError("Empty PDF")
        except Exception as exc:
            raise HTTPException(400, "This PDF cannot be read.") from exc
        return PDF
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as image:
            found = PICTURES.get(image.format)
            image.verify()
            if found:
                return found
    except Exception:   # noqa: BLE001 - Pillow raises SyntaxError, not an OSError, on a broken PNG (23 Dec 2026): a 400, never a 500
        pass
    raise HTTPException(400, "Upload a PDF, PNG, JPG or WebP image.")


def _name(filename: str | None, suffix: str, fallback: str) -> str:
    base = "".join(ch for ch in (filename or "").replace("\\", "/").split("/")[-1] if ord(ch) >= 32).strip()
    stem, _, extension = base.rpartition(".")
    if stem and extension.isalnum() and len(extension) <= 5:   # "DS-123.v2 final" has no extension to take off
        base = stem
    return (base or fallback)[:200] + suffix


def read_upload(upload: UploadFile | None, what: str = "The file", fallback: str = "document", picture: bool = False) -> Kept | None:
    """The file as it will be kept, or None when none came. ``picture``: a PDF is refused."""
    raw = upload.file.read(MAX_BYTES + 1) if upload is not None else b""
    if not raw:
        return None
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, f"{what} must be {MAX_MB} MB or smaller.")
    content_type, suffix = validate_file(raw)
    data = raw
    if content_type != PDF[0]:
        data, content_type, suffix = shrink_image(raw, content_type, suffix)
    elif picture:
        raise HTTPException(400, f"{what} must be a photo, not a PDF.")
    return Kept(data, content_type, suffix, _name(upload.filename, suffix, fallback), sha256(raw).hexdigest())


def need_upload(upload: UploadFile | None, missing: str, status: int = 400, **kwargs) -> Kept:
    kept = read_upload(upload, **kwargs)
    if kept is None:
        raise HTTPException(status, missing)
    return kept
