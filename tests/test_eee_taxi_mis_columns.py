"""Excel-like column filters and sort on the MIS list, and the driver's Department (the user, 10 Dec 2026)."""
import json

from app.database import SessionLocal
from app.models import EeeTaxiDriverMaster
from tests.test_eee_taxi_mis import ENDPOINT, VEHICLE, _booked, client, headers  # noqa: F401  (fixtures)

RENTAL = {"driver_id": "d2", "name": "RENT DRIVER", "truein_id": "EEED/VK/9002", "mobile": "9000000002",
          "department": "Daily Rental"}
ETS = {"driver_id": "d1", "name": "TEST DRIVER", "truein_id": "EEED/VK/9001", "mobile": "9000000001", "department": "ETS"}


def _setup(client, headers):
    with SessionLocal() as db:
        db.query(EeeTaxiDriverMaster).delete()
        db.add(EeeTaxiDriverMaster(id=1, rows=[ETS, RENTAL]))
        db.commit()
    trips = [
        _booked(company_name="B2C", trip_fare="500"),
        _booked(company_name="PWC", trip_fare="1200"),
        _booked(company_name="EY", driver_id="EEED/VK/9002", driver_name="RENT DRIVER", driver_contact="9000000002",
                trip_fare="300"),
    ]
    for trip in trips:
        assert client.post(ENDPOINT, json=trip, headers=headers).status_code in (200, 201)


def _list(client, headers, **params):
    query = {"date_from": "2026-11-01", "date_to": "2026-11-30", **params}
    if "filters" in query:
        query["filters"] = json.dumps(query["filters"])
    response = client.get(ENDPOINT, params=query, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_each_trip_carries_its_drivers_department(client, headers):
    _setup(client, headers)
    trips = _list(client, headers)["trips"]
    assert {t["driver_name"]: t["department"] for t in trips} == {"TEST DRIVER": "ETS", "RENT DRIVER": "Daily Rental"}


def test_department_filter_keeps_rental_drivers_only(client, headers):
    _setup(client, headers)
    data = _list(client, headers, filters={"department": ["Daily Rental"]})
    assert [t["driver_name"] for t in data["trips"]] == ["RENT DRIVER"]
    assert data["summary"]["trips"] == 1 and data["summary"]["trip_fare"] == 300


def test_several_clients_at_once(client, headers):
    _setup(client, headers)
    data = _list(client, headers, filters={"company_name": ["PWC", "EY"]})
    assert sorted(t["company_name"] for t in data["trips"]) == ["EY", "PWC"]


def test_values_list_counts_and_leaves_out_its_own_filter(client, headers):
    _setup(client, headers)
    params = {"date_from": "2026-11-01", "date_to": "2026-11-30", "column": "company_name",
              "filters": json.dumps({"company_name": ["PWC"], "department": ["ETS"]})}
    data = client.get(f"{ENDPOINT}/values", params=params, headers=headers).json()
    # The client filter itself is ignored; the department filter still narrows the list.
    assert data["values"] == [{"value": "B2C", "count": 1}, {"value": "PWC", "count": 1}]


def test_blank_department_is_offered_and_filtered(client, headers):
    _setup(client, headers)
    hired = _booked(company_name="B2C", hired="Yes", driver_id="", driver_name="OUTSIDE", driver_contact="9111111111",
                    cab_no="DL01AB1234")
    assert client.post(ENDPOINT, json=hired, headers=headers).status_code in (200, 201)
    params = {"date_from": "2026-11-01", "date_to": "2026-11-30", "column": "department"}
    values = client.get(f"{ENDPOINT}/values", params=params, headers=headers).json()["values"]
    assert values[-1] == {"value": "(Blank)", "count": 1}
    data = _list(client, headers, filters={"department": ["(Blank)"]})
    assert [t["driver_name"] for t in data["trips"]] == ["OUTSIDE"]


def test_sort_by_fare_as_numbers(client, headers):
    _setup(client, headers)
    up = [t["trip_fare"] for t in _list(client, headers, sort="fare", sort_dir=1)["trips"]]
    down = [t["trip_fare"] for t in _list(client, headers, sort="fare", sort_dir=-1)["trips"]]
    assert up == ["300", "500", "1200"] and down == ["1200", "500", "300"]


def test_check_and_status_filters(client, headers):
    _setup(client, headers)
    assert len(_list(client, headers, filters={"check": ["OK"]})["trips"]) == 3
    assert len(_list(client, headers, filters={"status": ["Closed"]})["trips"]) == 0


def test_unknown_column_is_refused(client, headers):
    _setup(client, headers)
    response = client.get(ENDPOINT, params={"filters": json.dumps({"password": ["x"]})}, headers=headers)
    assert response.status_code == 422
    assert client.get(f"{ENDPOINT}/values", params={"column": "nope"}, headers=headers).status_code == 422
