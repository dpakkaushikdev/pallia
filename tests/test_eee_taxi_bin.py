"""The recycle bin (22 Dec 2026): a deleted MIS trip is kept whole and can be put back.

A dispatcher deleted two trips by mistake and there was no way to get them back — the delete was a hard
``DELETE`` and nothing held the row. What matters here is that **a trip is never deleted without its
copy**, that a restore is **exact and idempotent** (the same id, so pressing Undo twice cannot double a
booking), and that nothing that reads trips had to learn about deleted ones.
"""
import pathlib
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiDeletedRow, EeeTaxiMisTrip, User, UserRole
from app.services import eee_taxi_bin as bin_service
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_mis_query import ist_today
from app.utils.clock import utcnow

API = "/api/eee-taxi/mis"
MINE = "%@bin.test.com"


@pytest.fixture()
def client():
    with TestClient(app) as c:
        _wipe()
        yield c
        _wipe()


def _wipe():
    with SessionLocal() as db:
        db.query(EeeTaxiDeletedRow).delete()
        db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.created_by.like("%bin.test%")).delete(
            synchronize_session=False)
        db.query(User).filter(User.email.like(MINE)).delete(synchronize_session=False)
        db.commit()


def _user(client, email, rights=None, role=UserRole.USER):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role,
                    is_active=True, full_name=email.split("@")[0].title(),
                    permissions=to_permissions(rights) if rights else ["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()
    return {"Authorization": "Bearer " + token["access_token"]}


def _trip(company="PWC", guest="Guest One"):
    """One open corporate booking, as a dispatcher types it."""
    day = ist_today()
    with SessionLocal() as db:
        row = EeeTaxiMisTrip(
            company_name=company, route_no="R-9", trip_date=day, created_by="dispatcher@bin.test.com",
            data={"company_name": company, "date": day.isoformat(), "route_no": "R-9",
                  "guest_name": guest, "pickup_time": "09:30", "cab_no": "DL01HS0001",
                  "driver_name": "Driver One", "driver_id": "EEED/VK/9001", "trip_fare": "1800",
                  "pickup_zone": "Gurgaon", "drop_zone": "Airport"})
        db.add(row)
        db.commit()
        return row.id


def test_a_deleted_trip_is_kept_whole_and_comes_back_exactly(client):
    trip_id = _trip()
    headers = _user(client, "dispatcher@bin.test.com", {"mis.trips": "sae"})
    with SessionLocal() as db:
        before = {column.name: getattr(db.get(EeeTaxiMisTrip, trip_id), column.name)
                  for column in EeeTaxiMisTrip.__table__.columns}

    gone = client.post(f"{API}/delete", json={"ids": [trip_id]}, headers=headers)
    assert gone.status_code == 200 and gone.json()["deleted"] == 1
    assert gone.json()["row_ids"] == [trip_id]          # what Undo needs
    with SessionLocal() as db:
        assert db.get(EeeTaxiMisTrip, trip_id) is None

    listing = client.get(f"{API}/bin", headers=headers).json()
    assert listing["keep_days"] == bin_service.KEEP_DAYS
    row = next(one for one in listing["rows"] if one["row_id"] == trip_id)
    assert row["deleted_by"] == "dispatcher@bin.test.com"
    assert "Guest One" in row["label"] and "09:30" in row["label"]
    assert row["trip"]["pickup_time"] == "09:30" and row["trip"]["cab_no"] == "DL01HS0001"

    back = client.post(f"{API}/bin/restore", json={"ids": [row["id"]]}, headers=headers)
    assert back.json() == {"restored": 1, "already_there": 0, "failed": [], "taken": []}
    with SessionLocal() as db:
        after = db.get(EeeTaxiMisTrip, trip_id)
        assert after is not None
        # Every column comes back as it was, the id and who entered it included.
        assert {column.name: getattr(after, column.name)
                for column in EeeTaxiMisTrip.__table__.columns} == before


def test_undo_takes_the_trips_own_ids_and_cannot_double_a_booking(client):
    """The delete answers with the trip ids, so Undo needs no second read; pressing it twice is harmless
    because a trip is restored under its own id and the second attempt sees it is already there."""
    ids = [_trip(guest="One"), _trip(guest="Two")]
    headers = _user(client, "undo@bin.test.com", {"mis.trips": "sae"})
    client.post(f"{API}/delete", json={"ids": ids}, headers=headers)

    first = client.post(f"{API}/bin/restore-rows", json={"ids": ids}, headers=headers).json()
    assert first["restored"] == 2
    second = client.post(f"{API}/bin/restore-rows", json={"ids": ids}, headers=headers).json()
    assert second["restored"] == 0                      # the bin rows are marked restored
    with SessionLocal() as db:
        assert db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.in_(ids)).count() == 2


