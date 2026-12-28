from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User, UserRole
from app.models import EeeTaxiUserGroup
from app.services import eee_rights, eee_user_groups
from app.services import eee_taxi_driver_logins as driver_logins
from app.schemas import TokenOut, UserCreateIn, UserLoginIn, UserOut, UserUpdateIn, ALL_MODULES
from app.services.auth import (
    AccountLocked,
    authenticate_user,
    create_access_token,
    get_current_active_user,
    get_current_user_optional,
    get_password_hash,
    require_admin,
    verify_password,
)
from app.utils.clock import utcnow

router = APIRouter(prefix="/api/auth", tags=["auth"])
# The three modules that are not EEE-Taxi, each granted on its own (the user, 19 Dec 2026: "all are
# just modules"). "api" was "others" until that day, after the empty Others tab it was named for;
# "tracking" and "api_dashboard" went with the pages they stood for. Keep this list and
# USER_PALLIA_MODULES in app/static/index.html the same.
PALLIA_MODULES = {"billing", "accounts", "api"}
EEE_MODULES = {"eee_taxi", "eee_hr"}


def _checked_password(password: str) -> str:
    """A password is saved exactly as typed, so a space in it (a mobile number typed '90000 00001', or one copied
    along at the end) locks the user out when it is not typed again at sign-in."""
    if any(char.isspace() for char in password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="The password cannot have a space in it. Type it without spaces.")
    return password


def _out(user: User, db: Session, groups: dict[str, EeeTaxiUserGroup] | None = None) -> UserOut:
    """The user with their EEE-Taxi type and rights by page worked out, for the sidebar and the Users page."""
    out = UserOut.model_validate(user)
    if user.role == UserRole.ADMIN:
        return out.model_copy(update={"rights": eee_rights.rights_of(user)})
    if user.business != "eee_taxi":
        return out
    group_id = eee_rights.group_id_of(user.permissions)
    group = (groups.get(group_id) if groups is not None else db.get(EeeTaxiUserGroup, group_id)) if group_id else None
    return out.model_copy(update={
        "rights": eee_rights.rights_of(user, dict(group.rights or {}) if group else None),
        "group_id": group.id if group else None, "group_name": group.name if group else None,
        "extra": eee_rights.own_ticks(user.permissions) if eee_rights.has_own_rights(user.permissions) else {},
    })


def _eee_permissions(db: Session, rights: dict[str, str] | None, group_id: str | None) -> list[str]:
    """The stored list of an EEE-Taxi user: a type with the ticks beyond it, or the ticks alone."""
    group = db.get(EeeTaxiUserGroup, group_id) if group_id else None
    if group_id and group is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This user type is no longer there. Choose another.")
    try:
        return eee_rights.to_permissions(rights or {}, group.id if group else None, group.rights if group else None)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error


def _not_the_super_admins(user: User, by: User) -> None:
    """The super admin's own account is his alone to change: whoever could set its password would be him."""
    if user.is_super and user.id != by.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the super admin can change this account.")


def _one_kind_of_login(db: Session, user: User | None, group_id: str | None, rights: dict | None) -> None:
    """One person, one kind of login (the user, 24 Dec 2026, after a driver's login given the Dispatcher type looped the
    home and took the app down): a driver's login (``driver_id`` set) is of the Driver type alone with no page rights,
    and the Driver type goes to no other account. Office work is an account of its own, with another e-mail."""
    driver_type = driver_logins.driver_group(db)
    is_driver_type = bool(driver_type and group_id == driver_type.id)
    if user is not None and user.driver_id:
        if not is_driver_type or any(eee_rights.clean_rights(rights or {}).values()):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail="This is a driver's login: it is of the Driver type and has no page rights. "
                                       "For office work give the person an account of his own, with another e-mail (+ Add User).")
    elif is_driver_type:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="The Driver type is only for a driver's own login. Make one with + Add User, EEE-Taxi, Driver, "
                                   "picking the driver from the master.")


@router.get("/needs-setup")
def needs_setup(db: Session = Depends(get_db, scope="function")):
    """Returns true when zero users exist — lets the login page show first-run setup."""
    count = db.scalar(select(func.count()).select_from(User)) or 0
    return {"needs_setup": count == 0}


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_user(
    body: UserCreateIn,
    db: Session = Depends(get_db, scope="function"),
    current_user: User | None = Depends(get_current_user_optional),
) -> UserOut:
    existing_users = db.scalar(select(func.count()).select_from(User)) or 0
    role = body.role.lower().strip()
    if existing_users == 0:
        # First user is always admin with all permissions
        role = UserRole.ADMIN.value
        permissions = ALL_MODULES[:]
        business = "both"
    elif current_user is None or current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admins can register new users.")
    elif role == UserRole.ADMIN.value:
        permissions = ALL_MODULES[:]
        business = "both"
    else:
        business = body.business
        allowed = PALLIA_MODULES if business == "pallia" else EEE_MODULES if business == "eee_taxi" else set()
        if not allowed:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose Pallia or EEE-Taxi for a user account.")
        permissions = [m for m in body.permissions if m in allowed]
        if business == "eee_taxi" and (body.rights is not None or body.group_id):
            _one_kind_of_login(db, None, body.group_id, body.rights)
            permissions = _eee_permissions(db, body.rights, body.group_id)
        if not permissions:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Select at least one module for this business.")

    if role not in {UserRole.ADMIN.value, UserRole.USER.value}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid user role.")

    email = body.email.lower().strip()
    if db.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User already exists.")

    user = User(
        email=email,
        full_name=body.full_name,
        hashed_password=get_password_hash(_checked_password(body.password)),
        role=UserRole(role),
        permissions=permissions,
        is_super=existing_users == 0,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _out(user, db)


@router.post("/login", response_model=TokenOut)
def login_user(body: UserLoginIn, db: Session = Depends(get_db, scope="function")) -> TokenOut:
    try:
        user = authenticate_user(db, body.email, body.password)
    except AccountLocked as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc),
                            headers={"Retry-After": str(exc.minutes * 60)}) from None
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    access_token = _token_for(user)
    user.last_login = utcnow()
    db.commit()
    return TokenOut(access_token=access_token)


