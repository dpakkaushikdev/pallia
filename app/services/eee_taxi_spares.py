"""EEE-Taxi -> Maintenance -> Spares: the workshop's own stock (the user, 21 Dec 2026: "A spares inventory too").

It is the driver-kit engine's idea (``eee_taxi_assets``) with the one difference that decides everything else:
**a spare goes out against a job card**, not to a person. So an issue names the card, the card's cab and the
cost land on that repair, and a part is never a loose number in a cupboard.

- **Items** are a master of their own (name, kind, unit, part number, low-stock level). A part has a unit and a
  number; the kit's items have neither, which is why the two masters are apart.
- **Stock starts from an opening count**, as the kit's does: a physical count a part, with its value, on a day
  an admin chooses. Nothing is billed or issued before it exists, and nothing is dated before its date.
- **A bill** is stock in, with its copy; each line is a quantity and what it cost.
- **An issue** is stock out against an open job card, costed at the item's average cost when it goes, and never
  more than the stock. The last pieces out take the value left, so the stock never keeps a paisa with no part.
- There are no returns and no write-off yet: a part issued is a part used (my reading, as for the kit).
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.models import EeeTaxiJobCard as JobCard
from app.models import EeeTaxiSpareDoc as Doc
from app.models import EeeTaxiSpareItem as Item
from app.models import EeeTaxiSpareLine as Line
from app.services.eee_taxi_driver_entries import now_ist
from app.utils.clock import utcnow

PAGE = "maint.spares"
OPENING, BILL, ISSUE = "opening", "bill", "issue"
KINDS = (OPENING, BILL, ISSUE)
CATEGORIES = ("Part", "Consumable", "Tyre", "Battery", "Tool", "Other")
MAX_QTY = 100_000
MAX_AMOUNT = 10_000_000
PAISA = Decimal("0.01")
STOCK_LOCK = 735_100_2   # the spares' own advisory lock, beside the kit's

# A workshop's usual first list; an admin keeps it from the page.
SEED_ITEMS = (("Engine oil", "Consumable", "litre"), ("Brake pads", "Part", "set"), ("Brake oil", "Consumable", "litre"),
              ("Air filter", "Part", "piece"), ("Cabin filter", "Part", "piece"), ("Wiper blade", "Part", "piece"),
              ("Coolant", "Consumable", "litre"), ("Tyre", "Tyre", "piece"), ("Tube", "Tyre", "piece"),
              ("12V battery", "Battery", "piece"), ("Bulb", "Part", "piece"), ("Fuse", "Part", "piece"),
              ("Washer fluid", "Consumable", "litre"), ("Grease", "Consumable", "kg"))
SEED_LOW_STOCK = 2


def lock_stock(db: Session) -> None:
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": STOCK_LOCK})


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(PAISA, rounding=ROUND_HALF_UP)


def _one_line(value: str) -> str:
    return " ".join(str(value or "").split())


# ---------- the forms ----------

class ItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    category: str = Field(default="Part")
    unit: str = Field(default="piece", max_length=20)
    part_no: str = Field(default="", max_length=60)
    low_stock: int = Field(default=0, ge=0, le=MAX_QTY)
    active: bool = True

    @field_validator("name", "unit", "part_no")
    @classmethod
    def tidy(cls, value: str) -> str:
        return _one_line(value)

    @field_validator("category")
    @classmethod
    def a_category(cls, value: str) -> str:
        for category in CATEGORIES:
            if category.lower() == value.lower():
                return category
        raise ValueError("The kind is one of: " + ", ".join(CATEGORIES) + ".")


class LineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=32)
    quantity: int = Field(ge=0, le=MAX_QTY)
    amount: Decimal = Field(default=Decimal("0"), ge=0, le=MAX_AMOUNT)


class OpeningIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_date: date
    lines: list[LineIn] = Field(max_length=500)


class BillIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    doc_date: date
    bill_no: str = Field(min_length=1, max_length=60)
    vendor: str = Field(min_length=1, max_length=120)
    remarks: str = Field(default="", max_length=500)
    lines: list[LineIn] = Field(min_length=1, max_length=100)

    @field_validator("bill_no", "vendor", "remarks")
    @classmethod
    def tidy(cls, value: str) -> str:
        return _one_line(value)


class IssueIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    doc_date: date
    job_card_id: str = Field(min_length=1, max_length=32)
    remarks: str = Field(default="", max_length=500)
    lines: list[LineIn] = Field(min_length=1, max_length=100)

    @field_validator("remarks")
    @classmethod
    def tidy(cls, value: str) -> str:
        return _one_line(value)


# ---------- the master ----------

def seed_items(db: Session) -> int:
    if db.query(Item.id).first() is not None:
        return 0
    for name, category, unit in SEED_ITEMS:
        db.add(Item(name=name, category=category, unit=unit, low_stock=SEED_LOW_STOCK, updated_by="seed"))
    db.flush()
    return len(SEED_ITEMS)


def save_item(db: Session, row: Item, data: ItemIn, editor: str) -> Item:
    clash = db.query(Item).filter(func.lower(Item.name) == data.name.lower()).first()
    if clash is not None and clash.id != row.id:
        raise ValueError(f"There is an item named {clash.name} already.")
    row.name, row.category, row.unit = data.name, data.category, data.unit or "piece"
    row.part_no, row.low_stock, row.active = data.part_no, data.low_stock, data.active
    row.updated_by, row.updated_at = editor, utcnow()
    db.flush()
    return row


def remove_item(db: Session, row: Item) -> None:
    """An item that has never moved may go; one that has is switched off instead, so old lines keep their name."""
    if db.query(func.count(Line.id)).filter(Line.item_id == row.id).scalar():
        raise ValueError(f"{row.name} is on a count, a bill or an issue: switch it off instead of deleting it.")
    db.delete(row)
    db.flush()


# ---------- the stock ----------

def opening_doc(db: Session) -> Doc | None:
    return db.query(Doc).filter_by(kind=OPENING).first()


def stock(db: Session) -> dict[str, dict]:
    found: dict[str, dict] = defaultdict(lambda: {"quantity": 0, "value": Decimal("0")})
    query = db.query(Doc.kind, Line.item_id, Line.quantity, Line.amount).join(Line, Line.doc_id == Doc.id)
    for kind, item_id, quantity, amount in query:
        sign = -1 if kind == ISSUE else 1
        found[item_id]["quantity"] += sign * quantity
        found[item_id]["value"] += sign * money(amount)
    return found


def average_cost(held: dict) -> Decimal:
    return money(held["value"] / held["quantity"]) if held["quantity"] > 0 else Decimal("0")


def _items(db: Session) -> dict[str, Item]:
    return {item.id: item for item in db.query(Item)}


def _priced(lines: list[LineIn], items: dict[str, Item], what: str) -> None:
    for line in lines:
        if line.quantity and line.amount <= 0:
            raise ValueError(f"{items[line.item_id].name}: enter the {what} of the {line.quantity}.")
        if line.amount and not line.quantity:
            raise ValueError(f"{items[line.item_id].name}: a {what} with no quantity.")


def _merged(lines: list[LineIn], items: dict[str, Item], need_active: bool) -> list[LineIn]:
    merged: dict[str, LineIn] = {}
    for line in lines:
        item = items.get(line.item_id)
        if item is None:
            raise ValueError("Pick each item from the list.")
        if need_active and not item.active:
            raise ValueError(f"{item.name} is switched off in the item master.")
        if line.quantity == 0 and line.amount == 0:
            continue
        before = merged.get(line.item_id)
        merged[line.item_id] = line if before is None else LineIn(
            item_id=line.item_id, quantity=before.quantity + line.quantity, amount=before.amount + line.amount)
    return list(merged.values())


def _check_date(db: Session, day: date, what: str) -> None:
    if day > now_ist().date():
        raise ValueError("The date cannot be in the future.")
    opening = opening_doc(db)
    if opening is None:
        raise ValueError("Enter the opening count first: stock starts from it.")
    if day < opening.doc_date:
        raise ValueError(f"{what} cannot be dated before the opening count of {opening.doc_date:%d %b %Y}.")


def _put_lines(db: Session, doc: Doc, lines: list[tuple[str, int, Decimal]]) -> None:
    db.query(Line).filter_by(doc_id=doc.id).delete()
    for item_id, quantity, amount in lines:
        db.add(Line(doc_id=doc.id, item_id=item_id, quantity=quantity, amount=money(amount)))


def set_opening(db: Session, data: OpeningIn, editor: str) -> Doc:
    if data.doc_date > now_ist().date():
        raise ValueError("The date cannot be in the future.")
    items = _items(db)
    lock_stock(db)
    lines = _merged(data.lines, items, need_active=False)
    _priced(lines, items, "value")
    first = db.query(Doc.doc_date).filter(Doc.kind.in_((BILL, ISSUE))).order_by(Doc.doc_date).first()
    if first is not None and data.doc_date > first[0]:
        raise ValueError(f"The opening count cannot be dated after the first bill or issue, of {first[0]:%d %b %Y}.")
    doc = opening_doc(db)
    if doc is None:
        doc = Doc(kind=OPENING, doc_date=data.doc_date, created_by=editor)
        db.add(doc)
    else:
        db.query(Line).filter_by(doc_id=doc.id).delete()
    db.flush()
    held = stock(db)
    by_item = {line.item_id: line.quantity for line in lines}
    for item_id in set(held) | set(by_item):
        have = held.get(item_id, {"quantity": 0})["quantity"] + by_item.get(item_id, 0)
        if have < 0:
            raise ValueError(f"{items[item_id].name}: {-have} more have been issued since than this count leaves.")
    doc.doc_date, doc.updated_by, doc.updated_at = data.doc_date, editor, utcnow()
    _put_lines(db, doc, [(line.item_id, line.quantity, line.amount) for line in lines])
    db.flush()
    return doc


def add_bill(db: Session, data: BillIn, editor: str) -> Doc:
    """A purchase bill: stock in. The caller keeps its copy on the row."""
    lock_stock(db)
    _check_date(db, data.doc_date, "A bill")
    items = _items(db)
    lines = _merged(data.lines, items, need_active=True)
    if not lines:
        raise ValueError("Enter at least one item with its quantity.")
    for line in lines:
        if line.quantity == 0:
            raise ValueError(f"{items[line.item_id].name}: enter the quantity.")
    _priced(lines, items, "amount")
    same = db.query(Doc).filter(Doc.kind == BILL, Doc.doc_date == data.doc_date,
                                func.lower(Doc.bill_no) == data.bill_no.lower(),
                                func.lower(Doc.vendor) == data.vendor.lower()).first()
    if same is not None:
        raise ValueError(f"Bill {data.bill_no} of {data.vendor} dated {data.doc_date:%d %b %Y} is in the list already.")
    doc = Doc(kind=BILL, doc_date=data.doc_date, bill_no=data.bill_no, vendor=data.vendor, remarks=data.remarks,
              created_by=editor, updated_by=editor)
    db.add(doc)
    db.flush()
    _put_lines(db, doc, [(line.item_id, line.quantity, line.amount) for line in lines])
    db.flush()
    return doc


def add_issue(db: Session, data: IssueIn, editor: str) -> Doc:
    """Parts put on a job card: stock out, each line at the item's average cost."""
    lock_stock(db)
    _check_date(db, data.doc_date, "An issue")
    card = db.get(JobCard, data.job_card_id)
    if card is None:
        raise ValueError("Pick the job card the parts are for.")
    if card.status == "closed":
        raise ValueError(f"{card.number} is closed. Reopen it to put parts on it.")
    items = _items(db)
    lines = _merged(data.lines, items, need_active=True)
    if not lines:
        raise ValueError("Enter at least one item with its quantity.")
    held = stock(db)
    costed = []
    for line in lines:
        item, have = items[line.item_id], held.get(line.item_id, {"quantity": 0, "value": Decimal("0")})
        if line.quantity == 0:
            raise ValueError(f"{item.name}: enter the quantity.")
        if line.quantity > have["quantity"]:
            raise ValueError(f"{item.name}: only {max(have['quantity'], 0)} in stock, {line.quantity} asked for.")
        cost = have["value"] if line.quantity == have["quantity"] else average_cost(have) * line.quantity
        costed.append((line.item_id, line.quantity, cost))
    doc = Doc(kind=ISSUE, doc_date=data.doc_date, job_card_id=card.id, job_number=card.number, vehicle_no=card.vehicle_no,
              remarks=data.remarks, created_by=editor, updated_by=editor)
    db.add(doc)
    db.flush()
    _put_lines(db, doc, costed)
    db.flush()
    return doc


