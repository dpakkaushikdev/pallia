"""EEE-Taxi -> HR -> Driver Hiring: each driver's supporting documents and the details Truein does not hold.

The driver himself comes from the driver master, which is a copy of Truein (the user, 9 Dec 2026: "a new driver
comes, HR creates its ID in Truein, we fetch the master, driver hiring shows count of drivers whose supporting
documents are missing"). This page keeps, by Truein ID, what AppSheet's Driver Master had besides: the photos of
his documents (``EeeTaxiDriverDoc``) and a few typed details (``EeeTaxiDriverFile``). A driver with a required
document missing is counted, so a driver new in Truein shows at once. Drivers who left keep their file.
"""
from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.models import EeeTaxiDriverDoc as Doc
from app.models import EeeTaxiDriverFile as HiringFile
from app.services.eee_taxi_mis import id_key
from app.utils.clock import utcnow

# (key, name on the page, required, AppSheet's column). The required ones are those AppSheet's form asked of
# every driver; one document a kind, but any number of "additional".
DOCS = (
    ("photo", "Driver photo", True, "Driver Image"),
    ("aadhaar_front", "Aadhaar card, front", True, "Aadhar Card Front Img"),
    ("aadhaar_back", "Aadhaar card, back", False, "Aadhar Card back Img"),
    ("dl_front", "Driving licence, front", True, "Driver License Front Img"),
    ("dl_back", "Driving licence, back", False, "Driver License Back Img"),
    ("pan", "PAN card", True, "PAN CARD Img"),
    ("police", "Police verification", True, "Police Verification"),
    ("bank", "Bank proof", True, "Bank Detail Img"),
    ("signed", "Signed document", True, "Signed Document"),
    ("medical", "Medical proof", False, "Medical Proof"),
    ("address", "Permanent address proof", False, "Permanent Add Proof"),
    ("additional", "Additional documents", False, "Additional Documents"),
)
DOC_KEYS = tuple(key for key, *_ in DOCS)
DOC_NAMES = {key: name for key, name, *_ in DOCS}
REQUIRED = tuple(key for key, _, required, _ in DOCS if required)
SEVERAL = "additional"
MAX_ADDITIONAL = 10
# (key, AppSheet's column) of the typed details.
DETAILS = (("aadhaar_no", "Aadhar Number"), ("dl_issue_date", "Driver Licenese Issue Date"), ("pan_no", ""),
           ("bank_name", "Bank Name"), ("bank_branch", "Bank Branch"), ("account_no", ""), ("ifsc", "IFSC"),
           ("account_holder", "Account Holder Name"), ("emergency_aadhaar", "Emergency Contact Aadhar"),
           ("proposal_date", ""))   # the day the driver was proposed (the user, 24 Dec 2026); AppSheet had none
DETAIL_KEYS = tuple(key for key, _ in DETAILS)
DATE_KEYS = ("dl_issue_date", "proposal_date")   # typed as a date (ISO), the loader reads a date cell for them
# Five boxes of the driver's own row in the master that Truein does not keep for us and HR fills on this form
# (the user, 26 Dec 2026). They are saved on the driver's row, so the master, the MIS and his own app read them.
OURS = ("dl_number", "dl_expiry", "emergency_contact_name", "emergency_contact_number", "emergency_contact_relationship")


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


class DetailsIn(BaseModel):
    """What HR types on a driver's file. Every field may be empty; one that is filled must look right."""
    aadhaar_no: str = Field(default="", max_length=20)
    dl_issue_date: str = Field(default="", max_length=10)
    pan_no: str = Field(default="", max_length=12)
    bank_name: str = Field(default="", max_length=80)
    bank_branch: str = Field(default="", max_length=80)
    account_no: str = Field(default="", max_length=24)
    ifsc: str = Field(default="", max_length=12)
    account_holder: str = Field(default="", max_length=120)
    emergency_aadhaar: str = Field(default="", max_length=20)
    proposal_date: str = Field(default="", max_length=10)

    @field_validator("*", mode="before")
    @classmethod
    def _trimmed(cls, value):
        return " ".join(str(value or "").split())

    @field_validator("aadhaar_no", "emergency_aadhaar")
    @classmethod
    def _aadhaar(cls, value: str) -> str:
        digits = _digits(value)
        if value and (len(digits) != 12 or re.search(r"[^\d\s-]", value)):
            raise ValueError("An Aadhaar number has 12 digits.")
        return digits

    @field_validator("pan_no")
    @classmethod
    def _pan(cls, value: str) -> str:
        value = value.upper().replace(" ", "")
        if value and not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", value):
            raise ValueError("A PAN is 5 letters, 4 digits and a letter, like ABCDE1234F.")
        return value

    @field_validator("ifsc")
    @classmethod
    def _ifsc(cls, value: str) -> str:
        value = value.upper().replace(" ", "")
        if value and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", value):
            raise ValueError("An IFSC is 11 characters, like HDFC0001234.")
        return value

    @field_validator("account_no")
    @classmethod
    def _account(cls, value: str) -> str:
        value = value.replace(" ", "")
        if value and not re.fullmatch(r"\d{6,20}", value):
            raise ValueError("An account number is 6 to 20 digits.")
        return value

    @field_validator(*DATE_KEYS)
    @classmethod
    def _a_day_gone(cls, value: str, info) -> str:
        """A date already past: a licence was issued and a driver was proposed before today."""
        what = "licence issue date" if info.field_name == "dl_issue_date" else "proposal date"
        if not value:
            return ""
        try:
            day = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"The {what} is not a date.") from exc
        if day > date.today():
            raise ValueError(f"The {what} is still to come.")
        return day.isoformat()


