from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models import ExternalApiEvent, PalliaVehicleMaster, User, UserRole
from app.services import eee_rights
from app.services.auth import create_access_token, get_password_hash


def _user_headers(db, role=UserRole.ADMIN, permissions=None):
    email = f"pallia-test-{uuid.uuid4().hex}@example.com"
    user = User(email=email, hashed_password=get_password_hash("Password123"), role=role,
                permissions=permissions if permissions is not None else ["billing"])
    db.add(user)
    db.commit()
    return user, {"Authorization": f"Bearer {create_access_token({'sub': email})}"}


def test_pallia_vehicle_master_keeps_csv_details_and_legacy_strings(monkeypatch):
    with TestClient(app) as client:
        with SessionLocal() as db:
            db.query(PalliaVehicleMaster).delete()
            user, headers = _user_headers(db, role=UserRole.USER, permissions=["api"])
            # Since 19 Dec 2026 the vehicle list is the verification API's own master, so it takes the same
            # module as the verification itself: a user of another Pallia module is refused all three.
            _, billing_headers = _user_headers(db, role=UserRole.USER, permissions=["billing"])
            db.commit()
        try:
            assert client.get("/api/pallia/vehicle-master", headers=headers).status_code == 200
            assert client.get("/api/pallia/vehicle-master", headers=billing_headers).status_code == 403
            assert client.post("/api/pallia/vehicle-verification", headers=billing_headers,
                               json={"vehicles": ["NL01AA1234"]}).status_code == 403
            assert client.put("/api/pallia/vehicle-master", headers=billing_headers,
                              json={"vehicles": ["DL10CY2147"]}).status_code == 403
            response = client.put("/api/pallia/vehicle-master", headers=headers, json={
                "edit_password": "an older page still sends one",
                "vehicles": [
                    {"exc": "1", "Registration No": "HR55BD8390", "registration_date": "3/30/2021", "Make": "TATA MOTORS LTD", "Model": "TATA SIGNA 4018.S BSVI"},
                    "DL10CY2147",
                ],
            })
            assert response.status_code == 200, response.text
            rows = response.json()["vehicles"]
            assert rows[0] == {"exc": "1", "registration_no": "HR55BD8390", "registration_date": "3/30/2021", "make": "TATA MOTORS LTD", "model": "TATA SIGNA 4018.S BSVI"}
            assert rows[1]["registration_no"] == "DL10CY2147"
            assert client.get("/api/pallia/vehicle-master", headers=headers).json()["vehicles"] == rows

            _, eee_headers = _user_headers(db, role=UserRole.USER, permissions=["eee_taxi"])
            assert client.get("/api/pallia/vehicle-master", headers=eee_headers).status_code == 403
        finally:
            with SessionLocal() as db:
                db.query(PalliaVehicleMaster).delete()
                db.query(User).filter(User.email.like("pallia-test-%@example.com")).delete(synchronize_session=False)
                db.commit()


