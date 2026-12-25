"""One way in for every photo and PDF, one limit, and pictures kept as small as they stay readable (Q-8, 24 Dec 2026)."""
from __future__ import annotations

import ast
import inspect
import io
import random
import re
from functools import lru_cache
from pathlib import Path

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageDraw

from app.api.uploads import MAX_BYTES, MAX_MB, need_upload, read_upload
from app.config import Settings
from app.database import SessionLocal, init_db
from app.main import app
from app.services.eee_taxi_documents import _image_pdf
from app.services.eee_taxi_files import shrink_image

ROOT = Path(__file__).resolve().parents[1]


def _bytes(image, kind="PNG", **options) -> bytes:
    out = io.BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def _screenshot() -> Image.Image:
    """Black words on white, a coloured bar: what an e-mail screenshot is."""
    image = Image.new("RGB", (1000, 640), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1000, 40), fill="#1a73e8")
    rng = random.Random(1)
    for y in range(60, 620, 14):
        draw.text((20, y), " ".join("".join(rng.choices("abcdefghijklmnopqrstuvwxyz", k=rng.randint(2, 9))) for _ in range(24)), fill="#202124")
    return image


@lru_cache
def _map() -> Image.Image:
    """Thousands of shades: what a map or a photo is."""
    small = Image.effect_noise((60, 40), 80).convert("RGB")
    return small.resize((1500, 1000), Image.BICUBIC)


def _file(data: bytes, name: str = "a.png") -> UploadFile:
    return UploadFile(io.BytesIO(data), filename=name)


def test_the_limit_is_one_and_four():
    assert Settings(_env_file=None).max_upload_mb == 4 and MAX_BYTES == MAX_MB * 1024 * 1024
    with pytest.raises(HTTPException) as refused:
        read_upload(_file(b"%PDF-" + b"0" * MAX_BYTES), "The bill")
    assert refused.value.status_code == 413 and refused.value.detail == f"The bill must be {MAX_MB} MB or smaller."
    for path in [*(ROOT / "app/static").glob("*.js"), ROOT / "app/static/index.html"]:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"(?<![\d.])[35] MB\b|(?<![\d.])[35] \* 1024 \* 1024", text), f"{path.name} still speaks of another limit"


def test_a_screenshot_stays_a_png_and_a_map_becomes_a_jpeg_each_the_smaller():
    words, picture = _bytes(_screenshot()), _bytes(_map())
    data, kind, suffix = shrink_image(words, "image/png", ".png")
    assert (kind, suffix) == ("image/png", ".png") and len(data) < len(words)
    assert Image.open(io.BytesIO(data)).mode == "P"
    data, kind, suffix = shrink_image(picture, "image/png", ".png")
    assert (kind, suffix) == ("image/jpeg", ".jpg") and len(data) < len(picture) / 2


def test_the_words_of_a_shrunk_screenshot_are_as_dark_as_they_were():
    before = _screenshot()
    after = Image.open(io.BytesIO(shrink_image(_bytes(before), "image/png", ".png")[0])).convert("RGB")
    assert after.size == before.size
    worst = max(abs(a - b) for x, y in zip((before.tobytes(),), (after.tobytes(),)) for a, b in zip(x, y))
    assert worst <= 40


def test_a_file_is_named_for_what_it_became_and_known_by_what_was_sent():
    kept = read_upload(_file(_bytes(_map()), "C:\\scans\\toll slip.PNG"))
    assert kept.name == "toll slip.jpg" and kept.content_type == "image/jpeg"
    assert kept.digest == read_upload(_file(_bytes(_map()))).digest
    assert read_upload(_file(_bytes(_map()), "DS-123.4567 final"), fallback="x").name == "DS-123.4567 final.jpg"
    assert read_upload(_file(_bytes(_map()), "")).name == "document.jpg"


