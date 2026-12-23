"""An office user's own notifications (18 Dec 2026): the accounts side's expenses to clear, a branch's expenses
cleared or rejected. Each account reads and marks its own and nothing else; a driver's notes are on his own pages
(``eee_taxi_driver_portal``)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import eee_taxi_notifications as notes
from app.services.auth import require_permission

router = APIRouter(prefix="/api/eee-taxi/notifications", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


@router.get("")
def mine(user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return {"unseen": notes.unseen_user(db, user.id), "notes": notes.for_user(db, user.id)}


@router.post("/seen")
def seen(user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    count = notes.mark_seen_user(db, user.id)
    db.commit()
    return {"seen": count}
