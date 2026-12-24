"""Read and write the files behind EEE-Taxi invoices and uploaded documents.

Each file lives in file storage when it is configured (the row keeps the key)
and in the row's own column otherwise. Rows written before storage was turned
on still hold their bytes, so every read checks the key first, then the column.
"""
from __future__ import annotations

import io
import uuid
import zlib

from loguru import logger

from app.services import file_store
from app.services.file_store import FileStoreError

# kind -> (column holding the bytes, column holding the storage key)
INVOICE_FILES = {
    "pdf": ("pdf_data", "pdf_key"),
    "signed_pdf": ("signed_pdf_data", "signed_pdf_key"),
    "signed_invoice": ("signed_invoice_data", "signed_invoice_key"),
}
PDF = "application/pdf"
# A printed A4 page at about 170 dpi; phone photos and scans are far larger.
MAX_IMAGE_SIDE = 2000
SMALL_ENOUGH = 20 * 1024   # a picture this light is kept as it came
JPEG_QUALITY = 80
# The small picture a list shows beside an entry: a few KB, made once and kept by the phone, so a list of
# fifty photos costs less than one full photo. The full photo is read only when someone opens it.
THUMB_SIDE = 160
THUMB_QUALITY = 70
THUMB_TYPE = "image/jpeg"
# The address of a small picture changes when its photo does, so a browser may keep it for good.
THUMB_HEADERS = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}


def _read(key: str | None, load_column) -> bytes | None:
    """*load_column* is called only when needed, so an unread column stays unread."""
    if key:
        try:
            return file_store.get(key)
        except FileStoreError:
            fallback = load_column()
            if not fallback:
                raise
            logger.warning("File storage read failed for {}; using the database copy.", key)
            return bytes(fallback)
    value = load_column()
    return bytes(value) if value else None


def invoice_file(inv, kind: str) -> bytes | None:
    data_attr, key_attr = INVOICE_FILES[kind]
    return _read(getattr(inv, key_attr, None), lambda: getattr(inv, data_attr))


def set_invoice_file(inv, kind: str, data: bytes | None) -> list[str]:
    """Save (or clear, with None) one invoice file.

    Returns storage keys that are no longer referenced; remove them with
    ``file_store.delete`` once the database change has been committed.
    """
    data_attr, key_attr = INVOICE_FILES[kind]
    old_key = getattr(inv, key_attr, None)
    stale = [old_key] if old_key else []
    new_key = None
    if data is not None and file_store.enabled():
        candidate = f"invoices/{inv.batch_id}/{inv.id}/{kind}-{uuid.uuid4().hex[:8]}.pdf"
        try:
            file_store.put(candidate, data, PDF)
            new_key = candidate
        except FileStoreError as exc:
            # Billing must not stop because storage is unreachable.
            logger.error("{} Keeping this PDF in the database instead.", exc)
    setattr(inv, key_attr, new_key)
    setattr(inv, data_attr, None if new_key else data)
    return stale


def invoice_file_keys(inv) -> list[str]:
    return [key for _, key_attr in INVOICE_FILES.values() if (key := getattr(inv, key_attr, None))]


def document_bytes(document) -> bytes:
    return _read(getattr(document, "storage_key", None), lambda: document.data) or b""


def store_document(entry_id: str, data: bytes, content_type: str, suffix: str) -> tuple[bytes, str | None]:
    """Returns (bytes for the row's column, storage key)."""
    if file_store.enabled():
        key = f"documents/{entry_id}/{uuid.uuid4().hex}{suffix}"
        try:
            file_store.put(key, data, content_type)
            return b"", key
        except FileStoreError as exc:
            logger.error("{} Keeping this document in the database instead.", exc)
    return data, None


def proof_bytes(row) -> bytes:
    """A proof of payment kept on a row with proof_key / proof_data (a challan, a submitted salary month)."""
    return _read(row.proof_key, lambda: row.proof_data) or b""


