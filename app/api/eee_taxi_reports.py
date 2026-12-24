"""EEE-Taxi -> Reports -> Business dashboard (24 Dec 2026). The work is in ``app.services.eee_taxi_business``.

Every EEE-Taxi office account may read the reports (the user, 24 Dec 2026: "Dashboard and Reports should be for all"),
so these are OPEN in ``eee_rights._RULES``. A driver's own login is refused, as it is everywhere but his own pages.
"""
import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import eee_rights, eee_user_groups
from app.services import eee_taxi_business as business
from app.services.auth import require_permission
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_salary import XLSX_MEDIA_TYPE

router = APIRouter(prefix="/api/eee-taxi/reports", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


def _sees_photos(db: Session, user: User) -> bool:
    """Whether the driver photo route would answer this user: a face is offered only to whoever may fetch it."""
    need = eee_rights.required("GET", "/api/eee-taxi/drivers/photos/x", None, lambda _id: None)
    return need is None or eee_rights.allowed(eee_user_groups.rights_for(db, user), *need)


@router.get("/business")
def read_business(months: str = Query(default="", max_length=80, description="2026-11,2026-12"),
                  year: int | None = Query(default=None, ge=2000, le=2100),
                  user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")) -> Response:
    asked = list(dict.fromkeys(part.strip() for part in months.split(",") if part.strip()))
    if len(asked) > business.MAX_MONTHS:
        raise HTTPException(400, f"Ask for {business.MAX_MONTHS} months at most at a time.")
    try:
        for month in asked:
            business.month_start(month)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    found = business.business(db, asked, year, photo_ids(db) if asked and _sees_photos(db, user) else {})
    # Written straight to text: FastAPI's encoder would walk every one of a hundred thousand small numbers.
    return Response(json.dumps(found, separators=(",", ":"), ensure_ascii=False), media_type="application/json",
                    headers={"Cache-Control": "no-store"})


Text = Annotated[str, Field(max_length=400)]
Cell = Annotated[str, Field(max_length=300)] | int | float | None


class SheetIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    columns: list[tuple[Annotated[str, Field(max_length=80)], Annotated[str, Field(max_length=12)]]] = Field(min_length=1, max_length=30)
    rows: list[list[Cell]] = Field(max_length=3000)


class ExportIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    period: str = Field(default="", max_length=60)
    about: list[tuple[Text, Text]] = Field(default=[], max_length=30)
    sheets: list[SheetIn] = Field(min_length=1, max_length=16)


@router.post("/business/export")
def export_business(body: ExportIn, _: User = Depends(_eee_user)) -> Response:
    """The tables the page shows, with its filters, as one workbook."""
    for sheet in body.sheets:
        if any(len(row) != len(sheet.columns) for row in sheet.rows):
            raise HTTPException(400, f"A row of '{sheet.name}' does not fit its columns.")
    named = "".join(ch if ch.isalnum() else "_" for ch in body.period).strip("_") or "report"
    return Response(business.tables_workbook(body.title, body.about, [sheet.model_dump() for sheet in body.sheets]),
                    media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="Business_Dashboard_{named}.xlsx"'})
