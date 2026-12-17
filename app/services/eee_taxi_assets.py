"""EEE-Taxi -> Operations -> Uniform & Kit: the driver asset inventory (decided with the user, 9 Dec 2026).

It takes over AppSheet's asset sheets: "Add Driver Asset" (purchase bills), "Issue Driver Asset" (kit given to a
driver) and "Driver Assets Inventory" (the stock, which in AppSheet went wrong: issued without the bill entered).

- **Items** are a small master (name, category Uniform or Car kit, low-stock level). Only an admin adds or
  changes one; an item is switched off, never removed.
- **Stock starts from an opening count**: a physical count per item (quantity and value) on a chosen date, set
  by an admin. No bill or issue is taken before it, and none is dated before its date.
- **A bill** (stock in) needs its photo or PDF; each line has a quantity and its amount. Stock is valued at the
  average cost: value / quantity.
- **An issue** (stock out) is to a driver of the driver master, cannot take more than the stock, and each line
  is costed at the item's average cost when it is issued (kept on the line).
- **AppSheet's past bills and issues are history** (``history``): shown, each driver's past kit included, but
  they do not change the stock.
- There are no returns: a driver who leaves within six months is debited for his kit under Uniform & Kit.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, text

from app.models import EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiAssetLine
from app.services.eee_taxi_driver_entries import now_ist
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key

OPENING, BILL, ISSUE = "opening", "bill", "issue"
KINDS = (OPENING, BILL, ISSUE)
CATEGORIES = ("Uniform", "Car kit")
MAX_QTY = 100_000
MAX_AMOUNT = 10_000_000
DEACTIVE = "Deactive"
PAISA = Decimal("0.01")
STOCK_LOCK = 735_100_1   # a Postgres advisory lock: one stock change at a time, so two issues cannot both take the last pieces

# AppSheet's "Driver Assets Inventory": Item Code, name, category (the user's: dress or car kit).
SEED_ITEMS = (
    ("cb906b79", "Shirt", "Uniform"), ("34806d2f", "Pants", "Uniform"), ("5739c999", "Winter Jacket", "Uniform"),
    ("cf33b242", "Staff uniform", "Uniform"), ("e1f3c609", "Cleaning Cloth", "Car kit"), ("762dcb43", "Sanitizer", "Car kit"),
    ("2578c924", "Tissue Box", "Car kit"), ("d870e4e5", "Perfume", "Car kit"), ("d22c226b", "Umbrella", "Car kit"),
    ("8ac8310a", "Fire Extinguisher", "Car kit"), ("87261da5", "Torch", "Car kit"), ("875f22f6", "First Aid Kit", "Car kit"),
    ("ff88ae8c", "Micro Fibre Cloth", "Car kit"), ("f921129e", "Mobile Holder", "Car kit"),
    ("3364f63d", "Godrej aer twist Car air freshener", "Car kit"), ("48c9645e", "Defeur Lemon Grass freshers", "Car kit"),
)
SEED_LOW_STOCK = 5   # my reading: a level to start from, changed by an admin per item


def lock_stock(db) -> None:
    """Hold the stock until the transaction ends (Postgres); SQLite writes one at a time anyway."""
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
    category: str
    low_stock: int = Field(default=0, ge=0, le=MAX_QTY)
    active: bool = True

    @field_validator("name")
    @classmethod
    def tidy(cls, value: str) -> str:
        return _one_line(value)

    @field_validator("category")
    @classmethod
    def a_category(cls, value: str) -> str:
        for category in CATEGORIES:
            if category.lower() == value.lower():
                return category
        raise ValueError("Pick the category: " + " or ".join(CATEGORIES) + ".")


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
    driver_id: str = Field(min_length=1, max_length=40)
    vehicle_no: str = Field(default="", max_length=20)
    remarks: str = Field(default="", max_length=500)
    lines: list[LineIn] = Field(min_length=1, max_length=100)

    @field_validator("vehicle_no")
    @classmethod
    def a_plate(cls, value: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", value.upper())

    @field_validator("remarks")
    @classmethod
    def tidy(cls, value: str) -> str:
        return _one_line(value)


# ---------- the master ----------

def seed_items(db) -> None:
    """The first time the master is empty: AppSheet's 16 items."""
    if db.query(EeeTaxiAssetItem.id).first() is not None:
        return
    for code, name, category in SEED_ITEMS:
        db.add(EeeTaxiAssetItem(name=name, category=category, source_code=code, low_stock=SEED_LOW_STOCK, updated_by="seed"))
    db.flush()


def save_item(db, row: EeeTaxiAssetItem, data: ItemIn, editor: str) -> None:
    clash = db.query(EeeTaxiAssetItem).filter(func.lower(EeeTaxiAssetItem.name) == data.name.lower()).first()
    if clash is not None and clash.id != row.id:
        raise ValueError(f"There is an item named {clash.name} already.")
    row.name, row.category, row.low_stock, row.active = data.name, data.category, data.low_stock, data.active
    row.updated_by, row.updated_at = editor, datetime.utcnow()


