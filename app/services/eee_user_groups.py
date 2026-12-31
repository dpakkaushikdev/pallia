"""User types (the user, 9 Dec 2026): Dispatcher, HR, Director, Driver, ...

A type carries rights by page (app/services/eee_rights.py). A user belongs to one type and has its rights;
ticks on the user add to them, for the one dispatcher who also enters debits. The types are a master an admin
keeps on the Users page: more can be added, and changing a type changes every user of it at once.
"""
from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import EeeTaxiUserGroup, User
from app.services import eee_rights as r
from app.utils.clock import utcnow

_ALL_BUT_HR = [key for key in r.PAGE_KEYS if key not in (*r.HR_PAGES, *r.ALONE, "accounts.approve")]
# What the old EEE-Taxi tick gave: everything but HR, removing only where it was not admin only. Signing, API and who
# approves money are ticked by themselves.
_STAFF = {key: "sae" if key in r.LEGACY_NO_DELETE else "saed" for key in _ALL_BUT_HR}
# The types the master starts with (the user's choices of 9 Dec 2026); an admin changes them from there.
SEED = (
    ("Office staff", "Every page but HR. What the old EEE-Taxi tick gave.", _STAFF),
    ("HR", "Every page, with HR (Salary and Attendance).", {**_STAFF, **{key: "sae" for key in r.HR_PAGES}}),
    ("Dispatcher", "Creates and closes trips; adds on the Operations pages.",
     {"mis.trips": "sae", "ops.debit_credit": "sa", "ops.uniform_kit": "sa", "ops.cash_collection": "sa",
      "ops.cash_pending": "sa"}),
    ("Maintenance", "The Maintenance pages: Master, Challan, Maintenance Debit, Job cards, Spares.",
     {"maint.master": "sae", "maint.challan": "sae", "maint.debit": "sae", "maint.jobs": "sae", "maint.spares": "sae"}),
    ("Director", "Sees every page; changes nothing.", {key: "s" for key in r.PAGE_KEYS}),
    ("Guard", "The IN/OUT duty register.", {"ops.in_out": "sa"}),
    ("Driver", "A driver's own login: his notifications, cash collections, debits and credits, salary slips, kit and cash pending, and nothing else.", {}),
)


class GroupIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    note: str | None = Field(default=None, max_length=300)
    rights: dict[str, str] = Field(default_factory=dict)


def seed(db: Session) -> None:
    """The starting types, the first time the master is empty."""
    if db.scalar(select(EeeTaxiUserGroup.id).limit(1)):
        return
    for name, note, rights in SEED:
        db.add(EeeTaxiUserGroup(name=name, note=note, rights=_kept(rights), updated_by="seed"))
    try:
        db.commit()
    except IntegrityError:   # two first requests at once: the other one made them
        db.rollback()


def _kept(rights: dict[str, str]) -> dict[str, str]:
    """Only the pages with a right, cleaned (add, edit or delete brings see)."""
    return {key: acts for key, acts in r.clean_rights(rights).items() if acts}


def all_groups(db: Session) -> list[EeeTaxiUserGroup]:
    seed(db)
    return list(db.scalars(select(EeeTaxiUserGroup).order_by(EeeTaxiUserGroup.name)))


def rights_for(db: Session, user: User) -> dict[str, str]:
    """The user's rights on every page: their type's with their own ticks on top."""
    group_id = r.group_id_of(user.permissions)
    group = db.get(EeeTaxiUserGroup, group_id) if group_id else None
    return r.rights_of(user, dict(group.rights or {}) if group else None)


def _users_in(db: Session, group_id: str) -> list[User]:
    return [user for user in db.scalars(select(User)) if r.group_id_of(user.permissions) == group_id]


def response(db: Session, group: EeeTaxiUserGroup, users: list[User] | None = None) -> dict:
    members = users if users is not None else _users_in(db, group.id)
    return {"id": group.id, "name": group.name, "note": group.note or "",
            "rights": {key: (group.rights or {}).get(key, "") for key in r.PAGE_KEYS},
            "users": len(members), "updated_by": group.updated_by,
            "updated_at": group.updated_at.isoformat() if group.updated_at else None}


def page(db: Session) -> list[dict]:
    users = list(db.scalars(select(User)))
    return [response(db, group, [u for u in users if r.group_id_of(u.permissions) == group.id])
            for group in all_groups(db)]


def _name(db: Session, name: str, but: str | None = None) -> str:
    name = " ".join(name.split())
    if len(name) < 2:
        raise ValueError("Give the type a name.")
    for group in all_groups(db):
        if group.id != but and group.name.lower() == name.lower():
            raise ValueError(f"There is already a type called {group.name}.")
    return name


def save(db: Session, data: GroupIn, by: str, group_id: str | None = None) -> EeeTaxiUserGroup:
    """Add a type or change one. Changing its rights changes every user of it; their HR tick follows."""
    group = db.get(EeeTaxiUserGroup, group_id) if group_id else EeeTaxiUserGroup()
    if group is None:
        raise LookupError("This user type is no longer there.")
    if group_id and (group.name or "").strip().lower() == "driver":
        # The drivers' own logins are known by this type's name, and a driver's login has no page (24 Dec 2026).
        if (data.name or "").strip().lower() != "driver" or any(_kept(data.rights).values()):
            raise ValueError("The Driver type is the drivers' own login: its name stays and it has no page. "
                             "For office work make another user type.")
    group.name = _name(db, data.name, group_id)
    group.note = (data.note or "").strip() or None
    group.rights = _kept(data.rights)
    group.updated_by, group.updated_at = by, utcnow()
    db.add(group)
    db.flush()
    for user in _users_in(db, group.id):   # keep each member's stored list in step (the eee_hr marker)
        user.permissions = r.to_permissions(r.own_ticks(user.permissions), group.id, group.rights)
    db.commit()
    return group


def remove(db: Session, group_id: str) -> None:
    group = db.get(EeeTaxiUserGroup, group_id)
    if group is None:
        raise LookupError("This user type is no longer there.")
    if (group.name or "").strip().lower() == "driver":
        raise ValueError("The Driver type is the drivers' own login and is not deleted.")
    members = _users_in(db, group_id)
    if members:
        raise ValueError(f"{len(members)} user{'s are' if len(members) != 1 else ' is'} of the type {group.name}: "
                         "move them to another type first.")
    db.delete(group)
    db.commit()
