"""The map a trip ran, and the documents filed from the close form (the user, 22 Dec 2026)."""
from datetime import datetime, timedelta

import pytest

from app.database import Base, SessionLocal, engine
from app.models import EeeTaxiDocumentEntry, EeeTaxiMisTrip
from app.services import eee_taxi_trip_docs as docs
from app.services import eee_taxi_trip_map as trip_map
from app.services.eee_taxi_mis import MisTrip
from tests.test_eee_taxi_mis import ENDPOINT, _booked, client, headers  # noqa: F401  (fixtures)

IST = timedelta(hours=5, minutes=30)


def _trip(**over):
    """A booked EY trip, closed, as the close form would send it."""
    return MisTrip(**{**_booked(), "company_name": "EY", "route_no": "EY-7781", "date": "2026-12-20",
                      "pickup_time": "09:00", "drop_time": "11:30", "trip_end_date": "2026-12-20",
                      "total_kms": "38", "trip_fare": "1800", **over})


@pytest.fixture()
def papers():
    """A clean document store around each test: these entries are keyed by route and outlive a trip."""
    Base.metadata.create_all(bind=engine)

    def wipe():
        with SessionLocal() as db:
            db.query(EeeTaxiDocumentEntry).delete()
            db.commit()
    wipe()
    yield
    wipe()


# ---- which trips want a map ----

def test_ey_wants_a_map_on_every_trip_and_pwc_only_on_its_rentals():
    assert docs.map_wanted(_trip(company_name="EY"))
    assert docs.map_wanted(_trip(company_name="EY", trip_type="P2P"))
    assert docs.map_wanted(_trip(company_name="PWC", trip_type="Rental"))
    assert not docs.map_wanted(_trip(company_name="PWC", trip_type="P2P"))
    assert not docs.map_wanted(_trip(company_name="Decathlon"))


def test_a_client_with_no_document_profile_is_offered_nothing():
    assert docs.offer(_trip(company_name="Capgemini")) == {
        "profile": "", "categories": [], "map": False, "why": ""}


def test_ey_is_offered_the_email_screenshot_and_pwc_is_not():
    assert "email_screenshot" in docs.offer(_trip(company_name="EY"))["categories"]
    # The four the invoice always expects, in the order it attaches them.
    assert docs.offer(_trip(company_name="PWC", trip_type="Rental"))["categories"] == [
        "ds", "parking", "toll_mcd", "gps"]


def test_a_trip_with_no_cab_says_why_no_map_can_be_drawn():
    offer = docs.offer(_trip(cab_no=""))
    assert offer["map"] is False and "cab number" in offer["why"]


def test_an_open_trip_is_still_offered_the_map_because_the_drop_time_is_what_the_close_form_is_for():
    """Found in the browser: the offer is read before the drop time is typed, so it must not judge the window."""
    offer = docs.offer(_trip(drop_time="", trip_end_date=""))
    assert offer["map"] is True and offer["why"] == ""


def test_drawing_a_map_with_no_drop_time_says_why(monkeypatch):
    monkeypatch.setattr("app.services.intellicar.is_configured", lambda: True)
    with SessionLocal() as db, pytest.raises(docs.MapNotDrawn, match="window"):
        docs.draw_map(db, _trip(drop_time="", trip_end_date=""), "s@e.com")


# ---- the window the tracker is asked for ----

def test_the_window_is_the_pickup_to_drop_in_utc_with_a_little_either_side():
    start, end = trip_map.window(_trip())
    # 09:00 IST on 20 Dec is 03:30 UTC; four minutes come off the front and go on the back.
    assert start == datetime(2026, 12, 20, 3, 30) - trip_map.BEFORE
    assert end == datetime(2026, 12, 20, 6, 0) + trip_map.AFTER


def test_a_drop_after_midnight_with_no_end_date_runs_into_the_next_day():
    start, end = trip_map.window(_trip(pickup_time="23:00", drop_time="01:15", trip_end_date=""))
    assert (end - start) - trip_map.BEFORE - trip_map.AFTER == timedelta(hours=2, minutes=15)


def test_a_window_longer_than_a_working_day_is_taken_as_mistyped_and_asks_nothing():
    assert trip_map.window(_trip(drop_time="11:30", trip_end_date="2026-12-22")) is None


