"""The vehicle master and the driver master are rows of their own tables (Q-18, 25 Dec 2026).

Until then each was one JSON list, and every save wrote all of it: an edit of one cab put back what somebody else, the
hub gate or the copy from Truein had changed since that page was opened. These hold the rule that replaced it: **a save
writes the rows it changed and, of those, the columns that differ**, and the old list is still kept beside the table so
that the code of before can be put back.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, text

from app.database import SessionLocal, engine
from app.main import app
from app.models import EeeTaxiDriverMaster, EeeTaxiVehicle, EeeTaxiVehicleMaster
from app.services import eee_taxi_driver_sync as sync
from app.services.eee_taxi_drivers import DRIVERS, get_driver_rows
from app.services.eee_taxi_vehicles import VEHICLES, VehicleRow, get_vehicle_rows, save_dispatchers, set_availability
from app.services.master_rows import _places
from tests.conftest import clear_drivers, clear_vehicles, make_user, seed_drivers, seed_vehicles

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
CABS = [{"vehicle_no": f"HR55QA{n:04d}", "make": "TIGOR-EV", "availability": "Available"} for n in range(1, 5)]
MEN = [{"driver_id": f"q{n}", "name": f"DRIVER {n}", "truein_id": f"EEED/QA/{n:04d}", "mobile": f"90000100{n:02d}",
        "status": "Active", "department": "ETS"} for n in range(1, 4)]
VEHICLE_API, DRIVER_API = "/api/eee-taxi/vehicles", "/api/eee-taxi/drivers"


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            clear_vehicles(db), clear_drivers(db)
            seed_vehicles(db, CABS), seed_drivers(db, MEN)
            db.commit()
        yield c
        with SessionLocal() as db:
            clear_vehicles(db), clear_drivers(db)
            db.commit()


def _as(client, name: str, *rights: str, role: str = "user") -> dict:
    email = make_user(f"q18.{name}@test.com", role=role, permissions=["eee_taxi", *rights])
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _cabs(client, headers) -> list[dict]:
    return client.get(VEHICLE_API, headers=headers).json()["rows"]


def _writes(table: str):
    """Every statement that writes ``table`` while the block runs."""
    seen: list[str] = []

    def note(conn, cursor, statement, *rest):
        if statement.lstrip().split(" ", 1)[0].upper() in ("INSERT", "UPDATE", "DELETE") and f" {table} " in f"{statement} ":
            seen.append(" ".join(statement.split()))

    class Watch:
        def __enter__(self):
            event.listen(engine, "before_cursor_execute", note)
            return seen

        def __exit__(self, *exc):
            event.remove(engine, "before_cursor_execute", note)
    return Watch()


# ---- the tables are the rows the code knows ----

@pytest.mark.parametrize("master", [VEHICLES, DRIVERS], ids=["vehicles", "drivers"])
def test_a_table_has_a_column_for_every_field_of_its_row_as_wide_as_the_field(master):
    columns = master.table.__table__.c
    assert set(columns.keys()) == set(master.fields) | {"position", "updated_by", "updated_at"}
    assert [column.name for column in columns if column.primary_key] == [master.key]
    for name, field in master.row.model_fields.items():
        widest = next((rule.max_length for rule in field.metadata if hasattr(rule, "max_length")), None)
        if field.annotation is int:
            assert columns[name].type.python_type is int, name
        else:
            assert columns[name].type.length == widest and not columns[name].nullable, name


def test_the_list_keeps_its_order_and_a_new_row_at_the_head_renumbers_nobody(client):
    with SessionLocal() as db:
        assert [row.vehicle_no for row in get_vehicle_rows(db)] == [cab["vehicle_no"] for cab in CABS]
        first = VehicleRow(vehicle_no="HR55QA0000", make="TIGOR-EV")
        with _writes("eee_taxi_vehicles") as wrote:
            VEHICLES.write(db, VEHICLES.read(db), [first, *VEHICLES.read(db)], "t")
        assert len(wrote) == 1 and wrote[0].startswith("INSERT")          # the four others were not touched
        assert [row.vehicle_no for row in get_vehicle_rows(db)][:2] == ["HR55QA0000", "HR55QA0001"]
        db.rollback()


def test_where_a_row_is_placed():
    there = {"a": 0, "b": 1, "c": 2}
    assert _places({}, ["x", "y"]) == {"x": 0, "y": 1}                      # an empty table: as listed
    assert _places(there, ["a", "b", "c"]) == {}                              # nothing moved, nothing written
    assert _places(there, ["x", "y", "a", "b", "c"]) == {"x": -2, "y": -1}   # at the head: before the first
    assert _places(there, ["a", "c", "z"]) == {"z": 3}                       # at the foot, with one gone
    assert _places(there, ["a", "m", "b", "c"]) == {"m": 1, "b": 2, "c": 3}  # in the middle: numbered afresh
    assert _places(there, ["c", "a", "b"]) == {"c": 0, "a": 1, "b": 2}       # another order: numbered afresh
    assert _places({"a": 5, "b": 5}, ["a", "b"]) == {}                       # the same place: the key settles it


# ---- a save writes what it changed, and nothing else ----

def test_two_people_on_two_cabs_no_longer_undo_each_other(client):
    boss = _as(client, "boss", role="admin")
    mine, theirs = _cabs(client, boss), _cabs(client, boss)        # two pages opened on the same list
    one = dict(mine[0], dispatcher="Munesh")
    assert client.put(f"{VEHICLE_API}/rows", json={"was": one["vehicle_no"], "row": one}, headers=boss).status_code == 200
    two = dict(theirs[1], customer="TATA-PLAY")                     # the second page never saw the first one's save
    with _writes("eee_taxi_vehicles") as wrote:
        assert client.put(f"{VEHICLE_API}/rows", json={"was": two["vehicle_no"], "row": two}, headers=boss).status_code == 200
    assert len(wrote) == 1 and "customer" in wrote[0] and "dispatcher" not in wrote[0]   # one row, the one column
    now = {row["vehicle_no"]: row for row in _cabs(client, boss)}
    assert now[one["vehicle_no"]]["dispatcher"] == "Munesh" and now[two["vehicle_no"]]["customer"] == "TATA-PLAY"

    # The whole list from a page as old as the second one, which is what every save was: it puts the first one's back.
    assert client.put(VEHICLE_API, json={"rows": theirs}, headers=boss).status_code == 200
    assert {row["vehicle_no"]: row for row in _cabs(client, boss)}[one["vehicle_no"]]["dispatcher"] == ""


def test_a_page_open_for_a_while_changes_only_what_the_person_changed_on_that_row(client):
    """The same cab this time, not another one. The page was opened, the gate took the cab out, and then somebody saved
    its insurance date from that page: the cab is still out. The page says what it showed (``seen``) and only what
    differs from that is written. A page opened before this was built sends none, and its whole row is kept as it was."""
    boss = _as(client, "boss", role="admin")
    page, other = _cabs(client, boss)[:2]                           # the cabs as the page shows them: Available
    with SessionLocal() as db:
        assert set_availability(db, page["vehicle_no"], False, "guard") is True          # the gate, since then
    mine = dict(page, insurance_expiry="31/03/2027")
    with _writes("eee_taxi_vehicles") as wrote:
        assert client.put(f"{VEHICLE_API}/rows", json={"was": page["vehicle_no"], "seen": page, "row": mine}, headers=boss).status_code == 200
    assert len(wrote) == 1 and "insurance_expiry" in wrote[0] and "availability" not in wrote[0]
    now = _cabs(client, boss)[0]
    assert (now["availability"], now["insurance_expiry"]) == ("Not Available", "31/03/2027")

    # The plate corrected from that same old page: the new plate in its place, and still what the gate wrote.
    fixed = dict(page, vehicle_no="HR55QB0001")
    assert client.put(f"{VEHICLE_API}/rows", json={"was": page["vehicle_no"], "seen": page, "row": fixed}, headers=boss).status_code == 200
    now = _cabs(client, boss)[0]
    assert (now["vehicle_no"], now["availability"], now["insurance_expiry"]) == ("HR55QB0001", "Not Available", "31/03/2027")

    # What a page showed is believed only for the cab it names: another cab's row there is no "seen" at all.
    assert client.put(f"{VEHICLE_API}/rows", json={"was": "HR55QB0001", "seen": other, "row": dict(now, availability="Available")}, headers=boss).status_code == 200
    assert _cabs(client, boss)[0]["availability"] == "Available"

    # A driver: Truein made them Deactive since the page was opened, and HR saves a room charge from it.
    men = client.get(DRIVER_API, headers=boss).json()["rows"]
    with SessionLocal() as db:
        rows = DRIVERS.read(db)
        rows[1].status = "Deactive"
        DRIVERS.write(db, DRIVERS.read(db), rows, "Truein sync")
        db.commit()
    kept = dict(men[1], room_charge=1500)
    assert client.put(f"{DRIVER_API}/rows", json={"was": "q2", "seen": men[1], "row": kept}, headers=boss).status_code == 200
    with SessionLocal() as db:
        assert [(row.status, row.room_charge) for row in get_driver_rows(db) if row.driver_id == "q2"] == [("Deactive", 1500)]
    # Without what the page showed, the whole row is the page's, and the status it still had goes back with it.
    assert client.put(f"{DRIVER_API}/rows", json={"was": "q2", "row": kept}, headers=boss).status_code == 200
    with SessionLocal() as db:
        assert next(row.status for row in get_driver_rows(db) if row.driver_id == "q2") == "Active"


def test_a_cab_is_added_corrected_and_deleted_by_itself(client):
    boss = _as(client, "boss", role="admin")
    new = {"vehicle_no": "hr 55 qa-0009", "make": "CITREON -EC3"}
    assert client.post(f"{VEHICLE_API}/rows", json={"row": new}, headers=boss).status_code == 200
    assert [row["vehicle_no"] for row in _cabs(client, boss)][:2] == ["HR55QA0009", "HR55QA0001"]    # a new cab goes first
    again = client.post(f"{VEHICLE_API}/rows", json={"row": new}, headers=boss)
    assert again.status_code == 409 and again.json()["detail"] == "HR55QA0009 is already in the vehicle master."

    # The plate itself corrected: the cab keeps its place under the new plate and the old one is gone.
    fixed = dict(_cabs(client, boss)[2], vehicle_no="HR55QB0002")
    assert client.put(f"{VEHICLE_API}/rows", json={"was": "HR55QA0002", "row": fixed}, headers=boss).status_code == 200
    assert [row["vehicle_no"] for row in _cabs(client, boss)] == ["HR55QA0009", "HR55QA0001", "HR55QB0002", "HR55QA0003", "HR55QA0004"]
    onto = client.put(f"{VEHICLE_API}/rows", json={"was": "HR55QA0003", "row": dict(fixed, vehicle_no="HR55QA0004")}, headers=boss)
    assert onto.status_code == 409 and "already in the vehicle master" in onto.json()["detail"]

    assert client.delete(f"{VEHICLE_API}/rows/HR55QA0003", headers=boss).status_code == 200
    assert client.delete(f"{VEHICLE_API}/rows/HR55QA0003", headers=boss).status_code == 200          # gone already: nothing to do
    stale = client.put(f"{VEHICLE_API}/rows", json={"was": "HR55QA0003", "row": dict(fixed, vehicle_no="HR55QA0003")}, headers=boss)
    assert stale.status_code == 409 and "no longer in the vehicle master" in stale.json()["detail"]
    for plate in ("HR55QA0009", "HR55QA0001", "HR55QB0002"):
        assert client.delete(f"{VEHICLE_API}/rows/{plate}", headers=boss).status_code == 200
    last = client.delete(f"{VEHICLE_API}/rows/HR55QA0004", headers=boss)
    assert last.status_code == 409 and last.json()["detail"] == "The vehicle master cannot be left with no vehicle."
    assert [row["vehicle_no"] for row in _cabs(client, boss)] == ["HR55QA0004"]


def test_a_driver_is_added_changed_and_deleted_by_themselves(client):
    boss = _as(client, "boss", role="admin")
    added = client.post(f"{DRIVER_API}/rows", json={"row": {"driver_id": "", "name": "NEW DRIVER", "truein_id": "EEED/QA/0009"}}, headers=boss)
    assert added.status_code == 200, added.text
    rows = client.get(DRIVER_API, headers=boss).json()["rows"]
    assert rows[0]["name"] == "NEW DRIVER" and len(rows[0]["driver_id"]) == 8 and [row["driver_id"] for row in rows[1:]] == ["q1", "q2", "q3"]
    kept = dict(rows[2], room_charge=1500, part_time_share=38)
    with _writes("eee_taxi_drivers") as wrote:
        assert client.put(f"{DRIVER_API}/rows", json={"was": "q2", "row": kept}, headers=boss).status_code == 200
    assert len(wrote) == 1 and "room_charge" in wrote[0] and "mobile" not in wrote[0]
    assert client.delete(f"{DRIVER_API}/rows/{rows[0]['driver_id']}", headers=boss).status_code == 200
    gone = client.put(f"{DRIVER_API}/rows", json={"was": rows[0]["driver_id"], "row": rows[0]}, headers=boss)
    assert gone.status_code == 409 and gone.json()["detail"].startswith("NEW DRIVER is no longer in the driver master")
    with SessionLocal() as db:
        assert [(row.driver_id, row.room_charge, row.part_time_share) for row in get_driver_rows(db)] == [("q1", 0, 35), ("q2", 1500, 38), ("q3", 0, 35)]


def test_add_edit_and_delete_each_ask_for_their_own_tick(client):
    """Until the cabs were rows every change was the whole list and asked for Edit, whatever it did: the Add tick
    alone could add nothing, and a list sent by hand deleted without the Delete tick."""
    adder = _as(client, "adder", "r:masters.vehicles=sa")
    editor = _as(client, "editor", "r:maint.master=se")            # the same master, as a page of Maintenance
    reader = _as(client, "reader", "r:masters.vehicles=s")
    new = {"vehicle_no": "HR55QA0010", "make": "TIGOR-EV"}
    assert client.post(f"{VEHICLE_API}/rows", json={"row": new}, headers=reader).status_code == 403
    assert client.post(f"{VEHICLE_API}/rows", json={"row": new}, headers=adder).status_code == 200
    assert client.put(f"{VEHICLE_API}/rows", json={"was": "HR55QA0010", "row": new}, headers=adder).status_code == 403
    assert client.delete(f"{VEHICLE_API}/rows/HR55QA0010", headers=adder).status_code == 403
    assert client.put(f"{VEHICLE_API}/rows", json={"was": "HR55QA0010", "row": dict(new, customer="AD-HOC")}, headers=editor).status_code == 200
    assert client.delete(f"{VEHICLE_API}/rows/HR55QA0010", headers=editor).status_code == 403

    rows = _cabs(client, editor)
    short = client.put(VEHICLE_API, json={"rows": rows[1:]}, headers=editor)                 # the whole list, one cab left out
    assert short.status_code == 403 and "delete" in short.json()["detail"]
    more = client.put(VEHICLE_API, json={"rows": [*rows, {"vehicle_no": "HR55QA0011", "make": "TIGOR-EV"}]}, headers=editor)
    assert more.status_code == 403 and "add" in more.json()["detail"]
    assert client.put(VEHICLE_API, json={"rows": [dict(rows[0], customer="TATA-PLAY"), *rows[1:]]}, headers=editor).status_code == 200
    assert len(_cabs(client, editor)) == 5

    hr = _as(client, "hr", "r:masters.drivers=se")
    man = client.get(DRIVER_API, headers=hr).json()["rows"]
    assert client.post(f"{DRIVER_API}/rows", json={"row": {"name": "X"}}, headers=hr).status_code == 403
    assert client.delete(f"{DRIVER_API}/rows/q1", headers=hr).status_code == 403
    assert client.put(DRIVER_API, json={"rows": man[1:]}, headers=hr).status_code == 403
    assert client.put(f"{DRIVER_API}/rows", json={"was": "q1", "row": dict(man[0], uber_name="D ONE")}, headers=hr).status_code == 200


def test_the_gate_changes_one_cab_and_two_guards_do_not_undo_each_other(client):
    with SessionLocal() as first, SessionLocal() as second:
        get_vehicle_rows(first), get_vehicle_rows(second)                  # both guards read the fleet as it stood
        with _writes("eee_taxi_vehicles") as wrote:
            assert set_availability(first, "HR55QA0001", False, "guard one") is True
        assert len(wrote) == 1 and "availability" in wrote[0] and wrote[0].startswith("UPDATE")
        assert set_availability(second, "hr55 qa 0002", False, "guard two") is True
        assert set_availability(second, "HR55QA0002", False, "guard two") is False    # no change, nothing written
        assert set_availability(second, "DL01ZZ0001", False, "guard two") is False    # not a cab of ours
    with SessionLocal() as db:
        assert [row.availability for row in get_vehicle_rows(db)] == ["Not Available", "Not Available", "Available", "Available"]
        assert {row.vehicle_no: row.updated_by for row in db.query(EeeTaxiVehicle)} == {
            "HR55QA0001": "guard one", "HR55QA0002": "guard two", "HR55QA0003": "test", "HR55QA0004": "test"}


def test_a_database_with_no_master_saved_reads_the_fleets_own_list_and_writes_it_out_when_first_changed(client):
    with SessionLocal() as db:
        clear_vehicles(db)
        db.commit()
        assert len(get_vehicle_rows(db)) == 90 and VEHICLES.count(db) == 0
        plate = get_vehicle_rows(db)[3].vehicle_no
        assert set_availability(db, plate, False, "guard") is True
        assert VEHICLES.count(db) == 90 and get_vehicle_rows(db)[3].availability == "Not Available"
        clear_vehicles(db)
        db.commit()
        assert save_dispatchers(db, ["Munesh", " munesh ", "Lalit"], "boss") == ["Munesh", "Lalit"]
        assert VEHICLES.count(db) == 90 and db.get(EeeTaxiVehicleMaster, 1).dispatchers == ["Munesh", "Lalit"]


# ---- the copy from Truein ----

def _person(n: int, **more) -> dict:
    return {"empId": f"EEED/QA/{n:04d}", "name": f"DRIVER {n}", "mobile": f"90000100{n:02d}", "status": "Active", "department": "ETS", **more}


def test_the_truein_copy_writes_what_truein_changed_and_keeps_what_was_saved_meanwhile(client, monkeypatch):
    """The copy reads the master, asks Truein (up to twenty seconds), then writes. Written whole, it put back the room
    charge somebody saved in those seconds."""
    def staff():
        with SessionLocal() as other:                                  # somebody saves while Truein is answering
            rows = get_driver_rows(other)
            rows[0].room_charge, rows[1].uber_name = 1500, "D TWO"
            DRIVERS.write(other, DRIVERS.read(other), rows, "hr@test.com")
            other.commit()
        return [_person(1, department="ADHOC"), _person(2), _person(4)]      # one moved team, one left, one joined
    monkeypatch.setattr(sync, "fetch_staff", staff)
    with SessionLocal() as db:
        result = sync.sync_drivers(db)
    assert (result["ok"], result["added"], result["removed"], result["changed"]) == (True, 1, 1, 1)
    with SessionLocal() as db:
        rows = {row.truein_id: row for row in get_driver_rows(db)}
        assert sorted(rows) == ["EEED/QA/0001", "EEED/QA/0002", "EEED/QA/0004"]
        assert (rows["EEED/QA/0001"].department, rows["EEED/QA/0001"].room_charge) == ("ADHOC", 1500)   # Truein's, and theirs
        assert rows["EEED/QA/0002"].uber_name == "D TWO"
        assert db.get(EeeTaxiDriverMaster, 1).updated_by == sync.EDITOR


def test_no_database_session_is_held_while_truein_is_asked(client, monkeypatch):
    held = []
    monkeypatch.setattr(sync, "fetch_staff", lambda: held.append(db.in_transaction()) or [_person(1), _person(2), _person(3)])
    with SessionLocal() as db:
        assert sync.sync_drivers(db)["ok"] is True
    assert held == [False]


# ---- the old list is still kept, and nothing reads it ----

def _same(db) -> bool:
    """The JSON list of each master's record says what its table says."""
    return (db.get(EeeTaxiVehicleMaster, 1).rows == [row.model_dump() for row in VEHICLES.read(db)]
            and db.get(EeeTaxiDriverMaster, 1).rows == [row.model_dump() for row in DRIVERS.read(db)])


