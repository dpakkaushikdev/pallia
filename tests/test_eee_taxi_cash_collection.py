"""EEE-Taxi -> Operations -> Cash Collection: what a driver hands in for a client's rides, with his expenses."""
import io
import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiCashCollection, EeeTaxiCashFile, EeeTaxiDriverMaster, User, UserRole
from app.services.auth import get_password_hash
from app.services.eee_taxi_cash_collection import import_rows
from app.services.eee_taxi_driver_entries import now_ist
from app.services.eee_taxi_drivers import DriverRow

API = "/api/eee-taxi/cash-collections"
DRIVERS = [DriverRow(driver_id="d1", name="TEST DRIVER", truein_id="EEED/VK/9001", mobile="9000000001", status="Active")]
TODAY = now_ist().date()
MONTH = TODAY.isoformat()[:7]


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(out, format="PNG")
    return out.getvalue()


def _data(**more) -> dict:
    return {"collected_date": TODAY.isoformat(), "branch": "Vasant Kunj", "driver_id": "EEED/VK/9001", "client": "Uber",
            "cash": 500, "online": 0, "order_id": "", "vehicle_no": "", "parking_toll": 0, "misc_expense": 0, "remarks": "", **more}


def _send(client, headers, data, method="post", url=API, online=False, expense=False):
    files = {}
    if online:
        files["online_evidence"] = ("pay.png", _photo(), "image/png")
    if expense:
        files["expense_evidence"] = ("toll.png", _photo(), "image/png")
    return getattr(client, method)(url, data={"data": json.dumps(data)}, files=files or None, headers=headers)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            db.query(EeeTaxiCashFile).delete()
            db.query(EeeTaxiCashCollection).delete()
            db.query(EeeTaxiDriverMaster).delete()
            db.add(EeeTaxiDriverMaster(id=1, rows=[driver.model_dump() for driver in DRIVERS]))
            db.commit()
        yield c