def test_times_that_cannot_be_read_give_no_window():
    """The form refuses "morning" before it gets here; the window still has to stand on its own."""
    class Odd:
        date, trip_end_date = "2026-12-20", ""
        pickup_time, drop_time = "morning", "11:30"
    assert trip_map.window(Odd()) is None
    Odd.date = "not a date"
    Odd.pickup_time = "09:00"
    assert trip_map.window(Odd()) is None
    assert trip_map.window(_trip(drop_time="")) is None


# ---- the drawing ----

def test_a_trail_is_thinned_to_a_drawable_number_of_points():
    many = [(28.5 + n / 100000, 77.1 + n / 100000) for n in range(5000)]
    kept = trip_map._thin(many)
    assert len(kept) <= 901
    assert kept[0] == many[0] and kept[-1] == many[-1]


def test_one_spot_still_gets_a_box_wide_enough_to_draw():
    south, north, west, east = trip_map._box([(28.5103, 77.1716), (28.5103, 77.1716)])
    assert north > south and east > west


def test_the_zoom_never_asks_for_more_tiles_than_the_map_holds():
    # Delhi to Jaipur: far too wide for a close zoom, so the zoom has to come down.
    zoom = trip_map._zoom_for(26.9, 28.7, 75.7, 77.3)
    assert trip_map.MIN_ZOOM <= zoom <= trip_map.MAX_ZOOM
    x0, y0 = trip_map._project(28.7, 75.7, zoom)
    x1, y1 = trip_map._project(26.9, 77.3, zoom)
    assert (x1 - x0) <= trip_map.WIDE and (y1 - y0) <= trip_map.TALL


def test_the_map_is_drawn_even_when_not_one_tile_comes_back(monkeypatch):
    """A tile server that is down costs the background, never the route."""
    monkeypatch.setattr(trip_map, "_tile", _no_tiles)
    picture = trip_map.draw([(28.50, 77.16), (28.52, 77.19), (28.54, 77.21)],
                            "EY - EY-7781 - 2026-12-20", ("Cab HR55ZZ0001", "09:00 to 11:30"))
    assert picture[:8] == b"\x89PNG\r\n\x1a\n"
    from io import BytesIO

    from PIL import Image
    with Image.open(BytesIO(picture)) as drawn:
        assert drawn.width > 200 and drawn.height > 200 + trip_map.CAPTION
        # Somewhere on it is the blue of the route.
        assert any(abs(r - 21) < 30 and abs(g - 101) < 30 and abs(b - 192) < 30
                   for r, g, b in drawn.convert("RGB").getdata())


def _no_tiles(z, x, y):
    raise OSError("offline")


# ---- filing a document against the trip's route ----

def test_a_file_is_filed_under_the_route_and_the_entry_is_ready_for_the_invoice(papers):
    with SessionLocal() as db:
        entry = docs.entry_for(db, "ey", "EY-7781", "sanjay@eeetaxi.com")
        assert docs.put_file(db, entry, "ds", b"%PDF-1.4 slip", "ds.pdf", "application/pdf", "sanjay@eeetaxi.com")
        db.commit()
    with SessionLocal() as db:
        saved = db.query(EeeTaxiDocumentEntry).filter_by(client_profile="ey", route_no="EY-7781").one()
        assert saved.is_saved is True            # the invoice run only reads saved entries
        assert [f.category for f in saved.files] == ["ds"]


def test_the_same_file_twice_is_filed_once(papers):
    with SessionLocal() as db:
        entry = docs.entry_for(db, "ey", "EY-9000", "sanjay@eeetaxi.com")
        assert docs.put_file(db, entry, "ds", b"%PDF-1.4 x", "ds.pdf", "application/pdf", "s@e.com")
        assert not docs.put_file(db, entry, "ds", b"%PDF-1.4 x", "ds.pdf", "application/pdf", "s@e.com")
        db.commit()
        assert len(entry.files) == 1


def test_a_redrawn_map_replaces_the_one_before_it(papers):
    with SessionLocal() as db:
        entry = docs.entry_for(db, "ey", "EY-9100", "s@e.com")
        docs.replace_file(db, entry, "gps", b"\x89PNG one", "a.png", "image/png", "s@e.com")
        docs.replace_file(db, entry, "gps", b"\x89PNG two", "b.png", "image/png", "s@e.com")
        db.commit()
        maps = [f for f in entry.files if f.category == "gps"]
        assert len(maps) == 1 and maps[0].filename == "b.png"