def test_the_old_json_list_follows_every_change(client, monkeypatch):
    boss = _as(client, "boss", role="admin")
    with SessionLocal() as db:
        assert _same(db) and len(db.get(EeeTaxiVehicleMaster, 1).rows) == 4
    cab = _cabs(client, boss)[1]
    client.put(f"{VEHICLE_API}/rows", json={"was": cab["vehicle_no"], "row": dict(cab, dispatcher="Lalit")}, headers=boss)
    client.post(f"{VEHICLE_API}/rows", json={"row": {"vehicle_no": "HR55QA0020", "make": "TIGOR-EV"}}, headers=boss)
    client.delete(f"{VEHICLE_API}/rows/HR55QA0004", headers=boss)
    client.post(f"{DRIVER_API}/rows", json={"row": {"name": "NEW DRIVER"}}, headers=boss)
    client.delete(f"{DRIVER_API}/rows/q3", headers=boss)
    with SessionLocal() as db:
        set_availability(db, "HR55QA0001", False, "guard")
        assert _same(db) and [row["vehicle_no"] for row in db.get(EeeTaxiVehicleMaster, 1).rows] == ["HR55QA0020", "HR55QA0001", "HR55QA0002", "HR55QA0003"]
    monkeypatch.setattr(sync, "fetch_staff", lambda: [_person(1, department="ADHOC"), _person(2), _person(7)])
    with SessionLocal() as db:
        sync.sync_drivers(db)
        assert _same(db) and len(db.get(EeeTaxiDriverMaster, 1).rows) == 3


