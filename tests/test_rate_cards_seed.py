"""The six rate cards live in the database and nowhere else (24 Dec 2026): the code's figures are a seed written once,
and every reader prices from the row. Before this, five of the six cards on live were priced from the code because
nobody had ever pressed Save on their master."""
from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import EeeTaxiRateCard
from app.services.capgemini_rates import CAPGEMINI_RATE_ID, get_capgemini_rates
from app.services.dalmia_rates import DALMIA_RATE_ID, DalmiaRates, get_dalmia_rates, save_dalmia_rates
from app.services.decathlon_rates import DECATHLON_RATE_ID, get_decathlon_rates
from app.services.eee_taxi_rates import get_rate_card
from app.services.ey_rates import EY_RATE_ID, get_ey_rates
from app.services.mongodb_rates import MONGODB_RATE_ID, get_mongodb_rates
from app.services.rate_cards import SEEDED_BY, seed_rate_cards

ALL = (1, EY_RATE_ID, MONGODB_RATE_ID, CAPGEMINI_RATE_ID, DALMIA_RATE_ID, DECATHLON_RATE_ID)


def _wipe():
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        db.query(EeeTaxiRateCard).delete()
        db.commit()


def test_starting_the_app_writes_every_card_once_and_marks_it_as_the_seed():
    _wipe()
    with TestClient(app):   # the lifespan runs init_db, which seeds
        pass
    with SessionLocal() as db:
        rows = {row.id: row for row in db.query(EeeTaxiRateCard)}
        assert set(rows) == set(ALL)
        assert all(row.rates for row in rows.values())
        assert all(row.updated_by == SEEDED_BY for row in rows.values())
        assert seed_rate_cards(db) == [], "a second start must not write again"


def test_a_reader_prices_from_the_row_and_a_change_on_the_master_is_what_it_reads():
    _wipe()
    with SessionLocal() as db:
        assert get_dalmia_rates(db).night_charge == DalmiaRates().night_charge   # seeded on first read, same figures
        changed = get_dalmia_rates(db).model_copy(update={"night_charge": Decimal("250")})
        save_dalmia_rates(db, changed, "hr@eeetaxi.com")
    with SessionLocal() as db:
        assert get_dalmia_rates(db).night_charge == Decimal("250")
        row = db.get(EeeTaxiRateCard, DALMIA_RATE_ID)
        assert row.updated_by == "hr@eeetaxi.com"


def test_every_card_reads_what_its_row_holds_after_a_first_read_on_an_empty_database():
    _wipe()
    with SessionLocal() as db:
        get_rate_card(db), get_ey_rates(db), get_mongodb_rates(db), get_capgemini_rates(db), get_dalmia_rates(db), get_decathlon_rates(db)
    with SessionLocal() as db:
        assert {row.id for row in db.query(EeeTaxiRateCard) if row.rates} == set(ALL)