def test_surepass_verification_logs_each_vehicle_by_user_and_returns_csv(monkeypatch):

    class FakeResponse:
        status_code = 200
        is_success = True
        text = ""

        @staticmethod
        def json():
            return {"success": True, "data": {"registration_number": "NL01AH6556"}}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def post(self, url, json):
            assert url.endswith("/rc/rc-v2")
            assert json["enrich"] is False
            return FakeResponse()

    monkeypatch.setattr("httpx.AsyncClient", FakeClient)
    monkeypatch.setattr(settings, "auth_token_surepass", "test-token")
    with TestClient(app) as client:
        with SessionLocal() as db:
            db.query(ExternalApiEvent).filter(ExternalApiEvent.api_name == "surepass").delete()
            db.query(PalliaVehicleMaster).delete()
            user, headers = _user_headers(db, role=UserRole.USER, permissions=["api"])
            admin, admin_headers = _user_headers(db)
            db.add(PalliaVehicleMaster(id=1, vehicles=["NL01AH6556", "DL10CY2147"]))
            db.commit()
        response = client.post("/api/pallia/vehicle-verification", headers=headers, json={"vehicles": ["NL01AH6556", "DL10CY2147"]})
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/csv")
        assert "vehicle_number" in response.text and "NL01AH6556" in response.text
        dashboard = client.get("/api/dashboard/external-apis", headers=admin_headers)
        assert dashboard.status_code == 200, dashboard.text
        user_summary = next(row for row in dashboard.json()["by_user"] if row["email"] == user.email)
        assert user_summary["total_calls"] == 2
        assert user_summary["successful"] == 2
        assert user_summary["estimated_charged"] == 8.0
        assert sum(day["count"] for day in dashboard.json()["by_day"]) == 2
        assert any(row["model"] == "rc-v2" and row["total_calls"] == 2 and row["estimated_charged"] == 8.0 for row in dashboard.json()["by_api"])
        wallet = client.get("/api/pallia/wallet", headers=headers)
        assert wallet.status_code == 200 and wallet.json()["balance"] == 56212.51
        with SessionLocal() as db:
            db.query(ExternalApiEvent).filter(ExternalApiEvent.api_name == "surepass").delete()
            db.query(PalliaVehicleMaster).delete()
            db.query(User).filter(User.id.in_([user.id, admin.id])).delete(synchronize_session=False)
            db.commit()


def test_surepass_batch_keeps_successes_and_failure_rows_in_csv(monkeypatch):
    import csv
    import io

    class FakeResponse:
        status_code = 200
        is_success = True
        text = ""

        def __init__(self, payload, status=200):
            self.payload = payload
            self.status_code = status
            self.is_success = 200 <= status < 300

        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def post(self, url, json):
            if json["id_number"] == "NL01AA1004":
                return FakeResponse({"success": False, "message": "RC service unavailable"}, status=503)
            if json["id_number"] == "NL01AA1005":
                raise RuntimeError("simulated per-vehicle failure")
            if json["id_number"] == "NL01AA1006":
                return FakeResponse({"success": False, "message": "Registration not found"})
            return FakeResponse({"success": True, "data": {"registration_number": json["id_number"]}})

    monkeypatch.setattr("httpx.AsyncClient", FakeClient)
    monkeypatch.setattr(settings, "auth_token_surepass", "test-token")
    vehicles = [f"NL01AA100{number}" for number in range(1, 5)]
    extra_vehicles = ["NL01AA1005", "NL01AA1006"]
    with TestClient(app) as client:
        with SessionLocal() as db:
            db.query(ExternalApiEvent).filter(ExternalApiEvent.api_name == "surepass").delete()
            db.query(PalliaVehicleMaster).delete()
            user, headers = _user_headers(db, role=UserRole.USER, permissions=["api"])
            db.add(PalliaVehicleMaster(id=1, vehicles=vehicles + extra_vehicles))
            db.commit()
        response = client.post("/api/pallia/vehicle-verification", headers=headers, json={"vehicles": vehicles})
        assert response.status_code == 200, response.text
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
        assert len(rows) == 4
        assert {row["vehicle_number"] for row in rows} == set(vehicles)
        assert sum(row["success"] == "true" for row in rows) == 3
        failed = next(row for row in rows if row["vehicle_number"] == "NL01AA1004")
        assert failed["success"] == "false"
        assert "HTTP 503" in failed["error"]
        exception_rows = client.post("/api/pallia/vehicle-verification", headers=headers,
                                     json={"vehicles": extra_vehicles})
        assert exception_rows.status_code == 200
        exception_csv = list(csv.DictReader(io.StringIO(exception_rows.content.decode("utf-8-sig"))))
        assert len(exception_csv) == 2
        runtime_failure = next(row for row in exception_csv if row["vehicle_number"] == "NL01AA1005")
        api_failed = next(row for row in exception_csv if row["vehicle_number"] == "NL01AA1006")
        assert "RuntimeError" in runtime_failure["error"]
        assert api_failed["success"] == "false" and "Registration not found" in api_failed["error"]
        assert client.get("/api/pallia/wallet", headers=headers).json()["balance"] == 56196.51
        with SessionLocal() as db:
            events = db.query(ExternalApiEvent).filter(ExternalApiEvent.user_id == user.id).all()
            assert len(events) == 6
            assert sum(event.success for event in events) == 3
            assert all(float(event.charge_amount) == 4.0 for event in events)
            db.query(ExternalApiEvent).filter(ExternalApiEvent.api_name == "surepass").delete()
            db.query(PalliaVehicleMaster).delete()
            db.query(User).filter(User.id == user.id).delete()
            db.commit()


