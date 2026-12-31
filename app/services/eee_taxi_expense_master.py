"""What an expense can be for (EEE-Taxi -> Masters -> Expense master; the user, 28 Dec 2026: "there should be a master
for expenses user can add a new expense subcategory under Operational Expense or Branch Expenses").

Two categories (``heading`` in the code), each with its own sub-categories, and the same name may stand under both, as
"Others" does (the user, the same day: "better use category sub category, both sub category will have others"). An
expense carries the two together; a new name or category is carried to the expenses already under it, and one that has
been used is switched off and never deleted.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import EeeTaxiBranchExpense as Expense
from app.models import EeeTaxiExpenseHead as Head
from app.models import EeeTaxiKhataEntry as KhataEntry
from app.services import eee_taxi_khata as khata

HEADINGS = {"operational": "Operational Expense", "branch": "Branch Expense", "maintenance": "Maintenance Expense"}
MAX_HEADS = 200


class HeadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    heading: Literal["operational", "branch", "maintenance"]
    name: str = Field(min_length=1, max_length=60)
    active: bool = True

    @field_validator("name")
    @classmethod
    def one_line(cls, value: str) -> str:
        name = " ".join(value.split())
        if not name:
            raise ValueError("Type the name of the sub-category.")
        return name


def find(db: Session, name: str, heading: str = "") -> Head | None:
    """The sub-category of that name in the category. With no category given, the only one of that name, if there is
    only one: "Others" alone says nothing."""
    heads = db.query(Head).filter(func.lower(Head.name) == " ".join(name.split()).lower(), *([Head.heading == heading] if heading else [])).all()
    return heads[0] if len(heads) == 1 else None


def _used(db: Session) -> dict[tuple[str, str], int]:
    return {(heading, name): count for heading, name, count in
            db.query(Expense.heading, Expense.expense_type, func.count(Expense.id)).group_by(Expense.heading, Expense.expense_type)}


def page(db: Session) -> dict:
    used = _used(db)
    heads = sorted(db.query(Head).all(), key=lambda head: (list(HEADINGS).index(head.heading), head.name.lower() == "others", head.created_at, head.name.lower()))
    return {"headings": [{"key": key, "name": name} for key, name in HEADINGS.items()],
            "heads": [{"id": head.id, "heading": head.heading, "name": head.name, "active": head.active,
                       "used": used.get((head.heading, head.name), 0), "by": head.updated_by or head.created_by or ""} for head in heads]}


def offered(db: Session) -> list[dict]:
    """The sub-categories the form offers: those switched on, the operational ones first."""
    return [{"heading": head["heading"], "name": head["name"]} for head in page(db)["heads"] if head["active"]]


def _free(db: Session, data: HeadIn, but: str = "") -> None:
    other = find(db, data.name, data.heading)
    if other is not None and other.id != but:
        raise ValueError(f"{other.name} is already in the master, under {HEADINGS[other.heading]}"
                         + ("." if other.active else ", switched off."))


def _take_in(db: Session, head: Head) -> None:
    """An expense of the old list already under this very name had no category: it is under this one now. Not when the
    name stands under both, as nobody has said which of the two it was."""
    if find(db, head.name) is None:
        return
    db.query(Expense).filter(Expense.heading == "", func.lower(Expense.expense_type) == head.name.lower()).update(
        {Expense.expense_type: head.name, Expense.heading: head.heading}, synchronize_session=False)


def add(db: Session, data: HeadIn, editor: str) -> Head:
    _free(db, data)
    if db.query(func.count(Head.id)).scalar() >= MAX_HEADS:
        raise ValueError(f"At most {MAX_HEADS} sub-categories.")
    head = Head(heading=data.heading, name=data.name, active=data.active, created_by=editor)
    db.add(head)
    db.flush()
    _take_in(db, head)
    return head


def change(db: Session, head: Head, data: HeadIn, editor: str) -> Head:
    """A new name or category is carried to the expenses under it, and the name to their khata lines, so that one thing
    never stands under two names."""
    _free(db, data, head.id)
    if (head.name, head.heading) != (data.name, data.heading):
        under = (Expense.expense_type == head.name, Expense.heading == head.heading)
        ids = [row[0] for row in db.query(Expense.id).filter(*under).all()]
        db.query(Expense).filter(*under).update(
            {Expense.expense_type: data.name, Expense.heading: data.heading}, synchronize_session=False)
        if ids and head.name != data.name:
            db.query(KhataEntry).filter(KhataEntry.ref_type == khata.EXPENSE, KhataEntry.ref_id.in_(ids)).update(
                {KhataEntry.category: data.name}, synchronize_session=False)
    head.name, head.heading, head.active, head.updated_by = data.name, data.heading, data.active, editor
    db.flush()
    _take_in(db, head)
    return head


def remove(db: Session, head: Head) -> None:
    if _used(db).get((head.heading, head.name)):
        raise ValueError(f"{head.name} is on expenses already entered: switch it off instead, and it is no longer offered.")
    db.delete(head)
    db.flush()
