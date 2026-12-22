"""Request and response models for accounts and tokens."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterIn(BaseModel):
    email: EmailStr
    # Length is the only rule (NIST SP 800-63B); the cap bounds hashing cost.
    password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    created_at: datetime


class EmailPreferences(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    emails_enabled: bool
    email_recalls: bool
    email_reminders: bool
    email_spikes: bool


class EmailPreferencesPatch(BaseModel):
    """Only the fields sent are changed."""

    emails_enabled: bool | None = None
    email_recalls: bool | None = None
    email_reminders: bool | None = None
    email_spikes: bool | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth2 token type, not a secret
    expires_at: datetime