def test_surepass_bank_verification_derives_ifsc_details_and_keeps_csv_rows(monkeypatch):
    import csv
    import io

    class FakeResponse:
        def __init__(self, payload, status=200):
            self.payload = payload
            self.status_code = status
            self.is_success = 200 <= status < 300
            self.text = ""

        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def post(self, url, json):
            assert url.endswith("/api/v1/bank-verification")
            assert json["ifsc_details"] is bool(json["ifsc"])
            if json["id_number"] == "BAD-ACCOUNT":
                return FakeResponse({"success": False, "message": "Account not found"}, status=422)
            return FakeResponse({"data": {"account_exists": True, "full_name": "A YADAV",
                                           "ifsc_details": {"bank": "C Bank"}},
                                 "success": True, "message": None})

    monkeypatch.setattr("httpx.AsyncClient", FakeClient)
    monkeypatch.setattr(settings, "auth_token_surepass", "test-token")
    accounts = [
        {"id_number": "219101000000000", "ifsc": "barb0damoha"},
        {"id_number": "000123456789", "ifsc": ""},
        {"id_number": "BAD-ACCOUNT", "ifsc": "CNRB0000000"},
        {"id_number": "", "ifsc": ""},
    ]
    with TestClient(app) as client:
        with SessionLocal() as db:
            db.query(ExternalApiEvent).filter(ExternalApiEvent.api_name == "surepass").delete()
            user, headers = _user_headers(db, role=UserRole.USER, permissions=["api"])
            db.commit()
        response = client.post("/api/pallia/bank-verification", headers=headers, json={"accounts": accounts})
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/csv")
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
        assert len(rows) == 4
        assert rows[0]["ifsc"] == "BARB0DAMOHA" and rows[0]["ifsc_details"] == "true"
        assert rows[0]["data.account_exists"] == "True" and rows[0]["data.full_name"] == "A YADAV"
        assert rows[1]["ifsc_details"] == "false" and rows[1]["success"] == "true"
        assert rows[2]["success"] == "false" and "HTTP 422" in rows[2]["error"]
        assert rows[3]["success"] == "false" and "ID Number is required" in rows[3]["error"]
        with SessionLocal() as db:
            events = db.query(ExternalApiEvent).filter(ExternalApiEvent.user_id == user.id).all()
            assert len(events) == 3
            assert all(event.model == "bank-verification" for event in events)
            db.query(ExternalApiEvent).filter(ExternalApiEvent.api_name == "surepass").delete()
            db.query(User).filter(User.id == user.id).delete()
            db.commit()