def _token_for(user: User) -> str:
    """An office account's token lasts AUTH_TOKEN_EXPIRE_MINUTES (8 hours) and is renewed while the page is in use;
    a driver's phone keeps his for DRIVER_TOKEN_DAYS, as a phone app does."""
    longer = timedelta(days=settings.driver_token_days) if user.driver_id else None
    return create_access_token(data={"sub": user.email}, expires_delta=longer)


@router.post("/refresh", response_model=TokenOut)
def refresh_token(current_user: User = Depends(get_current_active_user)) -> TokenOut:
    """A fresh token for a signed-in user whose token is still good (24 Dec 2026). The page asks for one while it
    is in use and the old token has under two hours left, so a dispatcher at the desk since the morning is not
    signed out in the middle of a filter at 16:30 -- which is what "I keep getting signed out on the MIS" was.
    An expired token cannot renew itself: that is the sign-in page, as before."""
    return TokenOut(access_token=_token_for(current_user))


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db, scope="function")) -> UserOut:
    return _out(current_user, db)


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_my_password(body: PasswordChangeIn, current_user: User = Depends(get_current_active_user),
                       db: Session = Depends(get_db, scope="function")) -> None:
    """Any user changes their own password (a new user replaces the temporary one an admin gave)."""
    if not verify_password(body.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The current password is not right.")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The new password is the same as the current one.")
    current_user.hashed_password = get_password_hash(_checked_password(body.new_password))
    if current_user.driver_id:
        current_user.driver_password = body.new_password   # a driver's password stays readable by an admin (the user, 15 Dec 2026)
    current_user.updated_at = utcnow()
    db.commit()


@router.get("/users", response_model=list[UserOut])
def list_users(current_user: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")) -> list[UserOut]:
    users = db.scalars(select(User).order_by(User.created_at.desc())).all()
    groups = {group.id: group for group in eee_user_groups.all_groups(db)}
    return [_out(u, db, groups) for u in users]


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    body: UserUpdateIn,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db, scope="function"),
) -> UserOut:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    _not_the_super_admins(user, current_user)
    if body.full_name is not None:
        user.full_name = body.full_name
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.role is not None and body.role != user.role.value:
        if user.id == current_user.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail="You cannot take Admin away from your own account. Ask another admin.")
        user.role = UserRole(body.role)
    if user.role == UserRole.ADMIN:
        user.permissions = ALL_MODULES[:]
    else:
        business = body.business or user.business
        allowed = PALLIA_MODULES if business == "pallia" else EEE_MODULES if business == "eee_taxi" else set()
        if not allowed:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose Pallia or EEE-Taxi for a user account.")
        if business == "eee_taxi" and (body.rights is not None or body.group_id is not None):
            # A type not sent keeps the user's own; their ticks not sent keep what they had beyond it.
            group_id = eee_rights.group_id_of(user.permissions) if body.group_id is None else body.group_id
            rights = body.rights if body.rights is not None else eee_rights.own_ticks(user.permissions)
            _one_kind_of_login(db, user, group_id, rights)
            user.permissions = _eee_permissions(db, rights, group_id)
        elif body.permissions is not None:
            user.permissions = [m for m in body.permissions if m in allowed]
        elif body.business is not None and body.business != user.business:
            user.permissions = [m for m in (user.permissions or []) if m in allowed]
        if not user.permissions:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Select at least one module for the chosen business.")
    if body.password:
        user.hashed_password = get_password_hash(_checked_password(body.password))
        if user.driver_id:
            user.driver_password = body.password   # a driver's password stays readable by an admin (the user, 15 Dec 2026)
    user.updated_at = utcnow()
    db.commit()
    db.refresh(user)
    return _out(user, db)


# ── User types of EEE-Taxi: a master an admin keeps (app/services/eee_user_groups.py) ──
@router.get("/groups")
def list_groups(_: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")) -> list[dict]:
    return eee_user_groups.page(db)


def _group_saved(db: Session, data: eee_user_groups.GroupIn, admin: User, group_id: str | None = None) -> dict:
    try:
        group = eee_user_groups.save(db, data, admin.email, group_id)
    except LookupError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    return eee_user_groups.response(db, group)


@router.post("/groups", status_code=status.HTTP_201_CREATED)
def add_group(data: eee_user_groups.GroupIn, admin: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")) -> dict:
    return _group_saved(db, data, admin)


@router.put("/groups/{group_id}")
def change_group(group_id: str, data: eee_user_groups.GroupIn, admin: User = Depends(require_admin),
                 db: Session = Depends(get_db, scope="function")) -> dict:
    return _group_saved(db, data, admin, group_id)


@router.delete("/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_group(group_id: str, _: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")) -> None:
    try:
        eee_user_groups.remove(db, group_id)
    except LookupError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db, scope="function"),
) -> None:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete your own account.")
    _not_the_super_admins(user, current_user)
    db.delete(user)
    db.commit()
