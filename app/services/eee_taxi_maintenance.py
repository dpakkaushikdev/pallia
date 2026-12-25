"""Maintenance: issues and job cards (EEE-Taxi -> Maintenance -> Job cards; the user, 21 Dec 2026).

What AppSheet's Job Card sheet held (405 cards since Sep 2025, 394 at outside workshops, the driver's complaint
on nearly every one, the driver's name on none, start and end the same tap, the vendor bill never typed) becomes:

- an **issue** (``MaintRequest``): a driver files it from his app, a dispatcher or anyone of the office from the
  page -- the cab, the complaint, a category, photos, the odometer the trackers hold. It waits for the
  maintenance manager (the user: "Maintenance Manager Chandra Mandal is the incharge, he will approve or
  decline the request"), who is whoever has **Edit on Maintenance, Job cards**; approving opens a job card,
  declining needs a reason, and whoever filed it is told either way.
- a **job card** (``JobCard``): the work order with a life -- Open, At workshop, Ready, Closed -- with the
  odometer when it opened, in-house or at a workshop of the master, the parts and labour as lines, the
  vendor bill on the card (number, date, amount, paid or under warranty, the copy), and days off road from
  open to close. The maintenance team may also open one straight away, without an issue first.
- the **workshops** and the **categories**, each a master kept on the page, so nothing is a list in code.

Nothing here reads the spares stock yet: a part comes as a line with its amount (the stock is the next step).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import (EeeTaxiJobCard as JobCard, EeeTaxiJobCardLine as Line, EeeTaxiMaintFile as File, EeeTaxiMaintRequest as Request,
                        EeeTaxiMaintSettings as Settings, EeeTaxiWorkshop as Workshop, User)
from app.services import eee_rights
from app.services import eee_taxi_notifications as notes
from app.services.eee_taxi_driver_sync import IST_OFFSET
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key, of_driver
from app.services.eee_user_groups import rights_for
from app.utils.clock import utcnow

PAGE = "maint.jobs"
PENDING, APPROVED, DECLINED = "pending", "approved", "declined"
OPEN, WORKSHOP, READY, CLOSED = "open", "workshop", "ready", "closed"
JOB_STATUSES = (OPEN, WORKSHOP, READY, CLOSED)
STATUS_LABELS = {OPEN: "Open", WORKSHOP: "At workshop", READY: "Ready", CLOSED: "Closed"}
IN_HOUSE, OUTSIDE = "In-House", "Outside"
TYPES = (IN_HOUSE, OUTSIDE)
LINE_KINDS = ("part", "labour", "other")
BILL_STANDING = ("", "paid", "warranty")
VERDICTS = ("", "good", "bad")
MAX_LINES = 60
MAX_AMOUNT = Decimal("10000000")
# AppSheet's five kinds of work and the workshops its cards named, as a start; both are masters on the page.
SEED_CATEGORIES = ["Running Repair", "Scheduled Service", "Accident Incident", "Breakdown", "Charging Issue", "Other"]
SEED_WORKSHOPS = ["Triumph auto", "E - Next Mobility", "Nawab motors", "Sab motors Delhi", "Sab motors okhla", "Auto vikas motinagar",
                  "Jain Tyre Gurgaon"]


def _one_line(value) -> str:
    return " ".join(str(value or "").split())


def _plate(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def ist_day(when: datetime | None = None) -> date:
    return ((when or utcnow()) + IST_OFFSET).date()


# ---- the two masters ----

def settings_row(db: Session) -> Settings:
    row = db.get(Settings, 1)
    if row is None:
        row = Settings(id=1, categories=list(SEED_CATEGORIES))
        db.add(row)
        db.flush()
    return row


def categories(db: Session) -> list[str]:
    return list(settings_row(db).categories or [])


def save_categories(db: Session, names: list, who: str) -> list[str]:
    tidy, seen = [], set()
    for name in names or []:
        text = _one_line(name)[:60]
        if text and text.lower() not in seen:
            seen.add(text.lower())
            tidy.append(text)
    if not tidy:
        raise ValueError("Keep at least one category.")
    if len(tidy) > 40:
        raise ValueError("That is more than 40 categories.")
    row = settings_row(db)
    row.categories, row.updated_by, row.updated_at = tidy, who, utcnow()
    db.flush()
    return tidy


def seed_workshops(db: Session) -> int:
    if db.query(func.count(Workshop.id)).scalar():
        return 0
    for order, name in enumerate(SEED_WORKSHOPS):
        db.add(Workshop(name=name, order=order, updated_by="seed from AppSheet", updated_at=utcnow()))
    db.flush()
    return len(SEED_WORKSHOPS)


def workshops(db: Session) -> list[Workshop]:
    return db.query(Workshop).order_by(Workshop.order, Workshop.name).all()


def workshop_response(row: Workshop) -> dict:
    return {"id": row.id, "name": row.name, "phone": row.phone, "address": row.address, "note": row.note, "active": row.active}


def save_workshops(db: Session, items: list[dict], who: str) -> list[Workshop]:
    """The whole list, as the page keeps it; one left out is removed unless a job card names it."""
    seen: set[str] = set()
    cleaned = []
    for order, item in enumerate(items or []):
        name = _one_line(item.get("name"))[:80]
        if not name:
            raise ValueError("A workshop needs a name.")
        if name.lower() in seen:
            raise ValueError(f"{name} is listed twice.")
        seen.add(name.lower())
        cleaned.append({"id": str(item.get("id") or ""), "name": name, "phone": _one_line(item.get("phone"))[:20],
                        "address": _one_line(item.get("address"))[:200], "note": _one_line(item.get("note"))[:200],
                        "active": bool(item.get("active", True)), "order": order})
    existing = {row.id: row for row in workshops(db)}
    kept = []
    for item in cleaned:
        row = existing.pop(item["id"], None) if item["id"] else None
        if row is None:
            row = Workshop(name=item["name"])
            db.add(row)
        for key in ("name", "phone", "address", "note", "active", "order"):
            setattr(row, key, item[key])
        row.updated_by, row.updated_at = who, utcnow()
        kept.append(row)
    for gone in existing.values():
        if db.query(func.count(JobCard.id)).filter(JobCard.workshop_id == gone.id).scalar():
            raise ValueError(f"{gone.name} is on a job card: switch it off instead of deleting it.")
        db.delete(gone)
    db.flush()
    return kept


# ---- the issue, as filed ----

class RequestIn(BaseModel):
    vehicle_no: str = Field(max_length=20)
    category: str = Field(default="", max_length=60)
    complaint: str = Field(max_length=1000)
    driver_id: str = Field(default="", max_length=40)
    odometer: int | None = Field(default=None, ge=0, le=5_000_000)


def _odometer_of(db: Session, plate: str) -> int | None:
    """What the trackers hold for the cab, if anything (the fleet store, filled by Intellicar)."""
    try:
        from app.models import EeeTaxiVehicleState
        row = db.query(EeeTaxiVehicleState).filter(EeeTaxiVehicleState.vehicle_no == plate).first()
        return int(row.odometer) if row is not None and row.odometer is not None else None
    except Exception:   # the fleet store is a convenience here, never a reason to refuse an issue
        return None


def file_request(db: Session, data: RequestIn, plates: set[str], drivers: dict[str, DriverRow], by: User,
                 driver: DriverRow | None = None) -> Request:
    """A driver (his own cab or the one he names) or anyone of the office files an issue. It waits for the
    maintenance manager."""
    plate = _plate(data.vehicle_no)
    if plate not in plates:
        raise ValueError("That cab is not in the vehicle master.")
    complaint = _one_line(data.complaint)
    if len(complaint) < 3:
        raise ValueError("Say what is wrong with the cab.")
    category = _one_line(data.category)
    if category and category not in categories(db):
        raise ValueError("Pick a category from the list.")
    if driver is None and data.driver_id:
        driver = drivers.get(id_key(data.driver_id))
        if driver is None:
            raise ValueError("That driver is not in the driver master.")
    row = Request(vehicle_no=plate, category=category, complaint=complaint[:1000],
                  driver_id=driver.truein_id if driver else None, driver_name=driver.name if driver else "",
                  odometer=data.odometer if data.odometer is not None else _odometer_of(db, plate),
                  raised_by=by.email, raised_user_id=by.id, status=PENDING)
    db.add(row)
    db.flush()
    return row


def approvers(db: Session) -> list[User]:
    """The maintenance side: every active office account with Edit on Maintenance, Job cards."""
    found = []
    for user in db.query(User).filter(User.is_active.is_(True)).all():
        if user.driver_id:
            continue
        if eee_rights.allowed(rights_for(db, user), (PAGE,), eee_rights.EDIT):
            found.append(user)
    return found


def announce(db: Session, request: Request) -> int:
    """Tells the maintenance side an issue is waiting. Returns how many were told."""
    told = 0
    for user in approvers(db):
        if user.id == request.raised_user_id:
            continue
        notes.notify_user(db, user.id, "maint_request", f"Cab issue to decide: {request.vehicle_no}",
                          f"{request.category or 'Issue'}: {request.complaint[:140]}"
                          + (f" (driver {request.driver_name})" if request.driver_name else "") + f". Filed by {request.raised_by}.",
                          request.id)
        told += 1
    return told


def _tell_filer(db: Session, request: Request, title: str, text: str) -> None:
    """Whoever filed it: the driver on his own home when he did, else the office account."""
    if request.driver_id and db.query(User).filter(User.driver_id == request.driver_id, User.id == request.raised_user_id).first():
        notes.notify(db, request.driver_id, "maint_decision", title, text, request.id)
        return
    if request.raised_user_id:
        notes.notify_user(db, request.raised_user_id, "maint_decision", title, text, request.id)


def _next_number(db: Session, when: datetime) -> str:
    year = ist_day(when).year
    last = (db.query(JobCard.number).filter(JobCard.number.like(f"JC-{year}-%")).order_by(JobCard.number.desc()).first())
    count = int(last[0].rsplit("-", 1)[1]) + 1 if last and last[0] else 1
    return f"JC-{year}-{count:04d}"


def approve(db: Session, request: Request, by: User, note: str = "") -> JobCard:
    """An issue becomes an open job card; the filer is told."""
    if request.status != PENDING:
        raise ValueError("That issue was decided already.")
    now = utcnow()
    card = JobCard(number=_next_number(db, now), vehicle_no=request.vehicle_no, driver_id=request.driver_id,
                   driver_name=request.driver_name or "", category=request.category, complaint=request.complaint,
                   odometer=request.odometer, type=OUTSIDE, status=OPEN, opened_at=now, request_id=request.id,
                   created_by=by.email, updated_by=by.email, updated_at=now)
    db.add(card)
    db.flush()
    request.status, request.decided_by, request.decided_at, request.decision_note, request.job_card_id = APPROVED, by.email, now, _one_line(note)[:300], card.id
    for photo in db.query(File).filter(File.ref_kind == "request", File.ref_id == request.id).all():
        photo.job_card_id = card.id      # the issue's photos are the card's too
    db.flush()
    _tell_filer(db, request, f"Issue on {request.vehicle_no} taken up: job card {card.number}",
                f"{request.complaint[:120]}" + (f". {note}" if note else ""))
    return card


def decline(db: Session, request: Request, by: User, reason: str) -> Request:
    if request.status != PENDING:
        raise ValueError("That issue was decided already.")
    reason = _one_line(reason)
    if len(reason) < 3:
        raise ValueError("Say why it is declined: whoever filed it reads this.")
    request.status, request.decided_by, request.decided_at, request.decision_note = DECLINED, by.email, utcnow(), reason[:300]
    db.flush()
    _tell_filer(db, request, f"Issue on {request.vehicle_no} declined", reason)
    return request


# ---- the job card ----

class LineIn(BaseModel):
    kind: str = Field(default="part", max_length=10)
    description: str = Field(max_length=200)
    quantity: Decimal = Field(default=Decimal("1"), ge=0, le=100000)
    amount: Decimal = Field(default=Decimal("0"), ge=0)


class JobIn(BaseModel):
    vehicle_no: str = Field(max_length=20)
    category: str = Field(default="", max_length=60)
    complaint: str = Field(default="", max_length=1000)
    driver_id: str = Field(default="", max_length=40)
    odometer: int | None = Field(default=None, ge=0, le=5_000_000)
    type: str = Field(default=OUTSIDE, max_length=10)
    workshop_id: str = Field(default="", max_length=32)
    remarks: str = Field(default="", max_length=1000)


class BillIn(BaseModel):
    bill_no: str = Field(default="", max_length=60)
    bill_date: date | None = None
    bill_amount: Decimal = Field(default=Decimal("0"), ge=0)
    gst: bool = False
    standing: str = Field(default="", max_length=10)    # "", "paid", "warranty"


def _check_job(db: Session, data: JobIn, plates: set[str], drivers: dict[str, DriverRow]) -> dict:
    plate = _plate(data.vehicle_no)
    if plate not in plates:
        raise ValueError("That cab is not in the vehicle master.")
    if data.type not in TYPES:
        raise ValueError("The work is In-House or Outside.")
    category = _one_line(data.category)
    if category and category not in categories(db):
        raise ValueError("Pick a category from the list.")
    workshop = db.get(Workshop, data.workshop_id) if data.workshop_id else None
    if data.workshop_id and workshop is None:
        raise ValueError("Pick a workshop from the list.")
    driver = drivers.get(id_key(data.driver_id)) if data.driver_id else None
    if data.driver_id and driver is None:
        raise ValueError("That driver is not in the driver master.")
    return {"vehicle_no": plate, "category": category, "complaint": _one_line(data.complaint)[:1000],
            "driver_id": driver.truein_id if driver else None, "driver_name": driver.name if driver else "",
            "odometer": data.odometer, "type": data.type, "workshop_id": workshop.id if workshop else None,
            "workshop_name": workshop.name if workshop else "", "remarks": _one_line(data.remarks)[:1000]}


def open_job(db: Session, data: JobIn, plates: set[str], drivers: dict[str, DriverRow], by: User) -> JobCard:
    """The maintenance team opens a card straight away, without an issue first."""
    found = _check_job(db, data, plates, drivers)
    if not found["complaint"]:
        raise ValueError("Say what the card is for.")
    now = utcnow()
    if found["odometer"] is None:
        found["odometer"] = _odometer_of(db, found["vehicle_no"])
    card = JobCard(number=_next_number(db, now), status=OPEN, opened_at=now, created_by=by.email, updated_by=by.email, updated_at=now,
                   **found)
    db.add(card)
    db.flush()
    return card


def update_job(db: Session, card: JobCard, data: JobIn, plates: set[str], drivers: dict[str, DriverRow], by: User) -> JobCard:
    if card.status == CLOSED:
        raise ValueError("The card is closed. Reopen it to change it.")
    found = _check_job(db, data, plates, drivers)
    for key, value in found.items():
        setattr(card, key, value)
    card.updated_by, card.updated_at = by.email, utcnow()
    db.flush()
    return card


def set_status(db: Session, card: JobCard, status: str, by: User, verdict: str = "", note: str = "") -> JobCard:
    """Open, At workshop, Ready, Closed -- forward or back, with the times kept. Closing takes a verdict on
    the work (good or bad, as AppSheet's GOOD/BAD) and stamps the end, which is the days off road."""
    if status not in JOB_STATUSES:
        raise ValueError("That is not a standing a job card has.")
    now = utcnow()
    if status == CLOSED:
        if verdict not in VERDICTS:
            raise ValueError("The verdict is good or bad.")
        card.closed_at, card.closed_by, card.verdict = now, by.email, verdict
    elif card.status == CLOSED:
        card.closed_at, card.closed_by, card.verdict = None, None, ""     # reopened
    if status == WORKSHOP and card.at_workshop_at is None:
        card.at_workshop_at = now
    if status == READY and card.ready_at is None:
        card.ready_at = now
    card.status = status
    if note:
        card.remarks = (card.remarks + "\n" if card.remarks else "") + f"{ist_day(now):%d %b}: {_one_line(note)[:300]}"
    card.updated_by, card.updated_at = by.email, now
    db.flush()
    return card


def put_lines(db: Session, card: JobCard, lines: list[LineIn], by: User) -> JobCard:
    """The parts, labour and other charges of the card, replaced as a whole; the total follows."""
    if card.status == CLOSED:
        raise ValueError("The card is closed. Reopen it to change its lines.")
    if len(lines) > MAX_LINES:
        raise ValueError(f"A card has up to {MAX_LINES} lines.")
    cleaned = []
    for line in lines:
        text = _one_line(line.description)
        if not text:
            continue
        if line.kind not in LINE_KINDS:
            raise ValueError(f"{text}: a line is a part, labour or other.")
        if line.amount > MAX_AMOUNT:
            raise ValueError(f"{text}: that amount cannot be right.")
        cleaned.append((line.kind, text[:200], line.quantity, line.amount.quantize(Decimal("0.01"))))
    for old in db.query(Line).filter(Line.job_card_id == card.id).all():
        db.delete(old)
    db.flush()
    for order, (kind, text, qty, amount) in enumerate(cleaned):
        db.add(Line(job_card_id=card.id, kind=kind, description=text, quantity=qty, amount=amount, order=order))
    card.cost_total = sum((amount for _, _, _, amount in cleaned), Decimal("0"))
    card.updated_by, card.updated_at = by.email, utcnow()
    db.flush()
    return card


def set_bill(db: Session, card: JobCard, data: BillIn, by: User) -> JobCard:
    """The vendor's bill as the card carries it; the copy is kept by the caller on the card's proof fields."""
    if data.standing not in BILL_STANDING:
        raise ValueError("A bill is paid or under warranty.")
    if data.bill_amount > MAX_AMOUNT:
        raise ValueError("That bill amount cannot be right.")
    card.bill_no, card.bill_date, card.bill_amount = _one_line(data.bill_no)[:60], data.bill_date, data.bill_amount.quantize(Decimal("0.01"))
    card.bill_gst, card.bill_standing = data.gst, data.standing
    card.updated_by, card.updated_at = by.email, utcnow()
    db.flush()
    return card


# ---- what the page reads ----

def _iso(when: datetime | None) -> str | None:
    return when.isoformat(timespec="seconds") + "Z" if when else None


def file_response(row: File) -> dict:
    return {"id": row.id, "name": row.proof_name, "type": row.proof_type, "ref_kind": row.ref_kind, "ref_id": row.ref_id,
            "job_card_id": row.job_card_id, "at": _iso(row.created_at)}


def request_response(row: Request, files: list[File] | None = None) -> dict:
    return {"id": row.id, "vehicle_no": row.vehicle_no, "category": row.category, "complaint": row.complaint,
            "driver_id": row.driver_id, "driver_name": row.driver_name, "odometer": row.odometer,
            "raised_by": row.raised_by, "status": row.status, "decided_by": row.decided_by, "decided_at": _iso(row.decided_at),
            "decision_note": row.decision_note, "job_card_id": row.job_card_id, "created_at": _iso(row.created_at),
            "photos": [file_response(one) for one in (files or [])]}


def line_response(row: Line) -> dict:
    return {"id": row.id, "kind": row.kind, "description": row.description, "quantity": float(row.quantity), "amount": float(row.amount)}


def days_off_road(card: JobCard, now: datetime | None = None) -> float:
    end = card.closed_at or (now or utcnow())
    return round(max(0.0, (end - card.opened_at).total_seconds() / 86400), 1)


def job_response(card: JobCard, lines: list[Line] | None = None, files: list[File] | None = None, spares: dict | None = None) -> dict:
    return {"id": card.id, "number": card.number, "vehicle_no": card.vehicle_no, "driver_id": card.driver_id, "driver_name": card.driver_name,
            "category": card.category, "complaint": card.complaint, "odometer": card.odometer, "type": card.type,
            "workshop_id": card.workshop_id, "workshop_name": card.workshop_name, "status": card.status,
            "status_label": STATUS_LABELS.get(card.status, card.status), "opened_at": _iso(card.opened_at),
            "at_workshop_at": _iso(card.at_workshop_at), "ready_at": _iso(card.ready_at), "closed_at": _iso(card.closed_at),
            "closed_by": card.closed_by, "verdict": card.verdict, "days_off_road": days_off_road(card), "remarks": card.remarks,
            "bill_no": card.bill_no, "bill_date": card.bill_date.isoformat() if card.bill_date else None,
            "bill_amount": float(card.bill_amount or 0), "bill_gst": card.bill_gst, "bill_standing": card.bill_standing,
            "has_bill_copy": bool(card.proof_key or card.proof_name), "cost_total": float(card.cost_total or 0),
            "request_id": card.request_id, "created_by": card.created_by, "updated_by": card.updated_by, "updated_at": _iso(card.updated_at),
            "spares_total": round((spares or {}).get("total", 0.0), 2), "spares": (spares or {}).get("lines", []),
            "total_cost": round(float(card.cost_total or 0) + (spares or {}).get("total", 0.0), 2),
            "lines": [line_response(one) for one in (lines or [])], "photos": [file_response(one) for one in (files or [])]}


def files_of(db: Session, kind: str, ids: list[str]) -> dict[str, list[File]]:
    found: dict[str, list[File]] = {}
    if not ids:
        return found
    for row in db.query(File).filter(File.ref_kind == kind, File.ref_id.in_(ids)).order_by(File.created_at).all():
        found.setdefault(row.ref_id, []).append(row)
    return found


def whose(model, driver: str = "", cab: str = "") -> list:
    """The filter for one driver's or one cab's issues or job cards; none for everybody's."""
    return ([of_driver(model.driver_id, driver)] if driver else []) + ([model.vehicle_no == _plate(cab)] if cab else [])


def page(db: Session, start: date | None, end: date | None, driver: str = "", cab: str = "") -> dict:
    """The issues still to decide (whenever filed) and those decided in the period; the job cards opened in the
    period and every one not yet closed, so an open card never vanishes off the end of a month. No period is every day."""
    asked, opened = [], []
    if start and end:
        from_at, to_at = datetime.combine(start, datetime.min.time()) - IST_OFFSET, datetime.combine(end + timedelta(days=1), datetime.min.time()) - IST_OFFSET
        asked = [(Request.status == PENDING) | ((Request.created_at >= from_at) & (Request.created_at < to_at))]
        opened = [(JobCard.status != CLOSED) | ((JobCard.opened_at >= from_at) & (JobCard.opened_at < to_at))]
    requests = db.query(Request).filter(*asked, *whose(Request, driver, cab)).order_by(Request.created_at.desc()).all()
    cards = db.query(JobCard).filter(*opened, *whose(JobCard, driver, cab)).order_by(JobCard.opened_at.desc()).all()
    lines: dict[str, list[Line]] = {}
    if cards:
        for row in db.query(Line).filter(Line.job_card_id.in_([card.id for card in cards])).order_by(Line.order).all():
            lines.setdefault(row.job_card_id, []).append(row)
    request_files = files_of(db, "request", [row.id for row in requests])
    job_files: dict[str, list[File]] = {}
    for row in db.query(File).filter(File.job_card_id.in_([card.id for card in cards])).order_by(File.created_at).all() if cards else []:
        job_files.setdefault(row.job_card_id, []).append(row)
    from app.services.eee_taxi_spares import spares_of_cards
    drawn = spares_of_cards(db, [card.id for card in cards])
    return {"from": start.isoformat() if start else "", "to": end.isoformat() if end else "",
            "requests": [request_response(row, request_files.get(row.id)) for row in requests],
            "jobs": [job_response(card, lines.get(card.id), job_files.get(card.id), drawn.get(card.id)) for card in cards],
            "workshops": [workshop_response(row) for row in workshops(db)], "categories": categories(db),
            "statuses": [[key, STATUS_LABELS[key]] for key in JOB_STATUSES], "types": list(TYPES)}


def own_requests(db: Session, driver: DriverRow) -> list[dict]:
    """A driver's own issues, newest first, with how each was decided."""
    rows = (db.query(Request).filter(Request.driver_id == driver.truein_id).order_by(Request.created_at.desc()).limit(100).all())
    files = files_of(db, "request", [row.id for row in rows])
    cards = {card.id: card for card in db.query(JobCard).filter(JobCard.id.in_({row.job_card_id for row in rows if row.job_card_id}))}
    out = []
    for row in rows:
        shown = request_response(row, files.get(row.id))
        if row.job_card_id:
            card = cards.get(row.job_card_id)
            shown["job"] = {"number": card.number, "status": card.status, "status_label": STATUS_LABELS.get(card.status, card.status),
                            "workshop_name": card.workshop_name, "closed_at": _iso(card.closed_at)} if card else None
        out.append(shown)
    return out