def test_surepass_company_and_gstin_endpoints_return_per_input_csv_and_log_calls(monkeypatch):
    import csv
    import io

    class FakeResponse:
        def __init__(self, payload, status=200):
            self.payload = payload
            self.status_code = status
            self.is_success = 200 <= status < 300
            self.text = ""

        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def post(self, url, json):
            if url.endswith("/corporate/company-details"):
                assert set(json) == {"id_number"}
                if json["id_number"] == "BAD-CIN":
                    return FakeResponse({"success": False, "message": "Company not found"}, status=422)
                return FakeResponse({"success": True, "data": {"company": {"status": "Active"}}})
            assert url.endswith("/corporate/gstin")
            assert json == {"id_number": "08AKWPJ1234H1ZN", "financial_year": "2024",
                            "filing_status": True, "hsn_info": False,
                            "filing_frequency": True, "split_address": False}
            return FakeResponse({"success": True, "data": {"gstin": json["id_number"], "business_name": "MINDA"}})

    monkeypatch.setattr("httpx.AsyncClient", FakeClient)
    monkeypatch.setattr(settings, "auth_token_surepass", "test-token")
    with TestClient(app) as client:
        with SessionLocal() as db:
            user, headers = _user_headers(db, role=UserRole.USER, permissions=["api"])
            db.commit()
        company = client.post("/api/pallia/company-details", headers=headers, json={
            "requests": [{"id_number": "U65999MH1995PLC123456"}, {"id_number": "BAD-CIN"}, {"id_number": ""}]
        })
        assert company.status_code == 200, company.text
        company_rows = list(csv.DictReader(io.StringIO(company.content.decode("utf-8-sig"))))
        assert len(company_rows) == 3
        assert company_rows[0]["data.company.status"] == "Active" and company_rows[0]["success"] == "true"
        assert company_rows[1]["success"] == "false" and "HTTP 422" in company_rows[1]["error"]
        assert "ID Number is required" in company_rows[2]["error"]

        gstin = client.post("/api/pallia/corporate-gstin", headers=headers, json={
            "requests": [{"id_number": "08AKWPJ1234H1ZN", "financial_year": "2024",
                          "filing_status": True, "filing_frequency": True}]
        })
        assert gstin.status_code == 200, gstin.text
        gstin_rows = list(csv.DictReader(io.StringIO(gstin.content.decode("utf-8-sig"))))
        assert len(gstin_rows) == 1 and gstin_rows[0]["success"] == "true"
        assert gstin_rows[0]["data.business_name"] == "MINDA"
        assert gstin_rows[0]["filing_status"] == "true" and gstin_rows[0]["hsn_info"] == "false"
        assert client.get("/api/pallia/wallet", headers=headers).json()["balance"] == 56220.51
        with SessionLocal() as db:
            events = db.query(ExternalApiEvent).filter(ExternalApiEvent.user_id == user.id).all()
            assert len(events) == 3  # blank identifier is retained in CSV without a paid API call
            assert {event.model for event in events} == {"company-details", "corporate-gstin"}
            assert sum(event.success for event in events) == 2
            db.query(ExternalApiEvent).filter(ExternalApiEvent.user_id == user.id).delete(synchronize_session=False)
            db.query(User).filter(User.id == user.id).delete()
            db.commit()
def test_external_api_dashboard_daily_date_expression_compiles_for_postgres():
    from sqlalchemy import func, select
    from sqlalchemy.dialects import postgresql

    statement = select(func.date(ExternalApiEvent.created_at).label("day"))
    compiled = str(statement.compile(dialect=postgresql.dialect())).lower()
    assert "date(" in compiled
    assert "strftime" not in compiled


def _own(db, rights):
    return _user_headers(db, role=UserRole.USER, permissions=eee_rights.to_permissions(rights))


def test_one_login_holds_any_modules_together_and_there_is_no_business_to_choose():
    """The user, 28 Dec 2026: "accounts manager can have access of accounts module as well as API module"."""
    with TestClient(app) as client:
        with SessionLocal() as db:
            admin, admin_headers = _user_headers(db)
            db.commit()
        email = f"pallia-test-{uuid.uuid4().hex}@example.com"
        made = client.post("/api/auth/register", headers=admin_headers, json={
            "email": email, "password": "Password123", "role": "user",
            "rights": {"accounts.khata": "s", "accounts.approve": "e", "api.verify": "sa", "api.dashboard": "s"}})
        assert made.status_code == 201, made.text
        user = made.json()
        assert "business" not in user and user["rights"]["api.verify"] == "sa" and user["rights"]["accounts.khata"] == "s"
        with SessionLocal() as db:
            headers = {"Authorization": f"Bearer {create_access_token({'sub': email})}"}
            assert client.get("/api/eee-taxi/khata", headers=headers).status_code == 200
            assert client.get("/api/pallia/vehicle-master", headers=headers).status_code == 200
            assert client.get("/api/dashboard/external-apis", headers=headers).status_code == 200
            assert client.get("/api/eee-taxi/challans", headers=headers).status_code == 403
            # A page sent before that day still names a business: it is not read.
            old = client.patch(f"/api/auth/users/{user['id']}", headers=admin_headers, json={
                "business": "pallia", "rights": {"sign.invoices": "sa", "mis.trips": "s"}})
            assert old.status_code == 200 and old.json()["rights"]["mis.trips"] == "s" and old.json()["rights"]["sign.invoices"] == "sa"
            assert client.patch(f"/api/auth/users/{user['id']}", headers=admin_headers, json={"rights": {}}).status_code == 400
            db.query(User).filter(User.id.in_([user["id"], admin.id])).delete(synchronize_session=False)
            db.commit()