def test_a_trip_with_no_route_number_has_nothing_to_file_against(papers):
    with SessionLocal() as db, pytest.raises(ValueError, match="DS no/Route No"):
        docs.entry_for(db, "ey", "   ", "s@e.com")


def test_the_route_is_matched_however_it_is_spaced_and_cased(papers):
    with SessionLocal() as db:
        first = docs.entry_for(db, "ey", "ey 7781", "s@e.com")
        db.commit()
        again = docs.entry_for(db, "ey", "  EY   7781 ", "s@e.com")
        assert again.id == first.id


# ---- the map, end to end, with the tracker faked ----

def _fake_trail(monkeypatch, points):
    monkeypatch.setattr("app.services.intellicar.is_configured", lambda: True)
    monkeypatch.setattr(trip_map, "trail", lambda cab, start, end: points)
    monkeypatch.setattr(trip_map, "_tile", _no_tiles)


def test_the_map_is_drawn_and_filed_as_the_gps_document(papers, monkeypatch):
    _fake_trail(monkeypatch, [(28.50, 77.16), (28.51, 77.18), (28.53, 77.20)])
    with SessionLocal() as db:
        out = docs.draw_map(db, _trip(), "sanjay@eeetaxi.com")
        assert out["drawn"] is True and out["points"] == 3
        entry = db.query(EeeTaxiDocumentEntry).filter_by(client_profile="ey", route_no="EY-7781").one()
        gps = [f for f in entry.files if f.category == "gps"]
        assert len(gps) == 1 and gps[0].content_type == "image/png"
        assert docs.filed(db, "ey", "EY-7781") == {"gps": 1}


def test_a_map_already_filed_is_not_drawn_again_unless_it_is_asked_for(papers, monkeypatch):
    _fake_trail(monkeypatch, [(28.50, 77.16), (28.53, 77.20)])
    with SessionLocal() as db:
        docs.draw_map(db, _trip(), "s@e.com")
        assert docs.draw_map(db, _trip(), "s@e.com") == {"drawn": False, "already": True, "route_no": "EY-7781"}
        assert docs.draw_map(db, _trip(), "s@e.com", force=True)["drawn"] is True


def test_a_tracker_with_nothing_to_say_is_a_plain_reason_and_no_document(papers, monkeypatch):
    _fake_trail(monkeypatch, [])
    with SessionLocal() as db, pytest.raises(docs.MapNotDrawn, match="no trail"):
        docs.draw_map(db, _trip(), "s@e.com")


def test_no_tracker_set_up_is_a_plain_reason(papers, monkeypatch):
    monkeypatch.setattr("app.services.intellicar.is_configured", lambda: False)
    with SessionLocal() as db, pytest.raises(docs.MapNotDrawn, match="not set up"):
        docs.draw_map(db, _trip(), "s@e.com")


def test_a_pwc_point_to_point_trip_is_refused_a_map(papers, monkeypatch):
    monkeypatch.setattr("app.services.intellicar.is_configured", lambda: True)
    with SessionLocal() as db, pytest.raises(docs.MapNotDrawn, match="does not carry"):
        docs.draw_map(db, _trip(company_name="PWC", trip_type="P2P"), "s@e.com")


# ---- through the API ----

def _make(client, headers, **over):
    made = client.post(ENDPOINT, json=_trip(**over).model_dump(), headers=headers)
    assert made.status_code == 201, made.text
    return made.json()["id"]


def test_the_close_form_is_told_what_to_offer(client, headers, papers):
    trip_id = _make(client, headers)
    body = client.get(f"{ENDPOINT}/{trip_id}/documents", headers=headers).json()
    assert body["profile"] == "ey" and body["map"] is True
    assert body["categories"] == ["ds", "parking", "toll_mcd", "gps", "email_screenshot"]
    assert body["filed"] == {}


