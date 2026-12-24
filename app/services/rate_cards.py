"""The six rate cards live in the database and nowhere else (24 Dec 2026).

Until this day each card's reader fell back to the figures written in its module when its row was missing or empty, and
on live only PWC's row had ever been saved (7 Oct 2026): EY, MongoDB, Capgemini, Dalmia and Decathlon were priced from
the code, and a change in the code moved live fares for those five while the same change did nothing for PWC. The user,
24 Dec 2026: "is this the right way to do that i change something in master and it changes variable in code?" It was
not. Now the code's figures are a **seed, written once into the row** -- at startup (``init_db``) and, for a database
the app has not started on, the first time a card is read -- and every reader prices from the row. The seed is never
read again: a rate changes on the Masters page, or not at all.

``updated_by`` of a seeded row is ``SEEDED_BY``, so the Masters page says the card still carries the code's figures
until somebody saves it.
"""
from __future__ import annotations

from typing import Callable

from loguru import logger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import EeeTaxiRateCard
from app.utils.clock import utcnow

SEEDED_BY = "seed: the code's figures, not yet saved from the Masters page"


def _defaults() -> dict[int, tuple[str, Callable[[], dict]]]:
    """Each card's row id, its client and the JSON its own save would write for the code's figures. Imported here and
    not at the top: the rate modules import this one."""
    from app.services.capgemini_rates import CAPGEMINI_RATE_ID, CapgeminiRates
    from app.services.dalmia_rates import DALMIA_RATE_ID, DalmiaRates
    from app.services.decathlon_rates import DECATHLON_RATE_ID, DecathlonRates
    from app.services.eee_taxi_rates import DEFAULT_RATE_CARD, rate_card_to_dict
    from app.services.ey_rates import EY_RATE_ID, EyRateCard
    from app.services.mongodb_rates import MONGODB_RATE_ID, MongoRateList
    return {
        1: ("PWC", lambda: rate_card_to_dict(DEFAULT_RATE_CARD)),
        EY_RATE_ID: ("EY", lambda: EyRateCard().model_dump(mode="json")),
        MONGODB_RATE_ID: ("MongoDB", lambda: MongoRateList().model_dump(mode="json")),
        CAPGEMINI_RATE_ID: ("Capgemini", lambda: CapgeminiRates().model_dump(mode="json")),
        DALMIA_RATE_ID: ("Dalmia", lambda: DalmiaRates().model_dump(mode="json")),
        DECATHLON_RATE_ID: ("Decathlon", lambda: DecathlonRates().model_dump(mode="json")),
    }


def seed_card(db: Session, rate_id: int) -> EeeTaxiRateCard:
    """The row for one card, written from the code's figures when it is missing or empty. Two instances starting at
    once can both try the insert; the loser reads what the winner wrote."""
    row = db.get(EeeTaxiRateCard, rate_id)
    if row is not None and row.rates:
        return row
    client, default = _defaults()[rate_id]
    try:
        if row is None:
            row = EeeTaxiRateCard(id=rate_id, rates=default(), updated_by=SEEDED_BY, updated_at=utcnow())
            db.add(row)
        else:
            row.rates, row.updated_by, row.updated_at = default(), SEEDED_BY, utcnow()
        db.commit()
        logger.info("Rate card {} ({}) seeded from the code's figures", rate_id, client)
    except IntegrityError:
        db.rollback()
        row = db.get(EeeTaxiRateCard, rate_id)
    return row


def seed_rate_cards(db: Session) -> list[str]:
    """Every card that has no row yet, or an empty one, written from the code's figures. Run at startup."""
    seeded = []
    for rate_id, (client, _) in _defaults().items():
        row = db.get(EeeTaxiRateCard, rate_id)
        if row is None or not row.rates:
            seed_card(db, rate_id)
            seeded.append(client)
    return seeded


def card_rates(db: Session, rate_id: int) -> dict:
    """What the card's row holds, seeding it first if the app has never written it."""
    return seed_card(db, rate_id).rates