def test_an_account_with_signing_or_api_alone_reads_nothing_of_the_taxi():
    with TestClient(app) as client:
        with SessionLocal() as db:
            _, new = _own(db, {"api.verify": "s"})
            _, old = _user_headers(db, role=UserRole.USER, permissions=["accounts"])
        for headers in (new, old):
            assert client.get("/api/eee-taxi/drivers", headers=headers).status_code == 403
            assert client.get("/api/eee-taxi/reports/business?months=2026-12", headers=headers).status_code == 403
        # what the old tick gave is what it still gives
        mine = client.get("/api/auth/me", headers=old).json()["rights"]
        assert {key for key, acts in mine.items() if acts} == {"sign.accounts"}
        # seeing the verification is not making a lookup: each one costs money
        assert client.get("/api/pallia/vehicle-master", headers=new).status_code == 200
        refused = client.post("/api/pallia/vehicle-verification", headers=new, json={"vehicles": ["NL01AA1234"]})
        assert refused.status_code == 403 and "Verification API" in refused.json()["detail"]
        assert client.get("/api/dashboard/external-apis", headers=new).status_code == 403
        with SessionLocal() as db:
            db.query(User).filter(User.email.like("pallia-test-%@example.com")).delete(synchronize_session=False)
            db.commit()


def test_the_verification_master_goes_by_add_edit_and_delete_and_asks_no_password():
    row = lambda no, make="TATA": {"exc": "", "registration_no": no, "registration_date": "", "make": make, "model": ""}  # noqa: E731
    with TestClient(app) as client:
        with SessionLocal() as db:
            kept = db.get(PalliaVehicleMaster, 1)
            before = (list(kept.vehicles or []), dict(kept.api_rates or {}) or None) if kept else None
            db.query(PalliaVehicleMaster).delete()
            db.commit()
            who = {act: _own(db, {"api.master": act})[1] for act in ("s", "a", "e", "d")}
        put = lambda act, *rows: client.put("/api/pallia/vehicle-master", headers=who[act], json={"vehicles": list(rows)}).status_code  # noqa: E731
        one, two = "HR55BD8390", "DL10CY2147"
        try:
            assert put("s", row(one)) == 403 and put("e", row(one)) == 403 and put("a", row(one), row(two)) == 200
            assert put("a", row(one, "BYD"), row(two)) == 403 and put("e", row(one, "BYD"), row(two)) == 200
            assert put("e", row(one, "BYD")) == 403 and put("d", row(one, "BYD")) == 200
            assert put("s", row(one, "BYD")) == 200          # nothing moved, nothing to refuse
            values = {"rc_verification": 4.5, "aadhaar_pan_link": None, "bank_verification": 12,
                      "company_details": None, "corporate_cin": 8, "corporate_gstin": 6}
            assert client.put("/api/pallia/api-rates", headers=who["a"], json={"rates": values}).status_code == 403
            saved = client.put("/api/pallia/api-rates", headers=who["e"], json={"rates": values})
            assert saved.status_code == 200 and saved.json()["rates"] == values, saved.text
            assert client.get("/api/pallia/api-rates", headers=who["s"]).json()["rates"] == values
        finally:
            with SessionLocal() as db:
                db.query(PalliaVehicleMaster).delete()
                if before is not None:
                    db.add(PalliaVehicleMaster(id=1, vehicles=before[0], api_rates=before[1]))
                db.query(User).filter(User.email.like("pallia-test-%@example.com")).delete(synchronize_session=False)
                db.commit()