def test_nothing_sent_a_pdf_for_a_photo_and_a_broken_file_are_refused_in_words():
    assert read_upload(None) is None and read_upload(_file(b"")) is None
    for call, words in ((lambda: need_upload(None, "Attach the bill."), "Attach the bill."),
                        (lambda: read_upload(_file(b"not a picture")), "Upload a PDF"),
                        (lambda: read_upload(_file(_bytes(_map())[:400])), "Upload a PDF"),
                        (lambda: read_upload(_file(_one_page_pdf()), "The selfie", picture=True), "must be a photo")):
        with pytest.raises(HTTPException) as refused:
            call()
        assert refused.value.status_code == 400 and words in refused.value.detail


def _one_page_pdf() -> bytes:
    return _image_pdf(_bytes(Image.new("RGB", (50, 50), "white"), "JPEG"), (200, 200))


def test_a_jpeg_goes_into_the_invoice_as_it_is():
    """It was saved again at a higher quality, which added size and no sharpness."""
    photo = _bytes(_map(), "JPEG", quality=80)
    page = _image_pdf(photo, (595, 842))
    assert len(page) < len(photo) + 4096
    turned = _map().copy()
    exif = turned.getexif()
    exif[0x0112] = 6                           # a phone held upright: this one does have to be drawn again
    from pypdf import PdfReader
    image = PdfReader(io.BytesIO(_image_pdf(_bytes(turned, "JPEG", exif=exif), (595, 842)))).pages[0].images[0].image
    assert image.size == (1000, 1500)


def test_a_screenshot_goes_into_the_invoice_without_loss():
    from pypdf import PdfReader
    kept = shrink_image(_bytes(_screenshot()), "image/png", ".png")[0]
    page = _image_pdf(kept, (595, 842))
    assert len(page) < len(_bytes(_screenshot(), "JPEG", quality=88)) / 2     # what used to go in
    drawn = PdfReader(io.BytesIO(page)).pages[0].images[0].image.convert("RGB")
    assert drawn.tobytes() == Image.open(io.BytesIO(kept)).convert("RGB").tobytes()


def test_an_endpoint_that_takes_a_photo_never_runs_on_the_event_loop():
    """Shrinking a photo there holds up every other request of the instance. (The invoice run's CSVs are its own.)"""
    for path in (ROOT / "app/api").glob("*.py"):
        if path.name in ("eee_taxi.py", "eee_taxi_clients.py"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.AsyncFunctionDef):
                assert "UploadFile" not in ast.unparse(node.args), f"{path.name}: {node.name}"
        text = path.read_text(encoding="utf-8")
        assert path.name == "uploads.py" or "shrink_image(" not in text, f"{path.name} shrinks a picture by hand"
    assert app and not inspect.iscoroutinefunction(read_upload)


def test_a_master_is_read_once_a_request_and_a_save_in_it_is_seen():
    """The driver's home alone asks for the drivers three times: they are read from the table once a transaction, each
    caller gets copies of its own, and what is saved in the same request is what the next read gives."""
    from sqlalchemy import event
    from app.database import engine
    from app.services import eee_taxi_drivers as drivers
    from tests.conftest import seed_drivers
    init_db()
    reads = []
    note = lambda conn, cursor, statement, *rest: reads.append(1) if statement.lstrip().upper().startswith("SELECT") and "FROM eee_taxi_drivers" in statement else None   # noqa: E731
    with SessionLocal() as db:
        before = drivers.get_driver_rows(db)
        try:
            seed_drivers(db, [drivers.DriverRow(name="A", truein_id="EEED/VK/1", driver_id="d1")])
            db.commit()
            event.listen(engine, "before_cursor_execute", note)
            first = drivers.get_driver_rows(db)
            first[0].name = "changed by a caller"
            assert [row.name for row in drivers.get_driver_rows(db)] == ["A"] and [row.name for row in drivers.get_driver_rows(db)] == ["A"]
            assert len(reads) == 1
            drivers.save_driver_rows(db, [drivers.DriverRow(name="B", truein_id="EEED/VK/1", driver_id="d1")], "t")
            assert [row.name for row in drivers.get_driver_rows(db)] == ["B"]
        finally:
            event.remove(engine, "before_cursor_execute", note)
            seed_drivers(db, before)
            db.commit()
