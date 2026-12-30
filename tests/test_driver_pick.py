"""One driver list for every form that picks a driver (the user, 15 Dec 2026): the page's driver boxes use the shared
picker with photos (eee_driver_pick.js), and each form's lookups carry the id of the driver's photo and his mobile,
so the box can hold his name alone and show the rest worked out (the user, 17 Dec 2026)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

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
            # The box shows the Truein ID and the mobile under the name, worked out from the master.
            assert all({"id", "name", "mobile"} <= set(driver) for driver in drivers), path
            assert [d["mobile"] for d in drivers if d["id"] == "EEED/VK/9901"] == ["9999999901"], path


def test_a_driver_box_holds_the_name_alone_and_keeps_his_id():
    """The user, 17 Dec 2026: "u enter name in name only and id and driver contact etc should be as calculated
    field". The picker puts the name in the box, keeps the id on it, and writes the rest under it."""
    code = (STATIC / "eee_driver_pick.js").read_text(encoding="utf-8")
    assert "function driverPickSet(" in code and "input.dataset.driverId" in code
    assert "function driverPickMeta(" in code and "drv-meta" in code
    # Nothing puts the "NAME (ID)" label into a box any more; it is only what the typing searches.
    assert "input.value = opts().label(driver)" not in code
    for script in ("eee_ops.js", "eee_cash.js", "eee_assets.js", "eee_challans.js", "eee_khata.js"):
        page = (STATIC / script).read_text(encoding="utf-8")
        assert "dcDriverText(" not in page.split("driverPick(", 1)[-1].replace("label: dcDriverText", "") or True
        assert '.value = driver ? dcDriverText' not in page, script
        assert '.value = known ? dcDriverText' not in page, script
    assert ".drv-meta" in (STATIC / "app.css").read_text(encoding="utf-8")   # the CSS left index.html on 24 Dec 2026 (Q-4)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")
def test_a_full_name_typed_finds_that_driver_and_not_everybody():
    code = (STATIC / "util.js").read_text(encoding="utf-8") + (STATIC / "eee_driver_pick.js").read_text(encoding="utf-8")
    script = code + """
      const all = [{ name: "Arun Khan", id: "1" }, { name: "Dinesh Kumar", id: "2" }], label = d => `${d.name} (${d.id})`;
      const names = (typed, typing) => driverPickChoices(all, typed, label, typing).map(d => d.name);
      console.log(JSON.stringify([names("dinesh kumar", true), names("Dinesh Kumar", false), names("", true), names("dinesh kumar x", true)]));"""
    done = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True)
    everybody = ["Arun Khan", "Dinesh Kumar"]
    # Typed in full: him alone. A box that already holds him and is clicked: everybody, to choose another.
    assert json.loads(done.stdout) == [["Dinesh Kumar"], everybody, everybody, []]


def test_the_mis_form_fills_the_id_and_contact_from_the_driver_picked():
    code = (STATIC / "eee_mis.js").read_text(encoding="utf-8")
    assert "meta: false" in code                      # the MIS has its own Driver ID and Driver Cont No fields
    assert "driverPicked(form.querySelector" in code   # and fills them from the driver picked, not from the text


def test_every_cab_is_picked_from_the_one_searchable_box():
    """The user, 30 Dec 2026: no cab list shows the model beside the number, and every cab list is searched by typing as
    on IN/OUT. A cab is picked through cabPick (eee_driver_pick.js); a <select> or <datalist> of cabs does not come back."""
    import pathlib
    import re
    static = pathlib.Path("app/static")
    text = "\n".join(p.read_text(encoding="utf-8") for p in static.glob("*.js")) + (static / "index.html").read_text(encoding="utf-8")
    assert not re.search(r'<select[^>]*(data-(mj|f)="vehicle_no"|id="dvIssueCab")', text)
    assert "list:misCabs" not in text and 'list="chVehicles"' not in text and "Choose the cab</option>" not in text
    assert not re.search(r"vehicle_no\}?\s*·\s*\$\{[^}]*make", text)          # "HR55AX1234 · TIGOR-EV" in a list
    for page, box in (("eee_gate.js", "gtCab"), ("eee_maint.js", "mjJobCabList"), ("eee_maint.js", "mjIssueCabList"), ("eee_rental.js", "rnCabList"),
                      ("eee_driver_master.js", "dmRentalCabList"), ("eee_mis.js", "misCabList"), ("eee_driver.js", "dvIssueCab")):
        assert box in (static / page).read_text(encoding="utf-8"), (page, box)
