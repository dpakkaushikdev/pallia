"""The Expense master (EEE-Taxi -> Masters; ``app.services.eee_taxi_expense_master``): the sub-categories an expense can
be for. Adding one is the Add tick; changing or deleting one is the super admin's (the user, 28 Dec 2026)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EeeTaxiExpenseHead, User
from app.services import eee_taxi_expense_master as master
from app.services.auth import require_permission, require_super

router = APIRouter(prefix="/api/eee-taxi/expense-master", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


def _head(db: Session, head_id: str) -> EeeTaxiExpenseHead:
    head = db.get(EeeTaxiExpenseHead, head_id)
    if head is None:
        raise HTTPException(404, "This sub-category is no longer in the master: it was deleted since this page was opened.")
    return head


def _kept(db: Session, work) -> dict:
    try:
        work()
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    except IntegrityError as exc:       # the same name added twice at the same moment
        db.rollback()
        raise HTTPException(400, "That name is already in the master, under the same category.") from exc
    return master.page(db)


@router.get("")
def read(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return master.page(db)


@router.post("", status_code=201)
def add(data: master.HeadIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return _kept(db, lambda: master.add(db, data, user.email))


@router.put("/{head_id}")
def change(head_id: str, data: master.HeadIn, user: User = Depends(require_super), db: Session = Depends(get_db, scope="function")):
    head = _head(db, head_id)
    return _kept(db, lambda: master.change(db, head, data, user.email))


@router.delete("/{head_id}")
def remove(head_id: str, _: User = Depends(require_super), db: Session = Depends(get_db, scope="function")):
    head = _head(db, head_id)
    return _kept(db, lambda: master.remove(db, head))
