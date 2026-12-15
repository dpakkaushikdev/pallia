"""One driver list for every form that picks a driver (the user, 15 Dec 2026): the page's driver boxes use the shared
picker with photos (eee_driver_pick.js), and each form's lookups carry the id of the driver's photo."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
DRIVER_BOXES = ["dcDriver", "cxDriver", "akDriver", "akKitDriver", "chDriver"]


def test_every_driver_box_is_the_shared_picker():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for box in DRIVER_BOXES:
        tag = re.search(rf'<input[^>]*id="{box}"[^>]*>', page)
        assert tag, box
        assert 'list="' not in tag.group(0), f"{box} still uses a datalist"
        assert 'role="combobox"' in tag.group(0), box
        assert re.search(rf'<div class="drv-pick">\s*<input[^>]*id="{box}"', page), f"{box} is not inside a .drv-pick box"
    assert not re.search(r'<datalist id="(dcDrivers|cxDrivers|akDrivers|akKitDrivers|chDrivers)"', page)
    assert "eee_driver_pick.js" in page


def test_the_pages_wire_the_shared_picker():
    for script, box in [("eee_ops.js", "#dcDriver"), ("eee_cash.js", "#cxDriver"), ("eee_assets.js", "#akDriver"),
                        ("eee_assets.js", "#akKitDriver"), ("eee_challans.js", "#chDriver")]:
        code = (STATIC / script).read_text(encoding="utf-8")
        assert f'driverPick($("{box}")' in code, (script, box)
    assert "driverPick(input" in (STATIC / "eee_mis.js").read_text(encoding="utf-8")


def test_form_lookups_carry_each_drivers_photo(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.models import User, UserRole
    from app.services.auth import get_password_hash
    from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
    from app.database import SessionLocal

    with TestClient(app) as client:
        # An admin of this test's own, written straight to the database: the suite shares one database and only
        # the first account registered is an admin, whichever test file made it.
        with SessionLocal() as db:
            if db.query(User).filter(User.email == "pick@test.com").first() is None:
                db.add(User(email="pick@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.ADMIN, is_active=True))
                db.commit()
        token = client.post("/api/auth/login", json={"email": "pick@test.com", "password": "Password123"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        with SessionLocal() as db:
            save_driver_rows(db, [DriverRow(driver_id="D1", name="Pick Driver", truein_id="EEED/VK/9901", mobile="9999999901", status="Active")], "test")
            db.commit()
        for path in ["/api/eee-taxi/driver-entries", "/api/eee-taxi/cash-collections?month=2026-12", "/api/eee-taxi/challans", "/api/eee-taxi/assets"]:
            body = client.get(path, headers=headers)
            assert body.status_code == 200, (path, body.text)
            drivers = body.json()["lookups"]["drivers"]
            assert drivers and all("photo" in driver for driver in drivers), path