def remove_doc(db: Session, doc: Doc) -> None:
    if doc.kind == OPENING:
        raise ValueError("The opening count is corrected, not deleted.")
    if doc.kind == BILL:
        lock_stock(db)
        held = stock(db)
        for line in db.query(Line).filter_by(doc_id=doc.id):
            have = held.get(line.item_id, {"quantity": 0, "value": Decimal("0")})
            if have["quantity"] < line.quantity or have["value"] < money(line.amount):
                name = db.get(Item, line.item_id).name
                raise ValueError(f"{name} of this bill has since been issued: deleting it would take the stock or its value below 0.")
    db.query(Line).filter_by(doc_id=doc.id).delete()
    db.delete(doc)
    db.flush()


# ---------- what the page and the job card read ----------

def item_response(item: Item, held: dict | None) -> dict:
    held = held or {"quantity": 0, "value": Decimal("0")}
    return {"id": item.id, "name": item.name, "category": item.category, "unit": item.unit, "part_no": item.part_no,
            "low_stock": item.low_stock, "active": item.active, "quantity": held["quantity"],
            "value": float(money(held["value"])), "average_cost": float(average_cost(held)),
            "low": item.low_stock > 0 and held["quantity"] <= item.low_stock}


def doc_response(doc: Doc, lines: list[Line], items: dict[str, Item]) -> dict:
    shown = [{"item_id": line.item_id, "item": items[line.item_id].name if line.item_id in items else "?",
              "unit": items[line.item_id].unit if line.item_id in items else "", "quantity": line.quantity,
              "amount": float(money(line.amount))} for line in lines]
    return {"id": doc.id, "kind": doc.kind, "date": doc.doc_date.isoformat(), "bill_no": doc.bill_no, "vendor": doc.vendor,
            "job_card_id": doc.job_card_id or "", "job_number": doc.job_number, "vehicle_no": doc.vehicle_no,
            "remarks": doc.remarks, "lines": shown, "quantity": sum(one["quantity"] for one in shown),
            "amount": round(sum(one["amount"] for one in shown), 2), "has_proof": bool(doc.proof_key or doc.proof_name),
            "proof_name": doc.proof_name, "entered_by": doc.created_by}


