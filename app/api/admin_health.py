"""Admin -> Health: the app's own state, for an admin alone (24 Dec 2026). See app/services/eee_taxi_health.py."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import eee_taxi_health as health
from app.services.auth import require_admin

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/health")
def read_health(_: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")) -> dict:
    """Requests by minute and by account, the slow ones, the database's stuck sessions, the pool, the crons."""
    return health.snapshot(db)
