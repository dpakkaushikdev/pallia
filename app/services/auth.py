from __future__ import annotations

from datetime import timedelta

from loguru import logger
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User, UserRole
from app.services import eee_rights
from app.utils.clock import utcnow

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 480


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(data: dict[str, Any], expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = utcnow() + (expires_delta or timedelta(minutes=settings.auth_token_expire_minutes))
    to_encode["exp"] = expire
    return jwt.encode(to_encode, settings.auth_jwt_secret, algorithm=ALGORITHM)


def get_current_user_optional(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User | None:
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.auth_jwt_secret, algorithms=[ALGORITHM])
        email: str | None = payload.get("sub")
        if not email:
            return None
    except JWTError:
        return None
    user = get_user_by_email(db, email)
    if user is None or not user.is_active:
        return None
    return user


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.query(User).filter(User.email == email).one_or_none()


LOCK_AFTER = 8          # wrong passwords in a row that lock an account
LOCK_MINUTES = 15


class AccountLocked(Exception):
    """The account has had LOCK_AFTER wrong passwords in a row; ``minutes`` is how long it stays locked."""

    def __init__(self, minutes: int):
        super().__init__(f"Too many wrong passwords. Try again in {minutes} minute{'s' if minutes != 1 else ''}.")
        self.minutes = minutes


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    """The user for a right password; None for a wrong one or an unknown or switched-off account. Wrong passwords
    are counted on the account and LOCK_AFTER in a row lock it for LOCK_MINUTES (18 Dec 2026: the drivers' passwords
    follow a known rule, so guessing had to be slowed down); a lock is told apart from a wrong password so the
    person knows to wait, but an unknown e-mail still reads as wrong credentials."""
    user = get_user_by_email(db, email.lower().strip())
    if not user or not user.is_active:
        return None
    now = utcnow()
    if user.locked_until and user.locked_until > now:
        raise AccountLocked(max(1, int((user.locked_until - now).total_seconds() + 59) // 60))
    if not verify_password(password, user.hashed_password):
        user.failed_logins = (user.failed_logins or 0) + 1
        if user.failed_logins >= LOCK_AFTER:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
            logger.warning("Account {} locked for {} minutes after {} wrong passwords", user.email, LOCK_MINUTES, LOCK_AFTER)
        db.commit()
        return None
    if user.failed_logins or user.locked_until:
        user.failed_logins, user.locked_until = 0, None
    return user


def get_current_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_exception
    try:
        payload = jwt.decode(token, settings.auth_jwt_secret, algorithms=[ALGORITHM])
        email: str | None = payload.get("sub")
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    user = get_user_by_email(db, email)
    if user is None or not user.is_active:
        raise credentials_exception
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")
    return current_user


def require_admin(current_user: User = Depends(get_current_active_user)) -> User:
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required")
    return current_user


def require_permission(module: str):
    """Dependency factory: allow admins through unconditionally; check permissions list for regular users."""
    def _check(current_user: User = Depends(get_current_active_user)) -> User:
        if current_user.role == UserRole.ADMIN:
            return current_user
        if module == "eee_taxi" and current_user.business != "eee_taxi":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account belongs to Pallia, not EEE-Taxi.")
        if module in {"billing", "tracking", "accounts", "others"} and current_user.business == "eee_taxi":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account belongs to EEE-Taxi, not Pallia.")
        perms = current_user.permissions or []
        if module == "eee_hr" and "eee_taxi" in perms and eee_rights.has_own_rights(perms):
            return current_user   # rights by page: check_eee_right decides, page by page (a type can gain HR later)
        if module not in perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You do not have access to the '{module}' module.",
            )
        return current_user
    return _check


def require_any_permission(modules: list[str]):
    """Allow admins or users who belong to at least one listed business module."""
    allowed = set(modules)

    def _check(current_user: User = Depends(get_current_active_user)) -> User:
        if current_user.role == UserRole.ADMIN:
            return current_user
        if current_user.business == "eee_taxi":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account belongs to EEE-Taxi, not Pallia.")
        if allowed.intersection(current_user.permissions or []):
            return current_user
        names = " or ".join(f"'{module}'" for module in modules)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have access to {names}.",
        )

    return _check


def check_eee_right(request: Request, current_user: User = Depends(get_current_active_user),
                    db: Session = Depends(get_db)) -> None:
    """Every EEE-Taxi request: the user needs the right on its page (app/services/eee_rights.py)."""
    from app.models import EeeTaxiDriverEntry
    from app.services import eee_user_groups

    if current_user.role == UserRole.ADMIN:
        return
    # A driver's own login opens the driver's own pages (/api/eee-taxi/me) and nothing else of the business.
    if current_user.driver_id and not request.url.path.startswith("/api/eee-taxi/me"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="A driver's login opens his own pages only.")

    def entry_section(entry_id: str) -> str | None:
        row = db.get(EeeTaxiDriverEntry, entry_id)
        return None if row is None else (row.section or "")

    try:
        need = eee_rights.required(request.method, request.url.path, request.query_params.get("section"), entry_section)
    except LookupError as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(error)) from error
    if need is None:
        return
    pages, act = need
    if not eee_rights.allowed(eee_user_groups.rights_for(db, current_user), pages, act):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=eee_rights.refusal(pages, act))
