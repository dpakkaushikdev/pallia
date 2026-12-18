"""The drivers' own logins (the user, 15 Dec 2026): an admin makes them, one at a time or for every Active driver
at once, with a password by the company's rule, readable by an admin and changeable by the admin or the driver.

The rule (the user, 15 Dec 2026: "keep password as first 3 letters caps DEE@ddmmyy"): the first three letters of
the driver's name in capitals, "@", and his date of birth as ddmmyy. Aman Mishra born 9 Jan 1998 is AMA@090198.
The e-mail is the one Truein holds for him. A driver with no e-mail, no date of birth, a name under three letters
or an e-mail another account already uses is listed as skipped, never guessed.
"""
from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import EeeTaxiUserGroup, User, UserRole
from app.services import eee_user_groups
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.utils.clock import utcnow

DRIVER_TYPE = "driver"


def rule_password(name: str, date_of_birth: str) -> str | None:
    """AMA@090198 for Aman Mishra born 09/01/1998; None when the name or the date cannot give one."""
    letters = re.sub(r"[^A-Za-z]", "", name or "")
    if len(letters) < 3:
        return None
    dob = (date_of_birth or "").strip()
    born = None
    for shape in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            born = datetime.strptime(dob[:10], shape)
            break
        except ValueError:
            continue
    if born is None:
        return None
    return f"{letters[:3].upper()}@{born.strftime('%d%m%y')}"


def driver_group(db: Session) -> EeeTaxiUserGroup | None:
    return next((group for group in eee_user_groups.all_groups(db) if group.name.strip().lower() == DRIVER_TYPE), None)


def login_of(db: Session, driver: DriverRow) -> User | None:
    return db.query(User).filter(User.driver_id == driver.truein_id).first() if driver.truein_id else None


def save_login(db: Session, driver: DriverRow, email: str, password: str, is_active: bool = True) -> User:
    """Make or change a driver's login. Raises ValueError with the reason when it cannot be made."""
    if not driver.truein_id:
        raise ValueError(f"{driver.name} has no Truein ID, so no login can be tied to him.")
    group = driver_group(db)
    if group is None:
        raise ValueError("The Driver user type is missing on the User Rights page. Add it first.")
    email = (email or "").lower().strip()
    if not email or "@" not in email:
        raise ValueError(f"{driver.name} needs an e-mail for his login.")
    if len(password or "") < 6:
        raise ValueError("The password needs 6 or more characters.")
    user = login_of(db, driver)
    other = db.query(User).filter(User.email == email).first()
    if other is not None and (user is None or other.id != user.id):
        raise ValueError(f"{email} is already another account's e-mail.")
    if user is None:
        user = User(email=email, role=UserRole.USER, permissions=to_permissions({}, group.id, dict(group.rights or {})),
                    driver_id=driver.truein_id)
        db.add(user)
    user.email, user.full_name, user.is_active = email, driver.name, is_active
    user.hashed_password, user.driver_password = get_password_hash(password), password
    user.updated_at = utcnow()
    db.flush()
    return user


def plan(db: Session) -> dict:
    """Every Active driver of the master without a login: who gets one and with what, and who is skipped and why."""
    logins = {user.driver_id for user in db.query(User).filter(User.driver_id.isnot(None))}
    emails = {user.email.lower() for user in db.query(User)}
    make, skipped, existing = [], [], 0
    for driver in get_driver_rows(db):
        if driver.status == "Deactive" or not driver.truein_id:
            continue
        if driver.truein_id in logins:
            existing += 1
            continue
        email = (driver.email or "").lower().strip()
        password = rule_password(driver.name, driver.date_of_birth)
        reason = (None if email and "@" in email else "No e-mail in Truein") or \
            (None if password else ("No date of birth in Truein" if not (driver.date_of_birth or "").strip() else "The name has fewer than three letters")) or \
            ("The e-mail is already another account's" if email in emails else None)
        if reason:
            skipped.append({"driver_id": driver.driver_id, "truein_id": driver.truein_id, "name": driver.name, "email": email, "reason": reason})
            continue
        emails.add(email)   # two drivers with the same e-mail in Truein: the second is skipped
        make.append({"driver_id": driver.driver_id, "truein_id": driver.truein_id, "name": driver.name, "email": email, "password": password})
    return {"make": make, "skipped": skipped, "existing": existing, "rule": "First three letters of the name in capitals, @, date of birth as ddmmyy"}


def create_all(db: Session) -> dict:
    """Make the logins the plan lists. Each is saved on its own, so one that fails does not stop the rest."""
    planned = plan(db)
    drivers = {driver.driver_id: driver for driver in get_driver_rows(db)}
    made, failed = [], []
    for item in planned["make"]:
        try:
            save_login(db, drivers[item["driver_id"]], item["email"], item["password"])
            made.append(item)
        except ValueError as exc:
            failed.append({**item, "reason": str(exc)})
    db.commit()
    return {"made": made, "skipped": planned["skipped"] + failed, "existing": planned["existing"]}