def test_a_document_attached_at_close_reaches_the_invoice_store(client, headers, papers):
    trip_id = _make(client, headers, route_no="EY-7788")
    out = client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers, data={"category": "ds"},
                      files={"file": ("slip.pdf", _pdf(), "application/pdf")})
    assert out.status_code == 200, out.text
    assert out.json()["filed"] == {"ds": 1}
    with SessionLocal() as db:
        assert db.query(EeeTaxiDocumentEntry).filter_by(client_profile="ey", route_no="EY-7788").one().is_saved


def test_a_category_the_client_does_not_use_is_refused(client, headers, papers):
    trip_id = _make(client, headers, company_name="PWC", trip_type="Rental", route_no="PWC-11")
    out = client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers,
                      data={"category": "email_screenshot"}, files={"file": ("x.pdf", _pdf(), "application/pdf")})
    assert out.status_code == 400


def test_a_client_whose_invoice_carries_no_documents_is_refused(client, headers, papers):
    trip_id = _make(client, headers, company_name="Capgemini", route_no="CG-1")
    out = client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers, data={"category": "ds"},
                      files={"file": ("x.pdf", _pdf(), "application/pdf")})
    assert out.status_code == 400 and "no supporting documents" in out.json()["detail"]


def test_a_file_that_is_neither_a_pdf_nor_a_picture_is_refused(client, headers, papers):
    trip_id = _make(client, headers, route_no="EY-7799")
    out = client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers, data={"category": "ds"},
                      files={"file": ("x.txt", b"just words", "text/plain")})
    assert out.status_code == 400
    # A PNG that is broken inside (Pillow raises SyntaxError on it) is a 400 too, never a 500 (23 Dec 2026).
    broken = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + b"\x00\x00\x00\x02\x00\x00\x00\x02\x08\x06\x00\x00\x00" + b"\x72\xb6\x0d\x24" \
        + b"\x00\x00\x00\x1cIDAT" + b"x" * 28 + b"\x00\x00\x00\x00" + b"\x00\x00\x00\x00IEND\xaeB`\x82"
    out = client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers, data={"category": "ds"},
                      files={"file": ("shot.png", broken, "image/png")})
    assert out.status_code == 400 and "opens" in out.json()["detail"]
    # And a sound one, as a pasted screenshot arrives, is filed.
    import io as _io

    from PIL import Image
    buf = _io.BytesIO()
    Image.new("RGB", (64, 40), "orange").save(buf, format="PNG")
    out = client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers, data={"category": "toll_mcd"},
                      files={"file": ("Toll / MCD 2026-12-23T10-00-00.png", buf.getvalue(), "image/png")})
    assert out.status_code == 200, out.text
    assert out.json()["files"]["toll_mcd"][0]["content_type"] in ("image/jpeg", "image/png")


def test_the_map_endpoint_says_why_when_it_cannot_draw_one(client, headers, papers, monkeypatch):
    monkeypatch.setattr("app.services.intellicar.is_configured", lambda: False)
    trip_id = _make(client, headers, route_no="EY-7700")
    out = client.post(f"{ENDPOINT}/{trip_id}/gps-map", headers=headers)
    assert out.status_code == 422 and "not set up" in out.json()["detail"]


def test_the_map_endpoint_draws_and_files_it(client, headers, papers, monkeypatch):
    _fake_trail(monkeypatch, [(28.50, 77.16), (28.52, 77.19)])
    trip_id = _make(client, headers, route_no="EY-7711")
    out = client.post(f"{ENDPOINT}/{trip_id}/gps-map", headers=headers)
    assert out.status_code == 200 and out.json()["drawn"] is True
    assert client.get(f"{ENDPOINT}/{trip_id}/documents", headers=headers).json()["filed"] == {"gps": 1}


def test_an_entry_made_at_close_carries_the_trips_date_so_the_documents_tab_can_find_it(client, headers, papers):
    """The user, 23 Dec 2026: DEL-GUR-5126-S7NB found in History but not under Documents. That list filters by
    document date, and an entry made at close had none."""
    from datetime import date as _date
    trip_id = _make(client, headers, route_no="EY-7733", date="2026-12-17")
    client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers, data={"category": "ds"},
                files={"file": ("a.pdf", _pdf(), "application/pdf")})
    with SessionLocal() as db:
        entry = db.query(EeeTaxiDocumentEntry).filter_by(client_profile="ey", route_no="EY-7733").one()
        assert entry.document_date == _date(2026, 12, 17)
    # The Documents tab's own list, filtered to that day, now finds it.
    found = client.get("/api/eee-taxi/documents?document_date_from=2026-12-17&document_date_to=2026-12-17&search=EY-7733",
                       headers=headers).json()
    assert [one["route_no"] for one in found["entries"]] == ["EY-7733"]


