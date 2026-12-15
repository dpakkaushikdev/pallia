"""Where each driver's phone last was (the user, 15 Dec 2026: a driver's home is to show his current location).

Truein keeps no place with a punch, so the place comes from the driver's own phone: his login sends the phone's
position each time he opens the app (with his leave, asked once by the phone), and the office reads it on the
Driver master. One row a driver, the last position only; nothing is kept of where he was before.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import EeeTaxiDriverLocation
from app.services.eee_taxi_mis import id_key


def save(db: Session, driver_id: str, lat: float, lng: float, accuracy_m: float | None = None) -> EeeTaxiDriverLocation:
    """Keep the driver's position now. Raises ValueError when it is not a place on earth."""
    if not (-90 <= lat <= 90) or not (-180 <= lng <= 180):
        raise ValueError("That is not a place on earth.")
    if lat == 0 and lng == 0:
        raise ValueError("The phone gave no position.")
    key = id_key(driver_id)
    row = db.get(EeeTaxiDriverLocation, key)
    if row is None:
        row = EeeTaxiDriverLocation(driver_key=key, driver_id=driver_id)
        db.add(row)
    row.driver_id, row.lat, row.lng = driver_id, round(float(lat), 6), round(float(lng), 6)
    row.accuracy_m = max(0, min(int(round(accuracy_m or 0)), 100_000))
    row.at = datetime.utcnow()
    db.flush()
    return row


def response(row: EeeTaxiDriverLocation | None) -> dict | None:
    if row is None:
        return None
    return {"lat": row.lat, "lng": row.lng, "accuracy_m": row.accuracy_m, "at": row.at.isoformat(timespec="seconds") + "Z",
            "map_url": f"https://www.google.com/maps?q={row.lat},{row.lng}"}


def of(db: Session, driver_id: str) -> dict | None:
    return response(db.get(EeeTaxiDriverLocation, id_key(driver_id)))


def by_driver(db: Session) -> dict[str, dict]:
    """Every driver's last position, by the Truein ID as the row carries it (the master's spelling)."""
    return {row.driver_id: response(row) for row in db.query(EeeTaxiDriverLocation)}