def store_proof(row, folder: str, data: bytes, content_type: str, suffix: str, thumb: bool = False) -> list[str]:
    """Keep a row's proof of payment (in storage when it is on, else in the row). The row needs its id set.
    ``thumb``: the row is shown in a list with its photo, so a small picture is kept beside the photo.
    Returns the storage keys of a proof it replaces, to delete once the change is committed."""
    stale = (proof_keys(row) if thumb else [row.proof_key]) if row.proof_key else []
    key = None
    if file_store.enabled():
        candidate = f"{folder}/{row.id}/proof-{uuid.uuid4().hex[:8]}{suffix}"
        try:
            file_store.put(candidate, data, content_type)
            key = candidate
        except FileStoreError as exc:
            logger.error("{} Keeping this proof of payment in the database instead.", exc)
    row.proof_key, row.proof_data = key, None if key else data
    if key and thumb and content_type.startswith("image/"):
        _keep_thumb(key, make_thumb(data))
    return stale


def thumb_key(key: str) -> str:
    return f"{key}.thumb.jpg"


def proof_keys(row) -> list[str]:
    """The storage keys of a row's photo and of its small picture, to delete with the row."""
    return [row.proof_key, thumb_key(row.proof_key)] if row.proof_key else []


def make_thumb(data: bytes) -> bytes | None:
    """A photo as a small JPEG for a list; None when the bytes are not a picture."""
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.thumbnail((THUMB_SIDE, THUMB_SIDE))
            page = Image.new("RGBA", image.size, "white")
            page.alpha_composite(image)
            output = io.BytesIO()
            page.convert("RGB").save(output, format="JPEG", quality=THUMB_QUALITY, optimize=True)
    except (OSError, ValueError) as exc:
        logger.warning("No small picture could be made: {}", exc)
        return None
    return output.getvalue()


def _keep_thumb(key: str, small: bytes | None) -> None:
    """Best effort: without it the small picture is made again on first asking."""
    if not small:
        return
    try:
        file_store.put(thumb_key(key), small, THUMB_TYPE)
    except FileStoreError as exc:
        logger.warning("{} The small picture will be made when it is first asked for.", exc)


def thumb_version(row) -> str:
    """A short word that changes when the row's photo does ("" when it has no photo to show small): part of
    the small picture's address, so a phone keeps the picture until the photo is replaced."""
    if not (row.proof_type or "").startswith("image/"):
        return ""
    stamp = row.proof_key or f"{row.proof_name}|{getattr(row, 'updated_at', '')}|{getattr(row, 'created_at', '')}"
    return f"{zlib.crc32(stamp.encode()):08x}"


def proof_thumb(row) -> bytes | None:
    """The small picture of a row's photo; None for a PDF or no photo.

    It is kept in storage beside the photo. A photo saved before small pictures were kept gets its own the
    first time it is asked for, so the full photo is read from storage once and never again for a list.
    """
    if not (row.proof_type or "").startswith("image/"):
        return None
    if not (row.proof_key and file_store.enabled()):
        full = proof_bytes(row)
        return make_thumb(full) if full else None
    try:
        return file_store.get(thumb_key(row.proof_key))
    except FileStoreError:
        pass   # not made yet
    small = make_thumb(proof_bytes(row))
    _keep_thumb(row.proof_key, small)
    return small


def document_keys(files) -> list[str]:
    return [key for file in files if (key := getattr(file, "storage_key", None))]


def shrink_image(data: bytes, content_type: str, suffix: str) -> tuple[bytes, str, str]:
    """Scale a scan or phone photo down to print size; keep the original if that is not smaller.

    A PNG is tried both ways (Q-8, measured on stored files): a map is a quarter of its size as a JPEG, while a
    screenshot of text is bigger as a JPEG and a third of its size as a PNG of 256 colours, its letters still sharp."""
    from PIL import Image, ImageOps

    if len(data) <= SMALL_ENOUGH:
        return data, content_type, suffix
    try:
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
            page = Image.new("RGBA", image.size, "white")
            page.alpha_composite(image)
            flat, output = page.convert("RGB"), io.BytesIO()
            flat.save(output, format="JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
            small, kind = output.getvalue(), ("image/jpeg", ".jpg")
            if content_type == "image/png":
                output = io.BytesIO()
                flat.quantize(256).save(output, format="PNG", optimize=True)
                if len(output.getvalue()) < len(small):
                    small, kind = output.getvalue(), ("image/png", ".png")
    except (OSError, ValueError) as exc:
        logger.warning("Image kept at its original size: {}", exc)
        return data, content_type, suffix
    if len(small) >= len(data):
        return data, content_type, suffix
    return small, *kind
