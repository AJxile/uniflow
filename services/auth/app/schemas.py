"""What requests and answers look like."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, SecretStr, StringConstraints

Role = Literal["student", "professor", "admin"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
    AfterValidator(str.lower),
]


class NewAccount(BaseModel):
    first_name: Name
    last_name: Name
    email: Email = Field(examples=["sara@example.com"])
    # SecretStr, so a password is not printed in the logs by accident.
    password: SecretStr = Field(min_length=8, max_length=128)


class Login(BaseModel):
    email: Email
    password: SecretStr = Field(max_length=128)


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Seconds until the token expires")


class UserOut(BaseModel):
    user_id: uuid.UUID
    first_name: str
    last_name: str
    email: str
    role: Role
    created_at: datetime


class ProfileChange(BaseModel):
    first_name: Name = None
    last_name: Name = None


class RoleChange(BaseModel):
    role: Role
