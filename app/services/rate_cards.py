"""The rate cards: one place that reads, seeds, saves and remembers all of them (Q-9, 24 Dec 2026).

**A rate lives in the database and nowhere else.** Each card is one row of ``eee_taxi_rate_card``. The figures in a rate
module are a **seed, written once into the row** -- at startup (``init_db``) and, for a database the app has not started
on, the first time the card is read -- and every reader prices from the row. The seed is never read again: a rate
changes on the Masters page, or not at all. (Until that day five of the six cards on live were priced from the code,
because nobody had ever pressed Save on them. The user: "is this the right way to do that i change something in master
and it changes variable in code?" It was not.)

**A client's rate module declares one ``CardType`` named ``CARD``** and is listed in ``cards()``. What that brings by
itself: the seed, reading and saving, the address ``/api/eee-taxi/rate-cards/<key>``, its rights, its line on the Masters
dashboard and its change history. How a trip is priced from the card is ``eee_taxi_mis_fares.ENGINES``. Before this
each of the six modules had its own copy of the read, the response and the save.

**Every save is a line of history** (``eee_taxi_rate_card_changes``): who, when, each figure's old and new value, and the
whole card as it stood after. A line is never changed or removed.

``updated_by`` of a seeded row is ``SEEDED_BY``, so the Masters page says the card still carries the code's figures
until somebody saves it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Any, Callable

from loguru import logger
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import EeeTaxiRateCard, EeeTaxiRateCardChange
from app.utils.clock import utcnow

SEEDED_BY = "seed: the code's figures, not yet saved from the Masters page"
PASSWORD_ROW = 1   # PWC's row also carries the masters edit password (Documents and the Pallia pages still ask for it)
HISTORY_LIMIT = 100


@dataclass(frozen=True)
class CardType:
    """What is particular to one client's card; everything else is shared below."""
    key: str                                    # its address: /api/eee-taxi/rate-cards/<key>
    rate_id: int                                # its row
    client: str                                 # the company as the MIS spells it
    model: type[BaseModel]                      # what the Masters page sends, checked
    default: Callable[[], Any]                  # the code's figures, for the seed
    load: Callable[[dict], Any] | None = None   # the row's JSON -> the card, when an older shape has to be read too
    dump: Callable[[Any], dict] | None = None   # the card -> the row's JSON
    accept: Callable[[Any], Any] | None = None  # what the page sent (``model``) -> the card, when they differ
    extras: Callable[[Any], dict] | None = None   # what its page needs beside the rates
    # A row that no longer passes the card's own rules is priced from the code's figures, with an error in the log,
    # instead of stopping the trip form of every client.
    falls_back: bool = False
    labels: dict[str, str] = field(default_factory=dict)   # a figure's name in the history, where the key reads badly

    def read(self, rates: dict) -> Any:
        return self.load(rates) if self.load else self.model.model_validate(rates)

    def write(self, card: Any) -> dict:
        return self.dump(card) if self.dump else card.model_dump(mode="json")


@lru_cache(maxsize=1)
def cards() -> dict[str, CardType]:
    """Every client's card by its key, in the order of the Masters page. Imported here and not at the top: the rate
    modules import this one."""
    from app.services import capgemini_rates, dalmia_rates, decathlon_rates, eee_taxi_rates, ey_rates, mongodb_rates
    modules = (eee_taxi_rates, ey_rates, mongodb_rates, capgemini_rates, dalmia_rates, decathlon_rates)
    return {module.CARD.key: module.CARD for module in modules}


# ── The row ─────────────────────────────────────────────────────────────────
def seed_card(db: Session, card: CardType) -> EeeTaxiRateCard:
    """The card's row, written from the code's figures when it is missing or empty. Two instances starting at once can
    both try the insert; the loser reads what the winner wrote."""
    row = db.get(EeeTaxiRateCard, card.rate_id)
    if row is not None and row.rates:
        return row
    figures = card.write(card.default())
    try:
        if row is None:
            row = EeeTaxiRateCard(id=card.rate_id, rates=figures, updated_by=SEEDED_BY, updated_at=utcnow())
            db.add(row)
        else:
            row.rates, row.updated_by, row.updated_at = figures, SEEDED_BY, utcnow()
        db.commit()
        logger.info("Rate card {} ({}) seeded from the code's figures", card.rate_id, card.client)
    except IntegrityError:
        db.rollback()
        row = db.get(EeeTaxiRateCard, card.rate_id)
    return row


def seed_rate_cards(db: Session) -> list[str]:
    """Every card that has no row yet, or an empty one, written from the code's figures. Run at startup."""
    seeded = []
    for card in cards().values():
        row = db.get(EeeTaxiRateCard, card.rate_id)
        if row is None or not row.rates:
            seed_card(db, card)
            seeded.append(card.client)
    return seeded


def read_card(db: Session, card: CardType) -> Any:
    """The card as its row holds it."""
    return _figures_of(card, seed_card(db, card).rates)


def read_cards(db: Session) -> dict[str, Any]:
    """Every client's card by the client, in one read of the rows. One whose row does not pass the card's own rules is
    left out, with an error in the log: the trips of the other clients must go on."""
    rows, found = {row.id: row for row in db.query(EeeTaxiRateCard)}, {}
    for card in cards().values():
        row = rows.get(card.rate_id)
        try:
            found[card.client] = _figures_of(card, (row if row is not None and row.rates else seed_card(db, card)).rates)
        except ValidationError as exc:
            logger.error("The saved {} rate card is not valid and is left out: {}", card.client, exc)
    return found