def spares_of_cards(db: Session, card_ids: list[str]) -> dict[str, dict]:
    """What each job card has drawn from the stores: the parts and what they cost, for the card's own total."""
    if not card_ids:
        return {}
    found: dict[str, dict] = {}
    rows = (db.query(Doc.job_card_id, Line.item_id, Line.quantity, Line.amount, Item.name, Item.unit)
            .join(Line, Line.doc_id == Doc.id).join(Item, Item.id == Line.item_id)
            .filter(Doc.kind == ISSUE, Doc.job_card_id.in_(card_ids)).all())
    for card_id, _item_id, quantity, amount, name, unit in rows:
        one = found.setdefault(card_id, {"total": 0.0, "lines": []})
        one["total"] = round(one["total"] + float(money(amount)), 2)
        one["lines"].append({"item": name, "unit": unit, "quantity": quantity, "amount": float(money(amount))})
    return found


def open_cards(db: Session) -> list[dict]:
    """The cards parts may go on: everything not closed, newest first."""
    rows = db.query(JobCard).filter(JobCard.status != "closed").order_by(JobCard.opened_at.desc()).limit(200).all()
    return [{"id": card.id, "number": card.number, "vehicle_no": card.vehicle_no, "complaint": card.complaint[:80],
             "status": card.status} for card in rows]


