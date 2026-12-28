"""Who approves money on EEE-Taxi's accounts (the user, 28 Dec 2026: "only super admin can edit this that is me ...
account@pallia is the account manager he should see account").

* **The super admin** (``users.is_super``, one account) alone changes the cash in hand by hand and corrects what is kept.
* **The accounts manager** is whoever has the tick "Approve and pay" (page ``accounts.approve``): approves or rejects an
  expense, pays from the account and sends the money asked for.
* Another admin has neither by being an admin. Nobody approves what they entered or asked for themselves.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import User, UserRole
from app.services import eee_rights
from app.services import eee_taxi_notifications as notes
from app.services.eee_user_groups import rights_for

APPROVE = ("accounts.approve",)


def is_super(user: User) -> bool:
    return user.role == UserRole.ADMIN and bool(user.is_super)


def may_approve(db: Session, user: User) -> bool:
    return is_super(user) or (user.role != UserRole.ADMIN and not user.driver_id
                              and eee_rights.allowed(rights_for(db, user), APPROVE, eee_rights.EDIT))


def check(db: Session, user: User, asked_by: str, what: str) -> None:
    """Refuses whoever may not decide this one."""
    if not may_approve(db, user):
        raise PermissionError("Only the accounts manager approves and pays.")
    if asked_by.lower() == user.email.lower():
        raise ValueError(f"{what} yourself: somebody else approves it.")


def tell_approvers(db: Session, but: str, kind: str, title: str, text: str, ref_id: str) -> int:
    """A note to the accounts manager; to the super admin only while there is no manager. Returns how many were told."""
    able = [user for user in db.query(User).filter(User.is_active.is_(True)).all() if may_approve(db, user)]
    told = [user for user in able if not is_super(user)] or able
    for user in told:
        if user.email != but:
            notes.notify_user(db, user.id, kind, title, text, ref_id)
    return sum(user.email != but for user in told)


def tell(db: Session, email: str, by: User, kind: str, title: str, text: str, ref_id: str) -> None:
    """A note to whoever entered or asked for it, unless they did this themselves."""
    user = db.query(User).filter(User.email == email).first()
    if user is not None and user.id != by.id:
        notes.notify_user(db, user.id, kind, title, text, ref_id)
