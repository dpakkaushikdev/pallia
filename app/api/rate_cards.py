"""The rate cards' endpoints, one set for every client (Q-9, 24 Dec 2026): read, save and the history of the saves.

A client is a ``CardType`` in ``app/services/rate_cards.py``; nothing here names one, except ``FORMER``: the address each
card had before, which a page left open in someone's browser still asks.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import eee_taxi_masters_summary as masters
from app.services.auth import require_permission
from app.services.rate_cards import CardType, card_response, cards, history, save_card

router = APIRouter(prefix="/api/eee-taxi", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
FORMER = {"/rates": "pwc", "/ey/rates": "ey", "/mis/mongodb-rates": "mongo", "/mis/capgemini-rates": "capgemini",
          "/mis/dalmia-rates": "dalmia", "/mis/decathlon-rates": "decathlon"}


class CardIn(BaseModel):
    """The card as its page holds it. An older page also sends ``edit_password``; it is ignored since 18 Dec 2026."""
    rates: dict


def _card(key: str) -> CardType:
    card = cards().get(key)
    if card is None:
        raise HTTPException(404, "There is no such rate card.")
    return card


@router.get("/rate-cards/{key}")
def read_rates(key: str, figures: bool = False, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")) -> dict:
    """``figures``: the card's page asks for its strip in the same request (Q-15): the month's trips of its client."""
    reply = card_response(db, _card(key))
    return masters.beside(db, user, key, reply) if figures else reply


@router.put("/rate-cards/{key}")
def update_rates(key: str, body: CardIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")) -> dict:
    card = _card(key)
    try:
        sent = card.model.model_validate(body.rates)
    except ValidationError as exc:   # answered as FastAPI answers a body it checked itself
        raise RequestValidationError([{**error, "loc": ("body", "rates", *error["loc"])}
                                      for error in exc.errors(include_url=False)]) from exc
    save_card(db, card, card.accept(sent) if card.accept else sent, user.email)
    return card_response(db, card)


@router.get("/rate-cards/{key}/history")
def read_history(key: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")) -> dict:
    """The card's saves, newest first: who, when and what changed."""
    card = _card(key)
    return {"client": card.client, "saves": history(db, card)}


def _add_former(path: str, key: str) -> None:
    @router.get(path, include_in_schema=False)
    def read_former(user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")) -> dict:
        return read_rates(key, False, user, db)

    @router.put(path, include_in_schema=False)
    def update_former(body: CardIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")) -> dict:
        return update_rates(key, body, user, db)


for _path, _key in FORMER.items():
    _add_former(_path, _key)
