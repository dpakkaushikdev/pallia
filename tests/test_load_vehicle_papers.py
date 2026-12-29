"""The vehicle master from the FITNESS & INSURANCE REPORT (scripts/load_vehicle_papers.py, 29 Dec 2026)."""
import datetime

import openpyxl

from app.database import SessionLocal, init_db
from app.models import EeeTaxiVehicle, EeeTaxiVehicleMaster
from app.services.eee_taxi_vehicles import get_vehicle_rows
from scripts import load_vehicle_papers as loader
from tests.conftest import seed_vehicles


def _book(path):
    book = openpyxl.Workbook()
    ins = book.active
    ins.title = "INSURANCE FITNESS"
    ins.append(["Sl no.", "Vehicle no.", "Make", "Regn Date", "Chassis no.", "Engn no.", "Fitness Exp", "Insurance Exp",
                "Insurance Provider", "Policy Number"])
    ins.append([1, "HR55BA1313", "TIGOR- XR", datetime.datetime(2023, 1, 17), "MAT1", "CN2590154",
                datetime.datetime(2027, 3, 2), "22-08-2027", "The Oriental Insurance Company Limited", "261295/31/2026/503"])
    ins.append([2, "DL52GD3006", "TIGOR- XR.EV", datetime.datetime(2023, 5, 3), "MAT2", "ENG2", "14/02/2027", None, "Acko", "P-2"])
    ins["G2"].number_format = "mm/dd/yyyy"     # typed 03/02/2027 into a US Excel: stored as 2 March
    ins["D2"].number_format = "mm-dd-yy"       # day 17: cannot be a flipped dd/mm
    ins["D3"].number_format = "d mmm yyyy"     # shown day first: as it is
    tax = book.create_sheet("VEHICLE TAX")
    tax.append(["Sl no.", "Vehicle no.", "Make", "Regn Date", "Chassis no.", "Engn no.", "TAX Exp", None, None])
    tax.append([1, "HR55BA1313", "", "", "", "", "31/12/2026", "31/12/2027", "OK"])
    tax.append([2, "DL52GD3006", "", "", "", "", "31/03/2027", None, None])
    book.save(path)


def test_the_workbook_updates_the_master_reading_every_date_day_first(tmp_path, capsys):
    init_db()
    with SessionLocal() as db:
        for model in (EeeTaxiVehicle, EeeTaxiVehicleMaster):
            db.query(model).delete()
        seed_vehicles(db, [{"vehicle_no": "HR55BA1313", "make": "TIGOR-EV", "engine_no": "CN25090154", "insurance_expiry": "08/12/2026"},
                           {"vehicle_no": "DL52GD3006", "make": "TIGOR-EV", "insurance_expiry": "03/02/2027"},
                           {"vehicle_no": "HR55ZZ0001", "make": "CITREON -EC3"}])
        db.commit()
    path = tmp_path / "report.xlsx"
    _book(path)
    loader.main([str(path)])
    with SessionLocal() as db:
        assert get_vehicle_rows(db)[0].make == "TIGOR-EV"              # a check writes nothing
    loader.main([str(path), "--write"])
    with SessionLocal() as db:
        rows = {row.vehicle_no: row for row in get_vehicle_rows(db)}
    one, two = rows["HR55BA1313"], rows["DL52GD3006"]
    assert (one.make, one.registration_date, one.fitness_expiry, one.insurance_expiry) == ("TIGOR- XR", "17/01/2023", "03/02/2027", "22/08/2027")
    assert two.make == "TIGOR- XR.EV"                                   # the Tigors split as the sheet has them
    assert one.engine_no == "CN25090154"                                # kept, at the user's word
    assert (one.insurance_provider, one.insurance_policy, one.tax_expiry) == ("The Oriental Insurance Company Limited", "261295/31/2026/503", "31/12/2026")
    assert (two.registration_date, two.fitness_expiry, two.insurance_expiry, two.tax_expiry) == ("03/05/2023", "14/02/2027", "03/02/2027", "31/03/2027")
    assert rows["HR55ZZ0001"].make == "CITREON -EC3"                   # a cab the workbook does not name is left alone
    assert "in the master only: ['HR55ZZ0001']" in capsys.readouterr().out
