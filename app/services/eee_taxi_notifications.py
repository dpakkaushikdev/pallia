"""Notes to a driver on his own login (the user, 15 Dec 2026: "he will get notifications when a cash collection
form is filled for him or a debit, credit is created, asset is issued"), and when his salary slip is ready.

One row a note, by the key of the driver's Truein ID, shown on the driver's home with a count of the unseen ones;
opening the list marks them seen. In-app only: no e-mail or SMS (not asked for).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import EeeTaxiNotification as Note
from app.services.eee_taxi_mis import id_key
from app.utils.clock import utcnow

KINDS = {"cash_collection": "Cash collection", "debit": "Debit", "credit": "Credit", "asset": "Kit issued", "salary": "Salary slip",
         "expense": "Expense to approve", "expense_decision": "Expense decided",
         "money_request": "Money asked for", "money_decision": "Money request decided",
         "maint_request": "Cab issue to decide", "maint_decision": "Cab issue decided", "maint_bill": "Maintenance bill",
         "health": "Health warning"}   # the health job's word to the admins (24 Dec 2026)
KEPT = 200   # the notes a driver sees, newest first


def notify(db: Session, driver_id: str | None, kind: str, title: str, text: str = "", ref_id: str = "") -> Note | None:
    """A note to the driver; nothing for an entry with no driver of the master. The caller commits."""
    key = id_key(driver_id or "")
    if not key or kind not in KINDS:
        return None
    note = Note(driver_key=key, driver_id=driver_id, kind=kind, title=title[:160], text=text[:400], ref_id=ref_id or "")
    db.add(note)
    db.flush()
    return note


def response(note: Note) -> dict:
    return {"id": note.id, "kind": note.kind, "what": KINDS.get(note.kind, note.kind), "title": note.title, "text": note.text,
            "ref_id": note.ref_id, "at": note.created_at.isoformat(timespec="minutes") + "Z", "seen": note.seen_at is not None}


def for_driver(db: Session, driver_key: str) -> list[dict]:
    notes = db.query(Note).filter(Note.driver_key == driver_key).order_by(Note.created_at.desc()).limit(KEPT).all()
    return [response(note) for note in notes]


def unseen(db: Session, driver_key: str) -> int:
    return db.query(Note).filter(Note.driver_key == driver_key, Note.seen_at.is_(None)).count()


def mark_seen(db: Session, driver_key: str) -> int:
    """Every unseen note of the driver is seen now. The caller commits."""
    notes = db.query(Note).filter(Note.driver_key == driver_key, Note.seen_at.is_(None)).all()
    for note in notes:
        note.seen_at = utcnow()
    return len(notes)


def month_text(month: str) -> str:   # "2026-11" -> "November 2026"
    from calendar import month_name
    year, number = month.split("-")
    return f"{month_name[int(number)]} {year}"


# -- Notes to office users (18 Dec 2026): the accounts side has an expense to clear, a branch's expense was cleared --
def notify_user(db: Session, user_id: str, kind: str, title: str, text: str = "", ref_id: str = "") -> Note | None:
    """A note to an office user by the id of their account. The caller commits."""
    if not user_id or kind not in KINDS:
        return None
    note = Note(driver_key="", driver_id="", user_id=user_id, kind=kind, title=title[:160], text=text[:400], ref_id=ref_id or "")
    db.add(note)
    db.flush()
    return note


def for_user(db: Session, user_id: str) -> list[dict]:
    found = db.query(Note).filter(Note.user_id == user_id).order_by(Note.created_at.desc()).limit(KEPT).all()
    return [response(note) for note in found]


def unseen_user(db: Session, user_id: str) -> int:
    return db.query(Note).filter(Note.user_id == user_id, Note.seen_at.is_(None)).count()


def mark_seen_user(db: Session, user_id: str) -> int:
    """Every unseen note of the user is seen now. The caller commits."""
    found = db.query(Note).filter(Note.user_id == user_id, Note.seen_at.is_(None)).all()
    for note in found:
        note.seen_at = utcnow()
    return len(found)