# ---------- the stock ----------

def opening_doc(db) -> EeeTaxiAssetDoc | None:
    return db.query(EeeTaxiAssetDoc).filter_by(kind=OPENING).first()


def stock(db) -> dict[str, dict]:
    """Each item's stock now: quantity and value, from the opening count, the bills and the issues (not history)."""
    found: dict[str, dict] = defaultdict(lambda: {"quantity": 0, "value": Decimal("0")})
    query = (db.query(EeeTaxiAssetDoc.kind, EeeTaxiAssetLine.item_id, EeeTaxiAssetLine.quantity, EeeTaxiAssetLine.amount)
             .join(EeeTaxiAssetLine, EeeTaxiAssetLine.doc_id == EeeTaxiAssetDoc.id).filter(EeeTaxiAssetDoc.history.is_(False)))
    for kind, item_id, quantity, amount in query:
        sign = -1 if kind == ISSUE else 1
        found[item_id]["quantity"] += sign * quantity
        found[item_id]["value"] += sign * money(amount)
    return found


def average_cost(held: dict) -> Decimal:
    return money(held["value"] / held["quantity"]) if held["quantity"] > 0 else Decimal("0")


def _items(db) -> dict[str, EeeTaxiAssetItem]:
    return {item.id: item for item in db.query(EeeTaxiAssetItem)}


def _priced(lines: list[LineIn], items: dict[str, EeeTaxiAssetItem], what: str) -> None:
    """A quantity needs its value, else every later issue of the item is costed at 0 and its debit is short."""
    for line in lines:
        if line.quantity and line.amount <= 0:
            raise ValueError(f"{items[line.item_id].name}: enter the {what} of the {line.quantity}.")
        if line.amount and not line.quantity:
            raise ValueError(f"{items[line.item_id].name}: a {what} with no quantity.")


def _merged(lines: list[LineIn], items: dict[str, EeeTaxiAssetItem], need_active: bool) -> list[LineIn]:
    """The lines with one line an item (the same item twice is added up), empty lines left out."""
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


def _check_date(db, day: date, what: str) -> None:
    if day > now_ist().date():
        raise ValueError("The date cannot be in the future.")
    opening = opening_doc(db)
    if opening is None:
        raise ValueError("Enter the opening count first: stock starts from it.")
    if day < opening.doc_date:
        raise ValueError(f"{what} cannot be dated before the opening count of {opening.doc_date:%d %b %Y}.")


def _put_lines(db, doc: EeeTaxiAssetDoc, lines: list[tuple[str, int, Decimal]]) -> None:
    db.query(EeeTaxiAssetLine).filter_by(doc_id=doc.id).delete()
    for item_id, quantity, amount in lines:
        db.add(EeeTaxiAssetLine(doc_id=doc.id, item_id=item_id, quantity=quantity, amount=money(amount)))


def set_opening(db, data: OpeningIn, editor: str) -> EeeTaxiAssetDoc:
    """Set (or correct) the opening count. Its date cannot fall after a bill or an issue, and a correction cannot
    leave an item with less stock than has since been issued."""
    if data.doc_date > now_ist().date():
        raise ValueError("The date cannot be in the future.")
    items = _items(db)
    lock_stock(db)
    lines = _merged(data.lines, items, need_active=False)
    _priced(lines, items, "value")
    first = (db.query(EeeTaxiAssetDoc.doc_date).filter(EeeTaxiAssetDoc.kind.in_((BILL, ISSUE)), EeeTaxiAssetDoc.history.is_(False))
             .order_by(EeeTaxiAssetDoc.doc_date).first())
    if first is not None and data.doc_date > first[0]:
        raise ValueError(f"The opening count cannot be dated after the first bill or issue, of {first[0]:%d %b %Y}.")
    doc = opening_doc(db)
    if doc is None:
        doc = EeeTaxiAssetDoc(kind=OPENING, doc_date=data.doc_date, created_by=editor)
        db.add(doc)
    else:
        db.query(EeeTaxiAssetLine).filter_by(doc_id=doc.id).delete()
    db.flush()
    held = stock(db)   # without the old opening count's lines
    for line in lines:
        held.setdefault(line.item_id, {"quantity": 0, "value": Decimal("0")})
    by_item = {line.item_id: line.quantity for line in lines}
    for item_id, values in held.items():
        if values["quantity"] + by_item.get(item_id, 0) < 0:
            short = -(values["quantity"] + by_item.get(item_id, 0))
            raise ValueError(f"{items[item_id].name}: {short} more have been issued since than this count leaves.")
    doc.doc_date = data.doc_date
    doc.updated_by, doc.updated_at = editor, datetime.utcnow()
    _put_lines(db, doc, [(line.item_id, line.quantity, line.amount) for line in lines])
    db.flush()
    return doc


