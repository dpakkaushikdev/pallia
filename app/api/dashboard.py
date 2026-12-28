from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Integer, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ExternalApiEvent, User
from app.schemas import (
    ExternalApiDayStatOut,
    ExternalApiStatOut,
    ExternalApiSummaryOut,
)
from app.services.auth import require_right
from app.services.eee_rights import SEE

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/external-apis", response_model=ExternalApiSummaryOut)
def external_api_summary(
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    db: Session = Depends(get_db, scope="function"),
    _: User = Depends(require_right(("api.dashboard",), SEE)),
) -> ExternalApiSummaryOut:
    if date_to is None:
        date_to = date.today()
    if date_from is None:
        date_from = date_to - timedelta(days=6)

    from_dt = datetime.combine(date_from, datetime.min.time())
    to_dt = datetime.combine(date_to, datetime.max.time())

    # Per-API stats
    api_rows = db.execute(
        select(
            ExternalApiEvent.api_name,
            ExternalApiEvent.model,
            func.count().label("total"),
            func.sum(func.cast(ExternalApiEvent.success, Integer)).label("ok"),
            func.avg(ExternalApiEvent.duration_ms).label("avg_ms"),
            func.sum(ExternalApiEvent.charge_amount).label("charged"),
        )
        .where(ExternalApiEvent.created_at >= from_dt)
        .where(ExternalApiEvent.created_at <= to_dt)
        .group_by(ExternalApiEvent.api_name, ExternalApiEvent.model)
        .order_by(func.count().desc())
    ).all()

    by_api = [
        ExternalApiStatOut(
            api_name=r.api_name,
            model=r.model,
            total_calls=r.total,
            successful=int(r.ok or 0),
            failed=r.total - int(r.ok or 0),
            avg_duration_ms=int(r.avg_ms) if r.avg_ms else None,
            estimated_charged=float(r.charged or 0),
        )
        for r in api_rows
    ]

    # Per-day counts
    all_days = []
    d = date_from
    while d <= date_to:
        all_days.append(d)
        d += timedelta(days=1)

    day_rows = db.execute(
        select(
            func.date(ExternalApiEvent.created_at).label("day"),
            func.count().label("cnt"),
        )
        .where(ExternalApiEvent.created_at >= from_dt)
        .where(ExternalApiEvent.created_at <= to_dt)
        .group_by("day").order_by("day")
    ).all()
    day_map = {str(r.day): r.cnt for r in day_rows}
    by_day = [ExternalApiDayStatOut(date=str(d), count=day_map.get(str(d), 0)) for d in all_days]

    # 20 most recent calls
    recent_rows = db.execute(
        select(ExternalApiEvent)
        .where(ExternalApiEvent.created_at >= from_dt)
        .where(ExternalApiEvent.created_at <= to_dt)
        .order_by(ExternalApiEvent.created_at.desc())
        .limit(20)
    ).scalars().all()
    recent = [
        {
            "id": r.id,
            "api_name": r.api_name,
            "model": r.model,
            "success": r.success,
            "duration_ms": r.duration_ms,
            "error_message": r.error_message,
            "charge_amount": float(r.charge_amount) if r.charge_amount is not None else None,
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        }
        for r in recent_rows
    ]

    user_rows = db.execute(
        select(
            User.email,
            User.full_name,
            func.count(ExternalApiEvent.id).label("total"),
            func.sum(func.cast(ExternalApiEvent.success, Integer)).label("ok"),
            func.sum(ExternalApiEvent.charge_amount).label("charged"),
        )
        .join(User, User.id == ExternalApiEvent.user_id)
        .where(ExternalApiEvent.api_name == "surepass")
        .where(ExternalApiEvent.created_at >= from_dt)
        .where(ExternalApiEvent.created_at <= to_dt)
        .group_by(User.id, User.email, User.full_name)
        .order_by(func.count(ExternalApiEvent.id).desc())
    ).all()
    by_user = [
        {"email": r.email, "full_name": r.full_name, "total_calls": r.total,
         "successful": int(r.ok or 0), "failed": r.total - int(r.ok or 0),
         "estimated_charged": float(r.charged or 0)}
        for r in user_rows
    ]

    return ExternalApiSummaryOut(by_api=by_api, by_day=by_day, recent=recent, by_user=by_user)