def test_a_filed_document_opens_inline_and_can_be_removed_from_the_close_form(client, headers, papers):
    trip_id = _make(client, headers, route_no="EY-7744")
    client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers, data={"category": "parking"},
                files={"file": ("slip.pdf", _pdf(), "application/pdf")})
    client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers, data={"category": "parking"},
                files={"file": ("slip2.pdf", _pdf() + b"\n%second", "application/pdf")})
    state = client.get(f"{ENDPOINT}/{trip_id}/documents", headers=headers).json()
    assert state["filed"] == {"parking": 2} and [f["filename"] for f in state["files"]["parking"]] == ["slip.pdf", "slip2.pdf"]
    first = state["files"]["parking"][0]["id"]
    opened = client.get(f"{ENDPOINT}/{trip_id}/documents/{first}", headers=headers)
    assert opened.status_code == 200 and opened.headers["content-type"] == "application/pdf"
    assert opened.headers["content-disposition"].startswith("inline;") and opened.content.startswith(b"%PDF")
    gone = client.delete(f"{ENDPOINT}/{trip_id}/documents/{first}", headers=headers)
    assert gone.status_code == 200 and gone.json()["filed"] == {"parking": 1}
    assert client.get(f"{ENDPOINT}/{trip_id}/documents/{first}", headers=headers).status_code == 404
    assert client.get(f"{ENDPOINT}/{trip_id}/documents/nosuchfile", headers=headers).status_code == 404


def test_a_trip_that_is_gone_is_a_404(client, headers):
    assert client.get(f"{ENDPOINT}/nosuchtrip/documents", headers=headers).status_code == 404


def test_the_trip_row_is_untouched_by_filing_a_document(client, headers, papers):
    """Filing paperwork must not edit the trip: the invoice reads the sheet, not the document store."""
    trip_id = _make(client, headers, route_no="EY-7722")
    with SessionLocal() as db:
        before = dict(db.get(EeeTaxiMisTrip, trip_id).data)
    client.post(f"{ENDPOINT}/{trip_id}/documents", headers=headers, data={"category": "ds"},
                files={"file": ("a.pdf", _pdf(), "application/pdf")})
    with SessionLocal() as db:
        assert db.get(EeeTaxiMisTrip, trip_id).data == before


def _pdf() -> bytes:
    """A real one-page PDF, because the upload is checked with pypdf as the Documents tab checks it."""
    import io

    from reportlab.pdfgen import canvas
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(595, 842))
    page.drawString(60, 760, "Duty slip")
    page.save()
    return out.getvalue()


# ---- what the invoice expects against what is filed: the Documents column and the Docs to file tab (23 Dec 2026) ----

def test_what_a_trip_needs_follows_the_invoice_rule():
    # EY: DS, the map and the e-mail screenshot on every trip; a slip only when there is money for it.
    assert docs.required_documents(_trip()) == ("ds", "gps", "email_screenshot")
    assert docs.required_documents(_trip(parking="120", toll="0")) == ("ds", "parking", "gps", "email_screenshot")
    assert docs.required_documents(_trip(mcd="100")) == ("ds", "toll_mcd", "gps", "email_screenshot")
    # PWC: the two on a rental, nothing on a point-to-point with no slips to show.
    assert docs.required_documents(_trip(company_name="PWC", trip_type="Rental")) == ("ds", "gps")
    assert docs.required_documents(_trip(company_name="PWC", trip_type="P2P")) == ()
    assert docs.required_documents(_trip(company_name="PWC", trip_type="P2P", toll="60")) == ("toll_mcd",)
    assert docs.required_documents(_trip(company_name="Capgemini", parking="500")) == ()


