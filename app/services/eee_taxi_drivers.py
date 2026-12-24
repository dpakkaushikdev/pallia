"""EEE-Taxi driver master: name, Truein ID, contact and work details.

Aadhaar, bank and document-image fields from the fleet export are deliberately
not stored.
"""
from __future__ import annotations

import re
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.models import EeeTaxiDriverMaster
from app.services.masters_cache import parsed_once
from app.utils.clock import utcnow

# Inactive and Deactive mean the same, so only two statuses are kept.
DRIVER_STATUSES = {"active": "Active", "deactive": "Deactive", "inactive": "Deactive"}


PART_TIME_SHARE_DEFAULT = 35   # per cent of the Trip Fare, unless the driver master says otherwise


class DriverRow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    driver_id: str = Field(default="", max_length=40)
    name: str = Field(min_length=1, max_length=120)
    truein_id: str = Field(default="", max_length=40)
    mobile: str = Field(default="", max_length=20)
    alternate_mobile: str = Field(default="", max_length=20)
    father_name: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=254)
    status: str = Field(default="", max_length=40)
    availability: str = Field(default="", max_length=40)
    branch: str = Field(default="", max_length=80)
    department: str = Field(default="", max_length=80)
    date_of_joining: str = Field(default="", max_length=20)
    # Copied from Truein for the HR salary sheet: "M"/"F", and the shift the driver is on ("ETS MORNING 8AM").
    gender: str = Field(default="", max_length=10)
    shift: str = Field(default="", max_length=80)
    dl_number: str = Field(default="", max_length=40)
    dl_expiry: str = Field(default="", max_length=20)
    emergency_contact_name: str = Field(default="", max_length=120)
    emergency_contact_number: str = Field(default="", max_length=20)
    emergency_contact_relationship: str = Field(default="", max_length=40)
    # Copied from Truein as well (the user, 15 Dec 2026: "show all that you pulled from Truein"): on the Driver
    # master's table (designation) and its details pop-up (the rest).
    designation: str = Field(default="", max_length=80)
    date_of_birth: str = Field(default="", max_length=20)
    blood_group: str = Field(default="", max_length=10)
    marital_status: str = Field(default="", max_length=20)
    qualification: str = Field(default="", max_length=80)
    category: str = Field(default="", max_length=80)          # Truein's hours category ("12 hours", "Other")
    staff_type: str = Field(default="", max_length=40)        # Contract or Permanent
    contractor: str = Field(default="", max_length=120)
    deactive_reason: str = Field(default="", max_length=120)
    last_working_day: str = Field(default="", max_length=20)
    id_type: str = Field(default="", max_length=40)           # the one ID Truein keeps: driving licence, aadhaar, pan
    id_number: str = Field(default="", max_length=40)         # that ID when it is not the licence (the licence is dl_number)
    truein_photo: str = Field(default="", max_length=300)     # Truein's own photo link, shown in the details only

    # Kept in the web app: the per cent of the MIS Trip Fare a Part Time driver is paid (the user, 4 Dec 2026).
    part_time_share: int = Field(default=PART_TIME_SHARE_DEFAULT, ge=1, le=100)

    # Kept in the web app: the rent a month of a driver living in the driver room, 0 for one who does not (the
    # user, 7 Dec 2026). The salary sheet takes it for the days present.
    room_charge: int = Field(default=0, ge=0, le=100_000)

    # Kept in the web app: the name the driver has on Uber when it is not his name here (the user, 9 Dec 2026:
    # Uber's "Manoj Singh" is Mantu Singh). An Uber line with that name is his.
    uber_name: str = Field(default="", max_length=120)

    @field_validator("room_charge", mode="before")
    @classmethod
    def charge_or_none(cls, value):
        if value in (None, ""):
            return 0
        text = str(value).replace(",", "").strip()
        return re.sub(r"^(rs\.?|₹)\s*", "", text, flags=re.IGNORECASE) or 0

    @field_validator("part_time_share", mode="before")
    @classmethod
    def share_or_default(cls, value):
        return PART_TIME_SHARE_DEFAULT if value in (None, "") else str(value).strip().rstrip("%").strip()

    @field_validator("status")
    @classmethod
    def one_of_two_statuses(cls, value: str) -> str:
        if not value:
            return ""
        if value.lower() not in DRIVER_STATUSES:
            raise ValueError("Status must be Active or Deactive.")
        return DRIVER_STATUSES[value.lower()]


class DriverRows(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[DriverRow] = Field(max_length=5000)

    @model_validator(mode="after")
    def unique_ids(self):
        seen = set()
        for row in self.rows:
            if not row.driver_id:
                row.driver_id = uuid4().hex[:8]
            if row.driver_id in seen:
                raise ValueError(f"Driver ID {row.driver_id} appears more than once.")
            seen.add(row.driver_id)
        return self


def get_driver_rows(db: Session) -> list[DriverRow]:
    return parsed_once(db, EeeTaxiDriverMaster, lambda stored: DriverRows(rows=stored.rows).rows if stored.rows else []) or []


def save_driver_rows(db: Session, rows: list[DriverRow], editor: str) -> None:
    stored = db.get(EeeTaxiDriverMaster, 1)
    if stored is None:
        stored = EeeTaxiDriverMaster(id=1)
        db.add(stored)
    stored.rows = [row.model_dump() for row in rows]
    stored.updated_by = editor
    stored.updated_at = utcnow()
    db.commit()
