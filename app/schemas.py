"""Pydantic schemas for the accounts and API modules."""
from __future__ import annotations

from datetime import datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

ALL_MODULES = ["billing", "accounts", "api", "eee_taxi", "eee_hr"]


class UserCreateIn(BaseModel):
    email: EmailStr
    password: str
    role: str = "user"
    full_name: str | None = None
    permissions: list[str] = Field(default_factory=list)
    business: Literal["pallia", "eee_taxi", "both"] = "pallia"
    rights: dict[str, str] | None = None   # EEE-Taxi: page -> "saed" (app/services/eee_rights.py)
    group_id: str | None = None            # EEE-Taxi user type; with one, rights are the ticks beyond it


class UserLoginIn(BaseModel):
    email: EmailStr
    password: str


class UserUpdateIn(BaseModel):
    full_name: str | None = None
    is_active: bool | None = None
    permissions: list[str] | None = None
    password: str | None = None
    business: Literal["pallia", "eee_taxi", "both"] | None = None
    rights: dict[str, str] | None = None
    group_id: str | None = None   # "" takes the user out of their type
    role: Literal["admin", "user"] | None = None   # Admin is offered as a user type on the Users page


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    full_name: str | None = None
    role: str
    is_super: bool = False           # the one admin who changes the cash in hand (28 Dec 2026)
    business: str = "pallia"
    permissions: list[str] = Field(default_factory=list)
    rights: dict[str, str] = Field(default_factory=dict)   # EEE-Taxi page -> actions, worked out (eee_rights.rights_of)
    group_id: str | None = None      # the user's EEE-Taxi type
    group_name: str | None = None
    extra: dict[str, str] = Field(default_factory=dict)   # the user's own ticks (beyond the type when they have one)
    driver_id: str | None = None     # a driver's own login: the Truein ID of the driver this account is
    driver_password: str | None = None   # his password as set, readable by an admin (the user, 15 Dec 2026); listed by admins only
    is_active: bool
    last_login: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @field_validator("permissions", mode="before")
    @classmethod
    def coerce_permissions(cls, v):
        return v if v is not None else []


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ExternalApiStatOut(BaseModel):
    api_name: str
    model: str | None
    total_calls: int
    successful: int
    failed: int
    avg_duration_ms: int | None
    estimated_charged: float = 0


class ExternalApiDayStatOut(BaseModel):
    date: str
    count: int


class ExternalApiSummaryOut(BaseModel):
    by_api: list[ExternalApiStatOut]
    by_day: list[ExternalApiDayStatOut]
    recent: list[dict]
    by_user: list[dict] = Field(default_factory=list)