def test_the_list_carries_each_trips_count_of_documents_and_the_tab_counts_the_closed_ones_short(client, headers, papers):
    done = _make(client, headers, route_no="EY-9001", date="2026-12-21", drop_time="11:30", trip_end_date="2026-12-21",
                 total_kms="30", trip_fare="1500", driver_hours="3")
    short = _make(client, headers, route_no="EY-9002", date="2026-12-21", drop_time="11:30", trip_end_date="2026-12-21",
                  total_kms="30", trip_fare="1500", driver_hours="3", parking="80")
    still_open = _make(client, headers, route_no="EY-9003", date="2026-12-21", drop_time="", trip_end_date="", total_kms="", trip_fare="")
    plain = _make(client, headers, company_name="Capgemini", route_no="CG-9004", date="2026-12-21", trip_end_date="2026-12-21")
    for category in ("ds", "gps", "email_screenshot"):
        client.post(f"{ENDPOINT}/{done}/documents", headers=headers, data={"category": category},
                    files={"file": (f"{category}.pdf", _pdf() + category.encode(), "application/pdf")})
    client.post(f"{ENDPOINT}/{short}/documents", headers=headers, data={"category": "ds"},
                files={"file": ("ds.pdf", _pdf(), "application/pdf")})
    page = client.get(f"{ENDPOINT}?date_from=2026-12-21&date_to=2026-12-21", headers=headers).json()
    by_id = {one["id"]: one["docs"] for one in page["trips"]}
    assert by_id[done] == {"need": 3, "have": 3, "missing": [], "closed": True}
    assert by_id[short] == {"need": 4, "have": 1, "missing": ["Parking", "GPS map", "Email screenshot"], "closed": True}
    assert by_id[still_open] == {"need": 3, "have": 0, "missing": ["DS", "GPS map", "Email screenshot"], "closed": False}
    assert by_id[plain] is None
    # The tab counts the closed trips that are short, and lists exactly those; an open trip is the Open tab's.
    assert page["summary"]["docs_missing"] == 1
    listed = client.get(f"{ENDPOINT}?date_from=2026-12-21&date_to=2026-12-21&view=docs", headers=headers).json()
    assert [one["id"] for one in listed["trips"]] == [short] and listed["total"] == 1
    # The column's values, as the filter popup asks for them, work on that tab too.
    values = client.get(f"{ENDPOINT}/values?column=company_name&date_from=2026-12-21&date_to=2026-12-21&view=docs", headers=headers).json()
    assert values["values"] == [{"value": "EY", "count": 1}]


# ---- the map before the save, the map kept, and the km the tracker gives (23 Dec 2026) ----

def test_the_map_is_previewed_for_the_times_as_typed_and_filed_nowhere(client, headers, papers, monkeypatch):
    asked = []

    def trail(cab, start, end):
        asked.append((start, end))
        return [(28.50, 77.16), (28.52, 77.19)]
    monkeypatch.setattr("app.services.intellicar.is_configured", lambda: True)
    monkeypatch.setattr(trip_map, "trail", trail)
    monkeypatch.setattr(trip_map, "_tile", _no_tiles)
    trip_id = _make(client, headers, route_no="EY-9100", drop_time="", trip_end_date="", total_kms="", trip_fare="")
    # Nothing typed yet: no window, and a plain reason.
    out = client.post(f"{ENDPOINT}/{trip_id}/gps-map/preview", headers=headers, json={})
    assert out.status_code == 422 and "window" in out.json()["detail"]
    out = client.post(f"{ENDPOINT}/{trip_id}/gps-map/preview", headers=headers, json={"drop_time": "12:15", "trip_end_date": "2026-12-20"})
    assert out.status_code == 200 and out.headers["content-type"] == "image/png" and out.headers["x-map-points"] == "2"
    assert out.content.startswith(b"\x89PNG")
    # Drawn for the typed drop time (12:15 IST is 06:45 UTC, plus the minutes after), not the trip's empty one.
    assert asked[0][1] == datetime(2026, 12, 20, 6, 45) + trip_map.AFTER
    assert client.get(f"{ENDPOINT}/{trip_id}/documents", headers=headers).json()["filed"] == {}
    # Accepted: the same picture comes back and is filed as the GPS document, in place of any before it.
    kept = client.post(f"{ENDPOINT}/{trip_id}/gps-map/keep", headers=headers, files={"file": ("map.png", out.content, "image/png")})
    assert kept.status_code == 200 and kept.json()["kept"] is True
    state = client.get(f"{ENDPOINT}/{trip_id}/documents", headers=headers).json()
    assert state["filed"] == {"gps": 1} and state["files"]["gps"][0]["filename"] == "GPS EY-9100 2026-12-20.png"
    again = client.post(f"{ENDPOINT}/{trip_id}/gps-map/keep", headers=headers, files={"file": ("map.png", out.content + b"\n", "image/png")})
    assert again.status_code == 200
    assert client.get(f"{ENDPOINT}/{trip_id}/documents", headers=headers).json()["filed"] == {"gps": 1}
    # Only a picture this page drew is kept here; a PDF or a broken file is refused.
    refused = client.post(f"{ENDPOINT}/{trip_id}/gps-map/keep", headers=headers, files={"file": ("x.pdf", _pdf(), "application/pdf")})
    assert refused.status_code == 400


