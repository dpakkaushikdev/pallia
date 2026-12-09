"""How the AppSheet loaders place a row's driver in our driver master."""
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key
from scripts.load_debit_credit import _driver, phone_index

NITISH = DriverRow(driver_id="a1", name="Nitish Kumar", truein_id="EEED/VK/0606", mobile="9359630640", status="Active")
RAMA = DriverRow(driver_id="a2", name="Ramashankar Pandey", truein_id="EEED/TP/0304", mobile="8429662070", status="Deactive")
MUNESH = DriverRow(driver_id="a3", name="Munesh Singh", truein_id="EEED/VK/0608", mobile="9910232387", status="Active")
TWIN_A = DriverRow(driver_id="a4", name="Amit Kumar", truein_id="EEED/VK/0701", mobile="9000000009", status="Active")
TWIN_B = DriverRow(driver_id="a5", name="Amit Kumar", truein_id="EEED/VK/0702", mobile="9000000009", status="Active")
MASTER = [NITISH, RAMA, MUNESH, TWIN_A, TWIN_B]
BY_ID = {id_key(d.truein_id): d for d in MASTER}
SHEET = {
    "n1": {"Name": "NITISH KUMAR", "Mobile": 9359630640.0, "Truein ID": "EEED/VK/606"},      # the 0 left out
    "r1": {"Name": "RAMASHANKAR", "Mobile": 8429662070.0, "Truein ID": "EEED/TP/0370"},       # another driver's number typed
    "m1": {"Name": "MUNESH SINGH", "Mobile": 8700680847.0, "Truein ID": "EEED/VK/0000"},      # another phone
    "x1": {"Name": "SOMEBODY ELSE", "Mobile": 9359630640.0, "Truein ID": "00000"},            # Nitish's phone, another man
    "t1": {"Name": "AMIT KUMAR", "Mobile": 9000000009.0, "Truein ID": ""},                    # two drivers share this phone
}


def _place(ref, mapped=None):
    return _driver(ref, SHEET, {}, BY_ID, phone_index(MASTER), mapped)


def test_a_mistyped_truein_id_is_placed_by_the_same_mobile_under_the_same_name():
    assert _place("n1") == ("EEED/VK/0606", "Nitish Kumar")
    assert _place("r1") == ("EEED/TP/0304", "Ramashankar Pandey")


def test_a_shared_phone_or_another_name_places_nobody():
    assert _place("x1") == ("00000", "SOMEBODY ELSE")
    assert _place("t1") == (None, "AMIT KUMAR")
    assert _place("m1") == ("EEED/VK/0000", "MUNESH SINGH")


def test_a_driver_can_be_placed_by_hand():
    assert _place("m1", {"m1": "EEED/VK/0608"}) == ("EEED/VK/0608", "Munesh Singh")


def test_the_drivers_the_user_placed_are_kept_on_every_load():
    from scripts.load_cash_collection import KNOWN_DRIVERS

    assert KNOWN_DRIVERS["750504a4"] == "EEED/VK/0608"
    assert KNOWN_DRIVERS["eee061"] == "EEED/VK/0492"