def _headers(client, email="cash-user@test.com", role=UserRole.USER):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True, permissions=["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def test_a_cash_collection_is_kept_under_its_client_with_its_expenses(client):
    headers = _headers(client)

    made = _send(client, headers, _data(parking_toll=30), expense=True)
    row = made.json()

    assert made.status_code == 201, made.text
    assert (row["client"], row["cash"], row["online"], row["parking_toll"], row["driver_name"]) == ("Uber", 500, 0, 30, "TEST DRIVER")
    assert row["money"]["Uber"] == {"cash": 500, "online": 0, "order": ""} and row["money"]["MMT"]["cash"] == 0
    assert [file["kind"] for file in row["files"]] == ["expense"]
    photo = client.get(f"{API}/{row['id']}/files/{row['files'][0]['id']}", headers=headers)
    assert photo.status_code == 200 and photo.content[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0")
    listed = client.get(f"{API}?month={MONTH}", headers=headers).json()
    assert [one["id"] for one in listed["rows"]] == [row["id"]] and listed["lookups"]["clients"] == ["Uber", "MMT", "Rapido", "Daily Rental"]


def test_an_online_payment_needs_its_order_id_and_photo(client):
    headers = _headers(client)

    no_order = _send(client, headers, _data(online=800), online=True)
    no_photo = _send(client, headers, _data(online=800, order_id="86567"))
    good = _send(client, headers, _data(online=800, order_id="86567"), online=True)

    assert no_order.status_code == 400 and "order ID" in no_order.json()["detail"]
    assert no_photo.status_code == 400 and "photo" in no_photo.json()["detail"]
    assert good.status_code == 201 and good.json()["order_ids"] == "86567"


def test_daily_rental_needs_the_cab_and_nothing_at_all_is_refused(client):
    headers = _headers(client)

    no_cab = _send(client, headers, _data(client="Daily Rental"))
    rental = _send(client, headers, _data(client="Daily Rental", vehicle_no="dl 52 gd 3166"))
    empty = _send(client, headers, _data(cash=0, parking_toll=0))
    future = _send(client, headers, _data(collected_date=(TODAY + timedelta(days=1)).isoformat()))
    stranger = _send(client, headers, _data(driver_id="EEED/VK/0000"))

    assert no_cab.status_code == 400 and "vehicle" in no_cab.json()["detail"]
    assert rental.status_code == 201 and rental.json()["vehicle_no"] == "DL52GD3166"
    assert rental.json()["money"]["Daily Rental"]["cash"] == 500
    assert empty.status_code == 400 and future.status_code == 400 and stranger.status_code == 400


def test_changing_the_client_moves_the_money_and_only_an_admin_removes(client):
    headers = _headers(client)
    row = _send(client, headers, _data()).json()

    changed = _send(client, headers, _data(client="MMT", cash=350), method="put", url=f"{API}/{row['id']}").json()
    by_user = client.delete(f"{API}/{row['id']}", headers=headers)
    by_admin = client.delete(f"{API}/{row['id']}", headers=_headers(client, "cash-admin@test.com", UserRole.ADMIN))

    assert (changed["client"], changed["money"]["MMT"]["cash"], changed["money"]["Uber"]["cash"]) == ("MMT", 350, 0)
    assert by_user.status_code == 403 and by_admin.status_code == 204
    assert client.get(API, headers=headers).json()["rows"] == []


def test_appsheet_rows_load_again_without_change_and_a_several_client_row_is_not_edited(client):
    headers = _headers(client)
    found = [{"source_id": "9d74e2a8", "collected_at": datetime(2026, 1, 1, 0, 58), "branch": "Vasant Kunj", "driver_id": "EEED/VK/9001",
              "driver_code": "eee005", "driver_name": "TEST DRIVER", "client": "", "vehicle_no": "", "uber_cash": 100, "uber_online": 0,
              "uber_order": "", "mmt_cash": 46, "mmt_online": 0, "mmt_order": "", "rapido_cash": 0, "rapido_online": 0, "rapido_order": "",
              "rental_cash": 0, "rental_online": 0, "rental_order": "", "parking_toll": 470, "misc_expense": 110, "remarks": "Mmt cash plus exp",
              "entered_by_name": "Mukul Yadav", "source_files": "Cash Collection_Images/9d74e2a8.Expense Evidence.192923.jpg"}]
    with SessionLocal() as db:
        first = import_rows(db, found, "AppSheet load")
        db.commit()
        again = import_rows(db, found, "AppSheet load")
        db.commit()

    row = client.get(f"{API}?month=2026-01", headers=headers).json()["rows"][0]
    edit = _send(client, headers, _data(), method="put", url=f"{API}/{row['id']}")

    assert (first["added"], again["same"]) == (1, 1)
    assert (row["client"], row["cash"], row["editable"], row["in_appsheet"], row["entered_by"]) == ("Several", 146, False, True, "Mukul Yadav")
    assert edit.status_code == 400 and "An admin can" in edit.json()["detail"]
    assert client.get(f"{API}?month=2026-02", headers=headers).json()["rows"] == []
    assert client.get(f"{API}?month=2026", headers=headers).json()["rows"][0]["id"] == row["id"]
    # An admin may change it (the user, 16 Dec 2026): the form's one client stays, the others are cleared.
    admin = _headers(client, "cash-admin@test.com", UserRole.ADMIN)
    changed = _send(client, admin, _data(client="MMT", cash=46, collected_date="2026-01-01"), method="put", url=f"{API}/{row['id']}")
    assert changed.status_code == 200, changed.text
    assert (changed.json()["client"], changed.json()["money"]["MMT"]["cash"], changed.json()["money"]["Uber"]["cash"], changed.json()["editable"]) == ("MMT", 46, 0, True)


def test_a_photo_is_asked_for_only_when_its_amount_is_filled(client):
    headers = _headers(client)

    cash_only = _send(client, headers, _data())
    toll_no_photo = _send(client, headers, _data(parking_toll=50))
    misc_no_photo = _send(client, headers, _data(misc_expense=20))
    toll_with_photo = _send(client, headers, _data(parking_toll=50), expense=True)

    assert cash_only.status_code == 201 and cash_only.json()["files"] == []
    assert toll_no_photo.status_code == 400 and "expense evidence" in toll_no_photo.json()["detail"]
    assert misc_no_photo.status_code == 400
    assert toll_with_photo.status_code == 201


def test_an_appsheet_row_with_its_photos_in_appsheet_can_be_changed_without_them(client):
    headers = _headers(client)
    found = [{"source_id": "5b749e3c", "collected_at": datetime(2026, 1, 1, 9, 1), "branch": "Vasant Kunj", "driver_id": "EEED/VK/9001",
              "driver_code": "c5861bda", "driver_name": "TEST DRIVER", "client": "", "vehicle_no": "", "uber_cash": 500, "uber_online": 1120,
              "uber_order": "86567", "mmt_cash": 0, "mmt_online": 0, "mmt_order": "", "rapido_cash": 0, "rapido_online": 0, "rapido_order": "",
              "rental_cash": 0, "rental_online": 0, "rental_order": "", "parking_toll": 30, "misc_expense": 0, "remarks": "",
              "entered_by_name": "Vinod Binwal",
              "source_files": "Cash Collection_Images/5b749e3c.Expense Evidence.033251.jpg; Cash Collection_Images/5b749e3c.Evidence Uber.033251.jpg"}]
    with SessionLocal() as db:
        import_rows(db, found, "AppSheet load")
        db.commit()
    row = client.get(f"{API}?month=2026-01", headers=headers).json()["rows"][0]

    changed = _send(client, headers, _data(collected_date="2026-01-01", cash=600, online=1120, order_id="86567", parking_toll=30),
                    method="put", url=f"{API}/{row['id']}")

    assert row["appsheet_photos"] == {"online": True, "expense": True} and row["client"] == "Uber"
    assert changed.status_code == 200, changed.text
    assert changed.json()["money"]["Uber"]["cash"] == 600


def test_a_collections_photo_gives_a_small_picture_for_the_list(client):
    headers = _headers(client)
    row = _send(client, headers, _data(parking_toll=30), expense=True).json()
    file = row["files"][0]

    small = client.get(f"{API}/{row['id']}/files/{file['id']}/thumb", headers=headers)

    assert file["image"] is True
    assert small.status_code == 200 and small.headers["content-type"] == "image/jpeg"
    assert small.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert client.get(f"{API}/{row['id']}/files/nothing/thumb", headers=headers).status_code == 404


def test_the_excel_download_covers_the_dates_chosen(client):
    """The user, 17 Dec 2026: "need date based filter to download cash collection excel file"."""
    import io

    from openpyxl import load_workbook

    headers = _headers(client)

    days = [(TODAY - timedelta(days=gap)).isoformat() for gap in (20, 10, 1)]
    for day in days:
        made = _send(client, headers, _data(collected_date=day, cash=100, parking_toll=50), expense=True)
        assert made.status_code == 201, made.text

    def rows_of(resp):
        """The collections only: the sheet ends with a blank line and a Total line."""
        sheet = load_workbook(io.BytesIO(resp.content)).active
        return [r for r in sheet.iter_rows(min_row=2, values_only=True) if isinstance(r[0], datetime)]

    whole = client.get(f"{API}/export", headers=headers)
    assert whole.status_code == 200 and "Cash_Collection_start_to_latest.xlsx" in whole.headers["content-disposition"]
    assert len(rows_of(whole)) == 3

    span = {"date_from": days[1], "date_to": days[2]}
    part = client.get(f"{API}/export", params=span, headers=headers)
    assert part.status_code == 200 and f"{days[1]}_to_{days[2]}" in part.headers["content-disposition"]
    lines = rows_of(part)
    assert [line[0].strftime("%Y-%m-%d") for line in lines] == days[1:]   # both days of the range are included
    sheet = load_workbook(io.BytesIO(part.content)).active
    # Driver contact sits beside Driver ID (the user, 23 Dec 2026); it is the master's mobile, kept as text.
    assert [cell.value for cell in sheet[1]][:8] == ["Date", "Branch", "Driver", "Driver ID", "Driver contact", "Client", "Vehicle No.", "Cash"]
    assert lines[0][3] == "EEED/VK/9001" and lines[0][4] == "9000000001"
    assert lines[0][7] == 100 and lines[0][12] == 150          # cash, and the total handed in with the expenses

    one_day = client.get(f"{API}/export", params={"date_from": days[1], "date_to": days[1]}, headers=headers)
    assert len(rows_of(one_day)) == 1
    foot = load_workbook(io.BytesIO(one_day.content)).active
    assert foot.cell(row=foot.max_row, column=1).value == "Total of 1 collections"
    assert foot.cell(row=foot.max_row, column=13).value == "=SUM(M2:M2)"
    assert client.get(f"{API}/export", params={"date_from": days[2], "date_to": days[1]}, headers=headers).status_code == 422


def test_the_client_is_a_required_drop_down_that_opens_blank(client):
    """The user, 24 Dec 2026: "select client should be drop down and should be required, initial no value"."""
    from pathlib import Path
    static = Path(__file__).resolve().parents[1] / "app" / "static"
    page, script = (static / "index.html").read_text(encoding="utf-8"), (static / "eee_cash.js").read_text(encoding="utf-8")

    unnamed = _send(client, _headers(client), _data(client=""))

    assert '<select id="cxClient" required' in page and "cxClientBtns" not in page + script
    assert "Select the client" in script and 'if (!_cx.client) {' in script
    assert unnamed.status_code in (400, 422)
