"""The masters edit password: set, change, reset and check it.

No rate card or other master asks for it since 18 Dec 2026 (rights by page decide); the Documents tab still does before a
saved entry is changed, and so do the Pallia verification pages. The rate cards are ``app/api/rate_cards.py``.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services.auth import (
    get_password_hash,
    require_admin,
    require_permission,
    verify_password,
)
from app.services.eee_taxi_rates import get_edit_password_hash, set_edit_password_hash

router = APIRouter(prefix="/api/eee-taxi/rates", tags=["eee-taxi"])

_MIN_PASSWORD = 6

_eee_user = require_permission("eee_taxi")


class UnlockIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class PasswordIn(BaseModel):
    current_password: str = Field(default="", max_length=128)
    new_password: str = Field(min_length=_MIN_PASSWORD, max_length=128)


def check_edit_password(db: Session, password: str, user: User) -> None:
    """Raise unless ``password`` is the masters edit password.

    The masters themselves no longer ask for it (the user, 18 Dec 2026: "no need to keep any password on master
    just user based access and all access to admin"): each master page's own See/Add/Edit/Delete decides, and an
    admin has every right. It is still what the Documents tab asks before a saved entry is changed, and what the
    Pallia verification pages use, so the password routes below stay.
    """
    stored = get_edit_password_hash(db)
    if not stored:
        raise HTTPException(status.HTTP_409_CONFLICT, "Set a masters edit password first.")
    if not verify_password(password, stored):
        logger.warning("Wrong masters edit password entered by {}", user.email)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Wrong masters edit password.")


@router.post("/unlock")
def unlock(body: UnlockIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")) -> dict:
    check_edit_password(db, body.password, user)
    return {"ok": True}


@router.post("/password")
def set_password(body: PasswordIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")) -> dict:
    """Set the edit password the first time, or change it (needs the current one)."""
    if get_edit_password_hash(db):
        check_edit_password(db, body.current_password, user)
    set_edit_password_hash(db, get_password_hash(body.new_password))
    logger.info("Masters edit password set by {}", user.email)
    return {"ok": True}


@router.post("/password/reset")
def reset_password(body: PasswordIn, admin: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")) -> dict:
    """Admin recovery path when the shared Masters edit password is forgotten."""
    set_edit_password_hash(db, get_password_hash(body.new_password))
    logger.warning("Masters edit password reset by admin {}", admin.email)
    return {"ok": True}