def add_bill(db, data: BillIn, editor: str) -> EeeTaxiAssetDoc:
    """A purchase bill: stock in. The caller attaches the bill's photo or PDF (required)."""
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
    # One shop numbers its bills "0001" again and again, so a bill is the same only with the same date too.
    same = (db.query(EeeTaxiAssetDoc).filter(EeeTaxiAssetDoc.kind == BILL, EeeTaxiAssetDoc.history.is_(False),
            EeeTaxiAssetDoc.doc_date == data.doc_date, func.lower(EeeTaxiAssetDoc.bill_no) == data.bill_no.lower(),
            func.lower(EeeTaxiAssetDoc.vendor) == data.vendor.lower()).first())
    if same is not None:
        raise ValueError(f"Bill {data.bill_no} of {data.vendor} dated {data.doc_date:%d %b %Y} is in the list already.")
    doc = EeeTaxiAssetDoc(kind=BILL, doc_date=data.doc_date, bill_no=data.bill_no, vendor=data.vendor, remarks=data.remarks,
                          created_by=editor, updated_by=editor)
    db.add(doc)
    db.flush()
    _put_lines(db, doc, [(line.item_id, line.quantity, line.amount) for line in lines])
    db.flush()
    return doc


def add_issue(db, data: IssueIn, drivers: dict[str, DriverRow], editor: str) -> EeeTaxiAssetDoc:
    """Kit given to a driver: stock out, each line at the item's average cost. No more than the stock."""
    lock_stock(db)
    _check_date(db, data.doc_date, "An issue")
    driver = drivers.get(id_key(data.driver_id))
    if driver is None:
        raise ValueError("Pick the driver from the list: drivers come from the driver master.")
    if driver.status == DEACTIVE:
        raise ValueError(f"{driver.name} is Deactive in the driver master: kit is issued to working drivers only.")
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
        # The last ones out take the value left, so the stock's value never keeps a paisa with no quantity.
        cost = have["value"] if line.quantity == have["quantity"] else average_cost(have) * line.quantity
        costed.append((line.item_id, line.quantity, cost))
    doc = EeeTaxiAssetDoc(kind=ISSUE, doc_date=data.doc_date, driver_id=driver.truein_id, driver_code=driver.driver_id,
                          driver_name=driver.name, vehicle_no=data.vehicle_no, remarks=data.remarks, created_by=editor, updated_by=editor)
    db.add(doc)
    db.flush()
    _put_lines(db, doc, costed)
    db.flush()
    return doc


def remove_doc(db, doc: EeeTaxiAssetDoc) -> None:
    """Remove a bill or an issue (an admin). A bill whose stock has since been issued cannot go."""
    if doc.kind == OPENING:
        raise ValueError("The opening count is corrected, not removed.")
    if doc.kind == BILL and not doc.history:
        lock_stock(db)
        held = stock(db)
        for line in db.query(EeeTaxiAssetLine).filter_by(doc_id=doc.id):
            have = held.get(line.item_id, {"quantity": 0, "value": Decimal("0")})
            # By value too: issues since were costed with this bill in the average, so its value is partly gone.
            if have["quantity"] < line.quantity or have["value"] < money(line.amount):
                name = db.get(EeeTaxiAssetItem, line.item_id).name
                raise ValueError(f"{name} of this bill has since been issued: removing it would take the stock or its value below 0.")
    db.query(EeeTaxiAssetLine).filter_by(doc_id=doc.id).delete()
    db.delete(doc)
    db.flush()


# ---------- what the page gets ----------

def item_response(item: EeeTaxiAssetItem, held: dict | None) -> dict:
    held = held or {"quantity": 0, "value": Decimal("0")}
    low = item.low_stock > 0 and held["quantity"] <= item.low_stock
    return {"id": item.id, "name": item.name, "category": item.category, "low_stock": item.low_stock, "active": item.active,
            "quantity": held["quantity"], "value": float(money(held["value"])), "average_cost": float(average_cost(held)), "low": low}