def test_reading_a_masters_record_does_not_fetch_the_old_list(client):
    seen: list[str] = []
    note = lambda conn, cursor, statement, *rest: seen.append(statement)   # noqa: E731
    event.listen(engine, "before_cursor_execute", note)
    try:
        with SessionLocal() as db:
            assert db.get(EeeTaxiDriverMaster, 1).updated_by == "test" and db.get(EeeTaxiVehicleMaster, 1) is not None
            sync.attendance_today(db)
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert seen and not any('"rows"' in statement or ".rows" in statement for statement in seen), seen


# ---- the revision that copied the lists ----

LIKE_LIVE = [
    {"driver_id": "a1b2c3d4", "name": "FIRST DRIVER", "truein_id": "EEED/VK/0001", "part_time_share": 38, "room_charge": 1500, "status": "Active"},
    {"driver_id": "e5f6a7", "name": "SECOND DRIVER", "truein_id": "EEED/VK/0002", "status": "Deactive", "an_old_field": "dropped long ago"},
    {"driver_id": "a1b2c3d4", "name": "THE SAME ID AGAIN"},                       # a key met before
    {"driver_id": "", "name": "NO ID"},                                           # no key
    "not a row at all",
    {"driver_id": "long", "name": "N" * 500, "part_time_share": "many", "room_charge": 9_999_999, "mobile": None},
]


