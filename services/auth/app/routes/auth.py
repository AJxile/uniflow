"""Sign up and sign in: /api/auth"""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app import accounts
from app.database import Begin, get_begin
from app.passwords import hash_password, password_matches
from app.schemas import Login, NewAccount, Token, UserOut
from app.security import unauthorized
from app.tokens import make_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(account: NewAccount, begin: Annotated[Begin, Depends(get_begin)]):
    """Create a student account. 409 if the email is taken."""
    # Hashing is slow, so it happens before the transaction starts.
    password_hash = hash_password(account.password.get_secret_value())
    with begin() as connection:
        return accounts.register(
            connection, account.first_name, account.last_name, account.email, password_hash
        )


@router.post("/login", response_model=Token)
def login(credentials: Login, begin: Annotated[Begin, Depends(get_begin)]):
    """Get a login token. Send it with every request as: Authorization: Bearer <token>"""
    with begin() as connection:
        user = accounts.find_by_email(connection, credentials.email)
    password_hash = user["password_hash"] if user else None
    if not password_matches(password_hash, credentials.password.get_secret_value()):
        raise unauthorized("wrong email or password")
    token, seconds = make_token(user["user_id"], user["role"])
    return Token(access_token=token, expires_in=seconds)
