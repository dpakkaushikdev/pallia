"""The sheet sync reads the sheet's driver and cab through the masters and keeps what the MIS knows better."""
from datetime import date

from app.models import EeeTaxiMisTrip
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import MasterIndex, MisTrip
from scripts.fix_mis_driver_ids import Master
from scripts.sync_mis_month import _plan, resolve_crew

DRIVERS = [DriverRow(name="YASH SHUKLA", truein_id="EEED/VK/UDH/0604", mobile="9000000001", status="Active"),
           DriverRow(name="DALEEP SINGH", truein_id="EEED/VK/UDH/0600", mobile="9000000002", status="Active")]
PLATES = {"HR55BA1313", "HR55AX9857"}


def _masters():
    index = MasterIndex(plates=set(PLATES))
    for driver in DRIVERS:
        index.by_truein[driver.truein_id.replace("/", "")] = driver
        index.by_phone[driver.mobile] = [driver]
        index.by_name[driver.name.lower().replace(" ", "")] = driver
    return Master(DRIVERS), index


def _trip(**over) -> MisTrip:
    base = dict(date="2026-12-05", company_name="PWC", guest_name="A Guest", pickup_time="08:00", route_no="R1",
                dispatcher_name="vinod", driver_id="EEED/VK/UDH604", driver_name="Yash shukla",
                driver_contact="9000000001", cab_no="HR55BA1313")
    return MisTrip(**{**base, **over})


def _row(**over) -> EeeTaxiMisTrip:
    data = _trip(**{"dispatcher_name": "Sanjay Kumar", "driver_id": "EEED/VK/UDH/0604", "driver_name": "YASH SHUKLA", **over}).model_dump()
    return EeeTaxiMisTrip(id="row1", company_name=data["company_name"], route_no=data["route_no"],
                          trip_date=date.fromisoformat(data["date"]), data=data)


def test_mistyped_driver_id_becomes_the_masters_with_its_name():
    master, index = _masters()
    sheet = resolve_crew(_trip(), master, index)
    assert sheet.id_corrected and sheet.driver_known and sheet.cab_known
    assert sheet.trip.driver_id == "EEED/VK/UDH/0604"
    assert sheet.trip.driver_name == "YASH SHUKLA"


def test_a_driver_and_cab_the_masters_do_not_know_stay_as_typed():
    master, index = _masters()
    sheet = resolve_crew(_trip(driver_id="Innova", driver_name="Ramesh", driver_contact="", cab_no="HR55BB1313"), master, index)
    assert not sheet.driver_known and not sheet.cab_known and not sheet.id_corrected
    assert sheet.trip.driver_id == "Innova" and sheet.trip.cab_no == "HR55BB1313"


def test_the_mis_keeps_its_dispatcher_and_an_unknown_crew_but_takes_the_closing_cells():
    master, index = _masters()
    row = _row()
    # The sheet closes the trip with a typo cab, a typo Driver ID of the same driver and its own dispatcher.
    sheet = resolve_crew(_trip(cab_no="HR55BB1313", trip_fare="1300", drop_time="09:00", total_kms="40"), master, index)
    new, changes, taken, kept = _plan([sheet], [row])
    assert not new and taken == {"row1"}
    [(found, fresh)] = changes
    assert found is row
    assert {key: fresh.get(key) for key in ("trip_fare", "drop_time", "total_kms")} == {"trip_fare": "1300", "drop_time": "09:00", "total_kms": "40"}
    assert not {"dispatcher_name", "cab_no", "driver_id", "driver_name", "driver_contact"} & set(fresh)
    assert kept == {"dispatcher_name": 1, "cab_no": 1}


def test_a_known_cab_change_and_a_known_driver_change_are_taken():
    master, index = _masters()
    sheet = resolve_crew(_trip(driver_id="EEED/VK/UDH/600", driver_name="Daleep Singh", driver_contact="9000000002",
                               cab_no="HR55AX9857"), master, index)
    new, changes, taken, kept = _plan([sheet], [_row()])
    [(_, fresh)] = changes
    assert fresh["driver_id"] == "EEED/VK/UDH/0600" and fresh["driver_name"] == "DALEEP SINGH"
    assert fresh["cab_no"] == "HR55AX9857" and "dispatcher_name" not in fresh
    assert kept == {"dispatcher_name": 1}


def test_the_sheets_dispatcher_can_be_asked_for_and_fills_an_empty_cell_anyway():
    master, index = _masters()
    sheet = resolve_crew(_trip(), master, index)
    _, changes, _, kept = _plan([sheet], [_row()], dispatcher_from_sheet=True)
    assert changes[0][1] == {"dispatcher_name": "vinod"} and not kept
    _, changes, _, kept = _plan([sheet], [_row(dispatcher_name="")])
    assert changes[0][1] == {"dispatcher_name": "vinod"} and not kept


def test_a_sheet_row_not_in_the_mis_is_added_as_resolved():
    master, index = _masters()
    sheet = resolve_crew(_trip(guest_name="Someone Else", route_no="R2"), master, index)
    new, changes, taken, kept = _plan([sheet], [_row()])
    assert not changes and not taken and not kept
    assert [trip.driver_id for trip in new] == ["EEED/VK/UDH/0604"]
