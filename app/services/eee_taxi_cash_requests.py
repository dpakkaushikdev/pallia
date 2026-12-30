"""Money asked for the cash in hand (EEE-Taxi -> Accounts -> Khata book; the user, 28 Dec 2026: "current khata balance
66000, amit asks for 10000 additional and the account approves, makes Account payment, attaches the payment proof and the
khata balance becomes 76000").

Whoever has Add on the Khata book asks, with a reason; the accounts manager is told, sends the money and approves it with
the day and the proof of the payment, and that is one locked "in" line of the khata, the proof on it. Or rejects it with a
reason. One still waiting is withdrawn by whoever asked; the super admin may delete any, and its line goes with it.
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import EeeTaxiCashRequest as Request
from app.models import EeeTaxiKhataEntry as Entry
from app.models import User
from app.services import eee_taxi_approvals as approvals
from app.services import eee_taxi_khata as khata
from app.utils.clock import utcnow

PENDING, PAID, REJECTED = "pending", "paid", "rejected"


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    amount: int = Field(ge=1, le=khata.MAX_AMOUNT)
    reason: str = Field(min_length=3, max_length=200)
    wallet: str = Field(default=khata.CASH, max_length=12)


class PaidIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    paid_on: date
    paid_ref: str = Field(default="", max_length=80)


def _rupees(amount: int) -> str:
    return f"Rs {amount:,}"


def ask(db: Session, data: AskIn, user: User) -> tuple[Request, int]:
    """Money asked for a wallet: the cash in hand (it needs its opening) or the maintenance wallet (30 Dec 2026: "He asks,
    accounts load")."""
    if data.wallet not in khata.WALLETS:
        raise ValueError("Pick the wallet.")
    if data.wallet == khata.CASH and khata.opening_entry(db) is None:
        raise ValueError("The khata has no opening balance yet: the super admin sets it first.")
    asked = Request(amount=data.amount, reason=data.reason, status=PENDING, asked_by=user.email, wallet=data.wallet)
    db.add(asked)
    db.flush()
    where = "" if data.wallet == khata.CASH else f" for the {khata.WALLETS[data.wallet].lower()}"
    told = approvals.tell_approvers(db, user.email, "money_request", f"Money asked for{where}: {_rupees(asked.amount)}",
                                    f"{user.full_name or user.email}: {asked.reason}", asked.id)
    return asked, told


def _waiting(asked: Request) -> None:
    if asked.status != PENDING:
        raise ValueError(f"This request is already {asked.status}.")


def pay(db: Session, asked: Request, data: PaidIn, payer: User) -> Entry:
    """The money sent: the khata's line, to which the caller attaches the proof."""
    approvals.check(db, payer, asked.asked_by, "You asked for this")
    _waiting(asked)
    entry = khata.post_money_in(db, asked, data.paid_on, data.paid_ref, payer.email)
    asked.status, asked.khata_id, asked.decided_by, asked.decided_at = PAID, entry.id, payer.email, utcnow()
    approvals.tell(db, asked.asked_by, payer, "money_decision", f"Money sent: {_rupees(asked.amount)}",
                   f"Paid by {payer.full_name or payer.email} on {data.paid_on:%d %b %Y}. It is in the {khata.WALLETS.get(asked.wallet or "", "cash in hand").lower()}.", asked.id)
    return entry


def reject(db: Session, asked: Request, user: User, note: str) -> None:
    approvals.check(db, user, asked.asked_by, "You asked for this")
    _waiting(asked)
    if not note.strip():
        raise ValueError("Say why it is rejected.")
    asked.status, asked.decision_note, asked.decided_by, asked.decided_at = REJECTED, note.strip(), user.email, utcnow()
    approvals.tell(db, asked.asked_by, user, "money_decision", f"Money refused: {_rupees(asked.amount)}",
                   f"{user.full_name or user.email}: {note.strip()}", asked.id)


def remove(db: Session, asked: Request, user: User) -> list[str]:
    """Withdrawn or deleted. Returns the storage keys of the proof that goes with it."""
    if not approvals.is_super(user):
        if asked.asked_by.lower() != user.email.lower():
            raise PermissionError("Only whoever asked for it, or the super admin, deletes it.")
        if asked.status == PAID:
            raise PermissionError("The money is in the khata: only the super admin deletes it.")
    entry = db.get(Entry, asked.khata_id) if asked.khata_id else None
    stale = [entry.proof_key] if entry is not None and entry.proof_key else []
    if entry is not None:
        db.delete(entry)
    db.delete(asked)
    db.flush()
    return stale


def response(asked: Request) -> dict:
    return {"id": asked.id, "amount": asked.amount, "reason": asked.reason, "status": asked.status, "asked_by": asked.asked_by,
            "asked_at": asked.asked_at.isoformat(timespec="minutes") + "Z", "decided_by": asked.decided_by,
            "decided_at": asked.decided_at.isoformat(timespec="minutes") + "Z" if asked.decided_at else None,
            "decision_note": asked.decision_note, "khata_id": asked.khata_id, "wallet": asked.wallet or "",
            "wallet_name": khata.WALLETS.get(asked.wallet or "", "")}


def listed(db: Session, month: str | None, wallet: str | None = None) -> list[dict]:
    """Those still waiting, whenever they were asked for, then those of the month on show (all of them with no month).
    ``wallet`` keeps to one wallet's; none is every wallet's, as the accounts manager pays them all from one list."""
    rows = db.query(Request)
    if wallet is not None:
        rows = rows.filter(Request.wallet == wallet)
    if month:
        first = date(int(month[:4]), int(month[5:]), 1)
        after = date(first.year + first.month // 12, first.month % 12 + 1, 1)
        rows = rows.filter(or_(Request.status == PENDING, (Request.asked_at >= first) & (Request.asked_at < after)))
    return [response(row) for row in sorted(rows.order_by(Request.asked_at.desc()).limit(200), key=lambda row: row.status != PENDING)]