def _figures_of(card: CardType, rates: dict) -> Any:
    try:
        return card.read(rates)
    except ValidationError as exc:
        if not card.falls_back:
            raise
        logger.error("The saved {} rate card is not valid, using the code's figures: {}", card.client, exc)
        return card.default()


def card_response(db: Session, card: CardType) -> dict:
    """What the card's page is sent."""
    value, row = read_card(db, card), db.get(EeeTaxiRateCard, card.rate_id)
    password_row = db.get(EeeTaxiRateCard, PASSWORD_ROW)
    return {
        "client": card.client,
        "rates": card.write(value),
        "defaults": card.write(card.default()),
        **(card.extras(value) if card.extras else {}),
        "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() + "Z" if row.updated_at else None,
        "has_edit_password": bool(password_row and password_row.edit_password_hash),
    }


def save_card(db: Session, card: CardType, value: Any, editor: str) -> list[dict]:
    """The card saved, with its line of history in the same transaction. Returns what changed."""
    row = db.get(EeeTaxiRateCard, card.rate_id)
    if row is None:
        row = EeeTaxiRateCard(id=card.rate_id, rates={})
        db.add(row)
    before, after = _as_it_reads(card, row.rates), card.write(value)
    changes = differences(before, after, card.labels) if before else []
    now = utcnow()
    row.rates, row.updated_by, row.updated_at = after, editor, now
    db.add(EeeTaxiRateCardChange(rate_id=card.rate_id, saved_at=now, saved_by=editor, changes=changes, rates=after))
    db.commit()
    logger.info("{} rate card saved by {}: {} figures changed", card.client, editor, len(changes))
    return changes


def _as_it_reads(card: CardType, rates: dict | None) -> dict:
    """The row's figures in today's shape, so a card saved in an older one does not read as wholly changed."""
    if not rates:
        return {}
    try:
        return card.write(card.read(rates))
    except ValidationError:
        return rates


def history(db: Session, card: CardType) -> list[dict]:
    """The card's saves, newest first."""
    line = EeeTaxiRateCardChange
    rows = (db.query(line.saved_at, line.saved_by, line.changes).filter(line.rate_id == card.rate_id)
            .order_by(line.saved_at.desc(), line.id.desc()).limit(HISTORY_LIMIT))
    return [{"at": at.isoformat() + "Z", "by": by, "changes": changes} for at, by, changes in rows]


# ── What a save changed ─────────────────────────────────────────────────────
def differences(before: dict, after: dict, labels: dict[str, str] | None = None) -> list[dict]:
    """Every figure that differs, as ``{"what", "was", "now"}`` in words. A row of a list is known by its own name (a
    zone, a package, a route), so taking one out does not make every row under it read as changed. ``was`` is None for
    a row or a figure that is new, ``now`` is None for one taken out."""
    found: list[dict] = []
    _compare(before, after, "", labels or {}, found)
    return found


def _compare(was: Any, now: Any, what: str, labels: dict[str, str], found: list[dict]) -> None:
    if isinstance(was, dict) and isinstance(now, dict):
        for key in dict.fromkeys((*was, *now)):
            name = labels.get(key) or (key if what and not key.islower() else key.replace("_", " "))
            _compare(was.get(key), now.get(key), f"{what}, {name}" if what else name[:1].upper() + name[1:], labels, found)
    elif isinstance(was, list) and isinstance(now, list):
        old, new = ({_row_name(row): row for row in rows} for rows in (was, now))
        for name in dict.fromkeys((*old, *new)):
            if name in old and name in new:
                _compare(_figures(old[name]), _figures(new[name]), f"{what}: {name}", labels, found)
            else:
                found.append({"what": f"{what}: {name}", "was": _text(old[name]) if name in old else None,
                              "now": _text(new[name]) if name in new else None})
    elif not _same(was, now):
        found.append({"what": what, "was": None if was in (None, "") else _text(was), "now": None if now in (None, "") else _text(now)})


def _row_name(row: Any) -> str:
    if not isinstance(row, dict):
        return str(row)
    if "from_area" in row:
        return f"{row['from_area']} to {row['to_area']}"
    if "hours" in row and "kms" in row:
        return f"{row['hours']} hrs / {row['kms']} km"
    if "up_to_km" in row:
        return f"up to {_number(row['up_to_km'])} km"
    return str(row.get("name") or row.get("location") or row.get("zone") or row)


# The fields that name a row are in its name already.
_NAMING = {"from_area", "to_area", "hours", "kms", "up_to_km", "name", "location", "zone"}


def _figures(row: Any) -> Any:
    return {key: value for key, value in row.items() if key not in _NAMING} if isinstance(row, dict) else row


def _text(value: Any) -> str:
    """A figure, or a whole row's figures, as a person reads them: 'sedan 900, suv 1450'."""
    if isinstance(value, dict):
        flat = {k: v for key, item in _figures(value).items() for k, v in (item.items() if isinstance(item, dict) else [(key, item)])}
        return ", ".join(f"{key.replace('_', ' ')} {_number(item)}" for key, item in flat.items() if item not in (None, "")) or "in the list"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return _number(value)


def _number(value: Any) -> str:
    """'200.00' and '200' are one figure and read the same; anything that is not a number is left as it is."""
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return str(value)
    return format(number.normalize(), "f") if number.is_finite() else str(value)


def _same(was: Any, now: Any) -> bool:
    empty = (None, "")
    return (was in empty and now in empty) or (was not in empty and now not in empty and _number(was) == _number(now))