def _to_0004(made, drivers=None, cabs=None) -> None:
    """A database as it stood before Q-18, with what the two masters held in their JSON lists."""
    import sqlalchemy as sa
    from alembic import command
    from app import migrations
    with made.begin() as conn:
        command.upgrade(migrations.config(conn), "0004")
        for name, rows in (("eee_taxi_driver_master", drivers), ("eee_taxi_vehicle_master", cabs)):
            if rows is not None:
                old = sa.table(name, sa.column("id"), sa.column("rows", sa.JSON), sa.column("updated_by"), sa.column("updated_at", sa.DateTime))
                conn.execute(sa.insert(old).values(id=1, rows=rows, updated_by="someone", updated_at=datetime(2026, 12, 24, 10)))


def test_the_revision_copies_both_lists_in_their_order_and_leaves_them_as_they_were(tmp_path):
    from app import migrations
    made = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    cabs = [{"vehicle_no": "HR55AX3523", "make": "TIGOR-EV", "fitness_expiry": "03/01/2026"}, {"vehicle_no": "DL52GD5215", "make": "CITREON -EC3"}]
    _to_0004(made, LIKE_LIVE, cabs)
    assert migrations.upgrade(made)[0] == "0005"   # and whatever came after it
    with made.connect() as conn:
        kept = conn.execute(text("SELECT driver_id, position, name, part_time_share, room_charge, mobile, updated_by FROM eee_taxi_drivers ORDER BY position")).all()
        assert [tuple(row)[:2] for row in kept] == [("a1b2c3d4", 0), ("e5f6a7", 1), ("long", 5)]
        assert tuple(kept[0])[3:] == (38, 1500, "", "someone") and tuple(kept[1])[3:5] == (35, 0)
        assert (len(kept[2].name), kept[2].part_time_share, kept[2].room_charge, kept[2].mobile) == (120, 35, 0, "")
        assert conn.execute(text("SELECT vehicle_no, make, fitness_expiry FROM eee_taxi_vehicles ORDER BY position")).all() == [
            ("HR55AX3523", "TIGOR-EV", "03/01/2026"), ("DL52GD5215", "CITREON -EC3", "")]
        import json
        assert json.loads(conn.execute(text("SELECT rows FROM eee_taxi_driver_master")).scalar()) == LIKE_LIVE   # read, never written
        assert json.loads(conn.execute(text("SELECT rows FROM eee_taxi_vehicle_master")).scalar()) == cabs
    made.dispose()