def test_a_trip_already_back_is_counted_and_not_doubled(client):
    trip_id = _trip()
    headers = _user(client, "twice@bin.test.com", {"mis.trips": "sae"})
    client.post(f"{API}/delete", json={"ids": [trip_id]}, headers=headers)
    rows = client.get(f"{API}/bin", headers=headers).json()["rows"]
    bin_id = next(one["id"] for one in rows if one["row_id"] == trip_id)
    assert client.post(f"{API}/bin/restore", json={"ids": [bin_id]}, headers=headers).json()["restored"] == 1
    again = client.post(f"{API}/bin/restore", json={"ids": [bin_id]}, headers=headers).json()
    assert again == {"restored": 0, "already_there": 1, "failed": [], "taken": []}
    # And it has left the bin, so nobody can tick it a third time.
    rows = client.get(f"{API}/bin", headers=headers).json()["rows"]
    assert [one for one in rows if one["row_id"] == trip_id] == []


def test_seeing_the_bin_is_see_and_putting_a_trip_back_is_edit(client):
    trip_id = _trip()
    admin = _user(client, "boss@bin.test.com", None, role=UserRole.ADMIN)
    client.post(f"{API}/delete", json={"ids": [trip_id]}, headers=admin)
    bin_id = client.get(f"{API}/bin", headers=admin).json()["rows"][0]["id"]

    looker = _user(client, "look@bin.test.com", {"mis.trips": "s"})
    assert client.get(f"{API}/bin", headers=looker).status_code == 200
    assert client.post(f"{API}/bin/restore", json={"ids": [bin_id]}, headers=looker).status_code == 403

    outsider = _user(client, "other@bin.test.com", {"accounts.khata": "s"})
    assert client.get(f"{API}/bin", headers=outsider).status_code == 403


def test_the_bin_is_swept_after_thirty_days(client):
    trip_id = _trip()
    headers = _user(client, "old@bin.test.com", {"mis.trips": "sae"})
    client.post(f"{API}/delete", json={"ids": [trip_id]}, headers=headers)
    with SessionLocal() as db:
        row = db.query(EeeTaxiDeletedRow).filter(EeeTaxiDeletedRow.row_id == trip_id).one()
        row.deleted_at = utcnow() - timedelta(days=bin_service.KEEP_DAYS + 1)
        db.commit()
    assert client.get(f"{API}/bin", headers=headers).json()["rows"] == []
    with SessionLocal() as db:
        assert db.query(EeeTaxiDeletedRow).filter(EeeTaxiDeletedRow.row_id == trip_id).count() == 0


def test_nothing_that_reads_trips_had_to_learn_about_deleted_ones():
    """The bin is a table of its own, not a ``deleted_at`` flag, exactly so that the dozen queries that
    read trips — the list, the Day report, Driver Revenue, the salary sheet's ``fare_by_driver``, the home
    — keep working untouched. A flag on the trip would need every one of them to filter it, and the one
    that forgot would put a deleted trip back into somebody's pay."""
    assert not hasattr(EeeTaxiMisTrip, "deleted_at")
    assert EeeTaxiDeletedRow.__tablename__ == "eee_taxi_deleted_rows"