def page(db: Session) -> dict:
    items = _items(db)
    held = stock(db)
    docs = db.query(Doc).order_by(Doc.doc_date.desc(), Doc.created_at.desc()).all()
    lines: dict[str, list[Line]] = defaultdict(list)
    for line in db.query(Line):
        lines[line.doc_id].append(line)
    shown = [doc_response(doc, lines[doc.id], items) for doc in docs]
    ordered = sorted(items.values(), key=lambda item: (CATEGORIES.index(item.category) if item.category in CATEGORIES else 9, item.name.lower()))
    return {"items": [item_response(item, held.get(item.id)) for item in ordered],
            "opening": next((one for one in shown if one["kind"] == OPENING), None),
            "docs": [one for one in shown if one["kind"] != OPENING],
            "lookups": {"categories": list(CATEGORIES), "cards": open_cards(db)},
            "today": now_ist().date().isoformat()}


def movements(db: Session, item_id: str) -> list[dict]:
    """One item's own history, newest first: the count, every bill in and every issue out."""
    rows = (db.query(Doc, Line).join(Line, Line.doc_id == Doc.id).filter(Line.item_id == item_id)
            .order_by(Doc.doc_date.desc(), Doc.created_at.desc()).limit(200).all())
    return [{"id": doc.id, "kind": doc.kind, "date": doc.doc_date.isoformat(), "quantity": line.quantity,
             "amount": float(money(line.amount)), "bill_no": doc.bill_no, "vendor": doc.vendor,
             "job_number": doc.job_number, "vehicle_no": doc.vehicle_no, "remarks": doc.remarks} for doc, line in rows]


def plate(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())
