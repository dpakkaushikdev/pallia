"""Small pictures of photos kept in file storage: made once, and for an older photo on first asking."""
import io
from types import SimpleNamespace

from PIL import Image

from app.services import eee_taxi_files, file_store
from app.services.file_store import FileStoreError


class FakeStore:
    def __init__(self):
        self.files, self.reads = {}, []

    def put(self, key, data, content_type):
        self.files[key] = data

    def get(self, key):
        self.reads.append(key)
        if key not in self.files:
            raise FileStoreError(f"{key} is not there")
        return self.files[key]


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (1200, 900), "green").save(out, format="JPEG")
    return out.getvalue()


def _store(monkeypatch) -> FakeStore:
    store = FakeStore()
    monkeypatch.setattr(file_store, "enabled", lambda: True)
    monkeypatch.setattr(file_store, "put", store.put)
    monkeypatch.setattr(file_store, "get", store.get)
    return store


def test_saving_a_photo_keeps_its_small_picture_beside_it(monkeypatch):
    store = _store(monkeypatch)
    row = SimpleNamespace(id="e1", proof_key=None, proof_data=None, proof_type="image/jpeg")

    eee_taxi_files.store_proof(row, "driver-entries", _photo(), "image/jpeg", ".jpg", thumb=True)

    small_key = eee_taxi_files.thumb_key(row.proof_key)
    assert set(store.files) == {row.proof_key, small_key} and len(store.files[small_key]) < 6000
    assert eee_taxi_files.proof_thumb(row) == store.files[small_key]
    assert store.reads == [small_key]   # the list never reads the full photo


def test_an_older_photo_gets_its_small_picture_on_first_asking_and_keeps_it(monkeypatch):
    store = _store(monkeypatch)
    store.files["driver-entries/e2/proof-old.jpg"] = _photo()
    row = SimpleNamespace(id="e2", proof_key="driver-entries/e2/proof-old.jpg", proof_data=None, proof_type="image/jpeg")

    first = eee_taxi_files.proof_thumb(row)
    store.reads.clear()
    second = eee_taxi_files.proof_thumb(row)

    assert first and first == second
    assert store.reads == ["driver-entries/e2/proof-old.jpg.thumb.jpg"]   # the full photo was read once only


def test_replacing_or_removing_a_photo_names_its_small_picture_too(monkeypatch):
    _store(monkeypatch)
    row = SimpleNamespace(id="e3", proof_key="driver-entries/e3/proof-a.jpg", proof_data=None, proof_type="image/jpeg")
    assert eee_taxi_files.proof_keys(row) == ["driver-entries/e3/proof-a.jpg", "driver-entries/e3/proof-a.jpg.thumb.jpg"]
    stale = eee_taxi_files.store_proof(row, "driver-entries", _photo(), "image/jpeg", ".jpg", thumb=True)
    assert stale == ["driver-entries/e3/proof-a.jpg", "driver-entries/e3/proof-a.jpg.thumb.jpg"]


def test_a_pdf_has_no_small_picture():
    row = SimpleNamespace(id="e4", proof_key=None, proof_data=b"%PDF-1.4", proof_type="application/pdf")
    assert eee_taxi_files.proof_thumb(row) is None