class FileIn(DetailsIn):
    """The typed details and, when the page sends them, the five boxes of the driver's own row (``OURS``)."""
    dl_number: str = Field(default="", max_length=60)
    dl_expiry: str = Field(default="", max_length=20)
    emergency_contact_name: str = Field(default="", max_length=120)
    emergency_contact_number: str = Field(default="", max_length=30)
    emergency_contact_relationship: str = Field(default="", max_length=40)


def own_changes(driver, data: FileIn) -> dict:
    """What of ``OURS`` the form changed on the driver's row, tidied. Only a box that was sent and differs is looked
    at, so an old value of another shape never stops the rest of the file being saved. ``ValueError`` in words."""
    changed = {}
    for key in OURS:
        if key not in data.model_fields_set:
            continue
        value = getattr(data, key)
        if key == "dl_number":
            value = re.sub(r"[\s-]+", "", value).upper()
            if len(value) > 40 or (value and not re.fullmatch(r"[A-Z0-9/]{5,40}", value)):
                raise ValueError("A licence number is letters and digits, like DL0420110012345.")
        elif key == "dl_expiry" and value:
            try:
                day = date.fromisoformat(value) if "-" in value[:5] else date(*reversed([int(part) for part in value.split("/")]))
            except (ValueError, TypeError) as exc:
                raise ValueError("The licence expiry is not a date.") from exc
            value = day.strftime("%d/%m/%Y")
        elif key == "emergency_contact_number" and value:
            digits = _digits(value)
            digits = digits[-10:] if len(digits) in (11, 12) and digits[:-10] in ("0", "91") else digits
            if len(digits) != 10 or re.search(r"[^\d\s+-]", value):
                raise ValueError("An emergency number has 10 digits.")
            value = digits
        if value != (getattr(driver, key) or ""):
            changed[key] = value
    return changed


def from_truein(driver) -> dict:
    """An Aadhaar or a PAN that HR typed as the driver's one government ID in Truein, for a file that has none."""
    kind, number = (driver.id_type or "").strip().lower(), re.sub(r"[\s-]+", "", driver.id_number or "").upper()
    if "aadha" in kind and re.fullmatch(r"\d{12}", number):
        return {"aadhaar_no": number}
    if kind == "pan" and re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", number):
        return {"pan_no": number}
    return {}


def details_of(row: HiringFile | None, driver=None) -> dict:
    """The typed details; with ``driver``, an empty Aadhaar or PAN box shows the one Truein holds."""
    details = {key: (getattr(row, key) or "") if row is not None else "" for key in DETAIL_KEYS}
    if driver is not None:
        details.update({key: value for key, value in from_truein(driver).items() if not details[key]})
    return details


def doc_response(doc: Doc) -> dict:
    return {"id": doc.id, "kind": doc.kind, "name": doc.proof_name or DOC_NAMES.get(doc.kind, "Document"),
            "image": (doc.proof_type or "").startswith("image/"), "from_appsheet": bool(doc.source_name),
            "added": doc.created_at.date().isoformat() if doc.created_at else "", "by": doc.created_by or ""}


def photo_ids(db: Session) -> dict[str, str]:
    """Each driver's photo, by the key of his Truein ID: the id of the photo document of his file, for the driver
    master and the trip form to show (``/api/eee-taxi/drivers/photos/{id}``). Only the ids are read, never a
    file, and a photo kept as a PDF has no small picture, so it is left out."""
    found = db.query(Doc.driver_key, Doc.id).filter(Doc.kind == "photo", Doc.proof_type.like("image/%")).all()
    return {key: doc_id for key, doc_id in found}


def missing(kinds: set[str]) -> list[str]:
    """The required documents a driver's file does not have yet, in the page's order."""
    return [key for key in REQUIRED if key not in kinds]


def save_details(db: Session, truein_id: str, data: DetailsIn, editor: str, source: str = "") -> HiringFile:
    key = id_key(truein_id)
    row = db.get(HiringFile, key)
    if row is None:
        row = HiringFile(driver_key=key, truein_id=truein_id)
        db.add(row)
    for name in DETAIL_KEYS:
        setattr(row, name, getattr(data, name))
    row.truein_id, row.updated_by, row.updated_at = truein_id, editor[:120], utcnow()
    row.source = source   # "" once HR has saved it here: the AppSheet loader then leaves the file alone
    return row


def overview(db: Session, drivers: list) -> dict:
    """Every driver of the master with what his file holds: no file is read, only which documents are there."""
    docs: dict[str, list[Doc]] = {}
    for doc in db.query(Doc).order_by(Doc.created_at):
        docs.setdefault(doc.driver_key, []).append(doc)
    typed = {row.driver_key: row for row in db.query(HiringFile)}
    rows = []
    for driver in drivers:
        key = id_key(driver.truein_id)
        if not key:
            continue
        mine = docs.get(key, [])
        details = details_of(typed.get(key), driver)
        # Two columns the user asked for on 24 Dec 2026: the licence number (Truein's) and the proposal date (typed
        # here). Neither is a personal number, so the list may carry them; the other typed details stay off it.
        rows.append({"truein_id": driver.truein_id, "name": driver.name, "mobile": driver.mobile, "status": driver.status or "",
                     "active": driver.status == "Active", "department": driver.department, "branch": driver.branch,
                     "date_of_joining": driver.date_of_joining, "dl_number": driver.dl_number or "",
                     "proposal_date": details["proposal_date"], "docs": [doc_response(doc) for doc in mine],
                     "missing": missing({doc.kind for doc in mine}),
                     "details_filled": sum(1 for value in details.values() if value), "details_total": len(details)})
    rows.sort(key=lambda row: (not row["active"], -len(row["missing"]), row["name"].lower()))
    return {"rows": rows, "docs": [{"key": key, "name": name, "required": required} for key, name, required, _ in DOCS]}