def test_the_bin_is_a_table_of_trips_and_says_when_it_started(client):
    """The user, 22 Dec 2026: "it would be bettwe if i see recycle bin instead of tab recently deleted.
    and i could see a mis like tab from where i can see detailed trips and pick one or multiple to
    restore". So it is a table under the trips, not a dialog of labels, and each row carries the trip's
    own fields. An empty bin also has to say when the bin began, or "nothing has been deleted" reads as
    "nothing was ever deleted"."""
    headers = _user(client, "empty@bin.test.com", {"mis.trips": "sae"})
    body = client.get(f"{API}/bin", headers=headers).json()
    assert body["rows"] == [] and body["started_on"] == bin_service.STARTED_ON.isoformat()

    static = pathlib.Path(__file__).resolve().parents[1] / "app" / "static"
    page = (static / "eee_mis.js").read_text(encoding="utf-8")
    markup = (static / "index.html").read_text(encoding="utf-8")
    assert ">Recycle bin<" in markup and "Recently deleted" not in markup
    assert 'id="misBinRows"' in markup and 'id="misBinHead"' in markup
    # A table of trips, ticked one or many, with Put back only once something is ticked.
    assert "MIS_BIN_COLUMNS" in page and "function misBinTickAll(" in page
    assert '$("#misBinRestore").disabled = !many' in page
    assert "function misBinSince(" in page and "switched on" in page


def test_a_trip_put_back_leaves_the_bin(client):
    """The user, 22 Dec 2026: "make sure once restored this wont show in bin again". The row stays in the
    table as the record of what happened; it simply stops being offered."""
    trip_id = _trip()
    headers = _user(client, "left@bin.test.com", {"mis.trips": "sae"})
    client.post(f"{API}/delete", json={"ids": [trip_id]}, headers=headers)
    rows = client.get(f"{API}/bin", headers=headers).json()["rows"]
    assert [one["row_id"] for one in rows] == [trip_id]
    assert rows[0]["trip"]["guest_name"] == "Guest One"      # the table shows the trip, not a label

    client.post(f"{API}/bin/restore", json={"ids": [rows[0]["id"]]}, headers=headers)
    assert client.get(f"{API}/bin", headers=headers).json()["rows"] == []
    with SessionLocal() as db:                               # but the record of it is kept
        kept = db.query(EeeTaxiDeletedRow).filter(EeeTaxiDeletedRow.row_id == trip_id).one()
        assert kept.restored_by == "left@bin.test.com" and kept.restored_at is not None


def test_a_platform_day_entered_again_keeps_the_old_one_in_the_bin(client):
    """Uber and Rapido are one row a driver a day: a day uploaded again after the delete stands, and putting the old
    row back beside it would count the driver's revenue of that day twice."""
    headers = _user(client, "admin@bin.test.com", role=UserRole.ADMIN)
    day = ist_today()

    def uber(fare):
        with SessionLocal() as db:
            row = EeeTaxiMisTrip(company_name="Uber", route_no="", trip_date=day, created_by="dispatcher@bin.test.com",
                                 data={"company_name": "Uber", "date": day.isoformat(), "driver_id": "EEED/VK/9001",
                                       "driver_name": "Driver One", "trip_fare": fare, "driver_hours": "6"})
            db.add(row)
            db.commit()
            return row.id

    old = uber("1500")
    assert client.post(f"{API}/delete", json={"ids": [old]}, headers=headers).status_code == 200
    uber("1800")                                              # the day's file uploaded again
    assert client.get(API, headers=headers).json()["bin_waiting"] == 1
    back = client.post(f"{API}/bin/restore-rows", json={"ids": [old]}, headers=headers).json()
    assert (back["restored"], len(back["taken"])) == (0, 1)
    with SessionLocal() as db:
        assert db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.company_name == "Uber", EeeTaxiMisTrip.trip_date == day).count() == 1
        assert db.query(EeeTaxiDeletedRow).filter(EeeTaxiDeletedRow.row_id == old, EeeTaxiDeletedRow.restored_at.is_(None)).count() == 1


def test_the_bins_count_is_what_its_list_holds(client):
    headers = _user(client, "admin@bin.test.com", role=UserRole.ADMIN)
    trip = _trip()
    assert client.post(f"{API}/delete", json={"ids": [trip]}, headers=headers).status_code == 200
    with SessionLocal() as db:                                # the trip is live again by another road
        payload = db.query(EeeTaxiDeletedRow).filter(EeeTaxiDeletedRow.row_id == trip).one().payload
        db.add(EeeTaxiMisTrip(**bin_service._trip_from(payload)))
        db.commit()
    assert client.get(API, headers=headers).json()["bin_waiting"] == len(client.get(f"{API}/bin", headers=headers).json()["rows"]) == 0
