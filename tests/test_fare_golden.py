"""The golden fare corpus (Q-1, 24 Dec 2026): real MIS trips, frozen with their billed fares and the six rate cards as
they stood, and the engines must still give every fare they gave on the day of the freeze.

``tests/fixtures/fare_golden.json`` is written by ``python -m scripts.extract_fare_golden`` (read-only against live).
A trip marked ``agrees`` is one the engine reproduced that day; those are asserted here, client by client, so a change
to a rate module, the quote dispatcher or the rental calculator that moves one real fare fails with the trip named.
A trip the engine did not reproduce (a fare typed by hand, an outstation, a zone not on the card) is kept for the record
and not asserted. Refresh the file only when a rate card has legitimately changed, and compare the summary counts
before and after: a refresh re-freezes whatever the engine gives, so it can hide a regression as easily as record one.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.extract_fare_golden import CLIENTS, INPUTS, RATE_ROWS, price

FIXTURE = Path(__file__).parent / "fixtures" / "fare_golden.json"
GOLDEN = json.loads(FIXTURE.read_text(encoding="utf-8"))
# What a row may carry: the engine's inputs and the record of the freeze, and nothing personal.
ALLOWED_KEYS = set(INPUTS) | {"id", "date", "company", "trip_type_inferred", "direction", "billed", "engine", "note", "agrees"}


@pytest.fixture(scope="module", autouse=True)
def frozen_rate_cards():
    """The six rate cards as they were on the day of the freeze, put back afterwards so no other module reads them."""
    from app.database import Base, SessionLocal, engine
    from app.models import EeeTaxiRateCard
    Base.metadata.create_all(bind=engine)   # this module opens no TestClient, so the tables may not exist yet
    before: dict[int, dict | None] = {}
    with SessionLocal() as db:
        for rate_id, entry in GOLDEN["rate_cards"].items():
            row = db.get(EeeTaxiRateCard, int(rate_id))
            before[int(rate_id)] = None if row is None else row.rates
            if row is None:
                row = EeeTaxiRateCard(id=int(rate_id), rates={})
                db.add(row)
            row.rates = entry["rates"] or {}
        db.commit()
    yield
    with SessionLocal() as db:
        for rate_id, rates in before.items():
            row = db.get(EeeTaxiRateCard, rate_id)
            if row is not None:
                row.rates = rates if rates is not None else {}
        db.commit()


def _rows(company: str, agreeing: bool = True) -> list[dict]:
    return [row for row in GOLDEN["trips"] if row["company"] == company and row["agrees"] == agreeing]


def test_the_corpus_is_real_sized_and_carries_nothing_personal():
    assert set(GOLDEN["rate_cards"]) == {str(rate_id) for rate_id in RATE_ROWS.values()}
    # An empty card is a real state: on 24 Dec 2026 only PWC's row had ever been saved on live, and the other five clients
    # ran on the code's own defaults. The corpus guards those defaults then, and the seed above writes {} for them.
    assert len(GOLDEN["trips"]) >= 2000
    for company in CLIENTS:
        assert len(_rows(company)) >= 200, f"{company} has fewer than 200 agreeing trips to guard the engine with"
    stray = {key for row in GOLDEN["trips"] for key in row} - ALLOWED_KEYS
    assert not stray, f"the corpus carries fields the engine does not read: {sorted(stray)}"


@pytest.mark.parametrize("company", CLIENTS)
def test_the_engine_still_gives_every_fare_it_gave_on_the_day_of_the_freeze(company):
    from app.database import SessionLocal
    moved = []
    with SessionLocal() as db:
        for row in _rows(company):
            fare, note = price(db, row)
            if fare is None or fare.quantize(Decimal("0.01")) != Decimal(row["billed"]).quantize(Decimal("0.01")):
                moved.append(f"{row['id']} {row['date']} billed {row['billed']}, now {fare} ({note})")
    assert not moved, f"{len(moved)} of {len(_rows(company))} {company} fares moved:\n" + "\n".join(moved[:8])


@pytest.mark.parametrize("company", CLIENTS)
def test_the_summary_in_the_file_matches_its_rows(company):
    """The counts printed at the freeze are what the rows say, so a hand edit of the file cannot misreport the gap."""
    summary = GOLDEN["summary"][company]
    rows = [row for row in GOLDEN["trips"] if row["company"] == company]
    assert summary["trips"] == len(rows)
    assert summary["agree"] == len(_rows(company))
    assert summary["no_fare"] == sum(1 for row in rows if row["engine"] is None)