def doc_response(doc: EeeTaxiAssetDoc, lines: list[EeeTaxiAssetLine], items: dict[str, EeeTaxiAssetItem],
                 drivers: dict[str, DriverRow]) -> dict:
    shown = [{"item_id": line.item_id, "item": items[line.item_id].name if line.item_id in items else "?",
              "quantity": line.quantity, "amount": float(money(line.amount))} for line in lines]
    in_master = doc.kind != ISSUE or (bool(doc.driver_id) and id_key(doc.driver_id) in drivers)
    return {
        "id": doc.id, "kind": doc.kind, "date": doc.doc_date.isoformat(), "bill_no": doc.bill_no, "vendor": doc.vendor,
        "driver_id": doc.driver_id or "", "driver_name": doc.driver_name, "vehicle_no": doc.vehicle_no, "remarks": doc.remarks,
        "history": doc.history, "lines": shown, "quantity": sum(line["quantity"] for line in shown),
        "amount": round(sum(line["amount"] for line in shown), 2), "has_proof": bool(doc.proof_key or doc.proof_name),
        "proof_name": doc.proof_name, "in_appsheet": bool(doc.source_files), "source": doc.source,
        "entered_by": doc.created_by, "in_master": in_master,
    }


def page(db, drivers: dict[str, DriverRow]) -> dict:
    """Everything the Uniform & Kit page shows: the items with their stock, the opening count, every bill and issue."""
    items = _items(db)
    held = stock(db)
    docs = db.query(EeeTaxiAssetDoc).order_by(EeeTaxiAssetDoc.doc_date.desc(), EeeTaxiAssetDoc.created_at.desc()).all()
    lines: dict[str, list[EeeTaxiAssetLine]] = defaultdict(list)
    for line in db.query(EeeTaxiAssetLine):
        lines[line.doc_id].append(line)
    shown = [doc_response(doc, lines[doc.id], items, drivers) for doc in docs]
    opening = next((doc for doc in shown if doc["kind"] == OPENING), None)
    from app.services.eee_taxi_hiring import photo_ids   # the id of each driver's photo, shown in the form's driver list
    people = sorted(drivers.values(), key=lambda driver: driver.name.lower())
    photos = photo_ids(db)
    ordered = sorted(items.values(), key=lambda item: (CATEGORIES.index(item.category) if item.category in CATEGORIES else 9, item.name.lower()))
    return {
        "items": [item_response(item, held.get(item.id)) for item in ordered],
        "opening": opening,
        "docs": [doc for doc in shown if doc["kind"] != OPENING],
        "lookups": {"drivers": [{"id": driver.truein_id, "name": driver.name, "mobile": driver.mobile,
                                 "photo": photos.get(id_key(driver.truein_id))}
                                for driver in people if driver.truein_id and driver.status != DEACTIVE],
                    "categories": list(CATEGORIES)},
        "today": now_ist().date().isoformat(),
    }


# ---------- AppSheet's history ----------

def import_history(db, found: list[dict], loader: str, real_after: date | None = None) -> dict:
    """Add AppSheet's bills and issues as history, or bring those added before up to date. A row is known by
    its ``source_id``; nothing is ever removed. Each found row has its ``lines`` [(item_id, quantity, amount)].

    ``real_after``: the opening count's date. An issue AppSheet recorded **after** it moved stock the count had
    already fixed, so it comes in as a real issue (the user, 16 Dec 2026): not history, each line costed at
    the item's average cost as the form would, and never changed by a later run. ``real`` in the result."""
    known = {doc.source_id: doc for doc in db.query(EeeTaxiAssetDoc).filter(EeeTaxiAssetDoc.source_id.isnot(None))}
    old_lines: dict[str, list[tuple]] = defaultdict(list)
    for line in db.query(EeeTaxiAssetLine).join(EeeTaxiAssetDoc, EeeTaxiAssetDoc.id == EeeTaxiAssetLine.doc_id).filter(EeeTaxiAssetDoc.source_id.isnot(None)):
        old_lines[line.doc_id].append((line.item_id, line.quantity, money(line.amount)))
    added = updated = same = real = 0
    for values in found:
        values = dict(values)
        lines = sorted((item_id, quantity, money(amount)) for item_id, quantity, amount in values.pop("lines"))
        doc = known.get(values["source_id"])
        is_real = real_after is not None and values["kind"] == ISSUE and values["doc_date"] > real_after
        if doc is None:
            if is_real:
                held = stock(db)
                lines = sorted((item_id, quantity, money(average_cost(held[item_id]) * quantity)) for item_id, quantity, _ in lines)
                real += 1
            doc = EeeTaxiAssetDoc(**values, history=not is_real, source="appsheet", created_by=loader, updated_by=loader)
            db.add(doc)
            db.flush()
            _put_lines(db, doc, lines)
            known[doc.source_id] = doc
            added += 1
        elif not doc.history:
            same += 1   # a real issue, costed here: AppSheet's figures do not touch it again
        elif any(getattr(doc, field) != value for field, value in values.items()) or sorted(old_lines[doc.id]) != lines:
            for field, value in values.items():
                setattr(doc, field, value)
            doc.updated_at = datetime.utcnow()
            _put_lines(db, doc, lines)
            updated += 1
        else:
            same += 1
    db.flush()
    return {"added": added, "updated": updated, "same": same, "real": real}