def test_the_revision_makes_empty_tables_where_no_master_was_ever_saved(tmp_path):
    from app import migrations
    made = create_engine(f"sqlite:///{(tmp_path / 'new.db').as_posix()}")
    _to_0004(made)
    assert migrations.upgrade(made)[0] == "0005"   # and whatever came after it
    with made.connect() as conn:
        assert inspect(conn).has_table("eee_taxi_vehicles")
        assert conn.execute(text("SELECT count(*) FROM eee_taxi_vehicles")).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM eee_taxi_drivers")).scalar() == 0
    made.dispose()


# ---- the pages ----

def test_the_pages_send_one_row_and_only_an_import_sends_the_list():
    cabs, men = (STATIC / "eee_vehicles.js").read_text(encoding="utf-8"), (STATIC / "eee_driver_master.js").read_text(encoding="utf-8")
    for code, prefix in ((cabs, "vm"), (men, "dm")):
        assert f'{prefix}SaveRow("PUT", {{ was: row.' in code and f'{prefix}SaveRow("POST", {{ row: ' in code and f'{prefix}SaveRow("DELETE", ' in code
        assert f"{prefix}SaveRows" not in code
        assert f'{prefix}SaveRow("PUT", {{ was: row.{"vehicle_no" if prefix == "vm" else "driver_id"}, seen: row, row: ' in code   # what the page showed
    assert cabs.count("JSON.stringify({ rows })") == 1 and "vmSaveAll(data.rows" in cabs      # the import, and nothing else
    assert "JSON.stringify({ rows })" not in men