def test_the_tracker_gives_the_km_and_the_odometers_for_the_window_as_typed(client, headers, papers, monkeypatch):
    asked = []

    def travelled(cab, start, end):
        asked.append((cab, start, end))
        return {"distance": 59.25, "startodo": 148561.3, "endodo": 148620.6}
    monkeypatch.setattr("app.services.intellicar.is_configured", lambda: True)
    monkeypatch.setattr("app.services.intellicar.distance_travelled", travelled)
    trip_id = _make(client, headers, route_no="EY-9200", drop_time="", trip_end_date="", total_kms="", trip_fare="")
    out = client.post(f"{ENDPOINT}/{trip_id}/tracker-km", headers=headers, json={"drop_time": "11:30", "trip_end_date": "2026-12-20"}).json()
    assert out == {"filled": True, "distance": 59.2, "start_odo": 148561, "end_odo": 148621, "note": ""}
    # The bare pick-up to drop (09:00 to 11:30 IST), not the map's padded window.
    assert asked == [("HR55ZZ0001", datetime(2026, 12, 20, 3, 30), datetime(2026, 12, 20, 6, 0))]
    # Offered, never written: the trip's own kms stay as they were.
    with SessionLocal() as db:
        assert db.get(EeeTaxiMisTrip, trip_id).data.get("total_kms", "") == ""
    # No drop time yet: a plain note, no call.
    out = client.post(f"{ENDPOINT}/{trip_id}/tracker-km", headers=headers, json={}).json()
    assert out["filled"] is False and "drop" in out["note"] and len(asked) == 1


def test_a_tracker_that_fell_silent_before_the_trip_is_not_asked_and_a_hired_cab_never_is(client, headers, papers, monkeypatch):
    from app.models import EeeTaxiVehicleState
    calls = []
    monkeypatch.setattr("app.services.intellicar.is_configured", lambda: True)
    monkeypatch.setattr("app.services.intellicar.distance_travelled", lambda cab, start, end: calls.append(cab) or {"distance": 0})
    with SessionLocal() as db:
        db.merge(EeeTaxiVehicleState(vehicle_no="HR55ZZ0001", seen_at=datetime(2026, 12, 18, 10, 0)))
        db.commit()
    trip_id = _make(client, headers, route_no="EY-9300")
    out = client.post(f"{ENDPOINT}/{trip_id}/tracker-km", headers=headers, json={}).json()
    assert out["filled"] is False and "has not reported since 18/12/2026 15:30" in out["note"] and calls == []
    # Reporting again after the pick-up: asked, and a run of nothing is said plainly.
    with SessionLocal() as db:
        db.merge(EeeTaxiVehicleState(vehicle_no="HR55ZZ0001", seen_at=datetime(2026, 12, 20, 5, 0)))
        db.commit()
    out = client.post(f"{ENDPOINT}/{trip_id}/tracker-km", headers=headers, json={}).json()
    assert out["filled"] is False and "no running" in out["note"] and calls == ["HR55ZZ0001"]
    hired = _make(client, headers, route_no="EY-9301", hired="Yes", driver_id="", cab_no="DL01AB1234")
    out = client.post(f"{ENDPOINT}/{hired}/tracker-km", headers=headers, json={}).json()
    assert out["filled"] is False and "hired" in out["note"] and calls == ["HR55ZZ0001"]
    with SessionLocal() as db:
        db.query(EeeTaxiVehicleState).filter_by(vehicle_no="HR55ZZ0001").delete()
        db.commit()