def test_the_row_form_waits_for_its_save_and_shows_why_it_was_refused():
    """It closed at once, so a refusal (a plate already in the master, a room charge that is not an amount) came up as
    "Something went wrong" with what was typed gone."""
    code = (STATIC / "eee_rates.js").read_text(encoding="utf-8")
    form = code[code.index("function mstRowForm("):code.index("async function mstDownload(")]
    assert "try { await onSave(values); close(); }" in form and "done.disabled = false" in form
    assert "when you save the master" not in code


def test_the_check_says_when_the_old_list_and_the_table_part(client):
    """``python -m scripts.check_masters``, for the day the old list is let go or the old code has to come back."""
    from scripts.check_masters import compare
    with SessionLocal() as db:
        found = compare(db, VEHICLES)
        assert (found["table"], found["list"], found["only_table"], found["only_list"], found["differ"], found["order"]) == (4, 4, [], [], [], True)
        db.execute(text("UPDATE eee_taxi_vehicles SET customer = 'X' WHERE vehicle_no = 'HR55QA0002'"))
        db.execute(text("DELETE FROM eee_taxi_vehicles WHERE vehicle_no = 'HR55QA0004'"))
        db.info.clear()                       # written behind the master's back: what it had read is let go
        found = compare(db, VEHICLES)
        assert (found["table"], found["differ"], found["only_list"], found["only_table"]) == (3, ["HR55QA0002"], ["HR55QA0004"], [])
        db.rollback()
    code = (Path(__file__).resolve().parents[1] / "scripts" / "check_masters.py").read_text(encoding="utf-8")
    assert "SET TRANSACTION READ ONLY" in code and "init_db" not in code and ".commit()" not in code     # it only reads
