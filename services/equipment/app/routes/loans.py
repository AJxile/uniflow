"""Borrowing and returning: /api/loans"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from app import stock
from app.database import Begin, get_begin
from app.security import User, current_user

router = APIRouter(prefix="/api/loans", tags=["loans"])


class LoanOut(BaseModel):
    loan_id: uuid.UUID
    equipment_id: uuid.UUID
    user_id: str
    quantity: int
    borrowed_at: datetime
    due_at: datetime
    returned_at: datetime | None
    status: str


class MyLoan(LoanOut):
    equipment_name: str


class NewLoan(BaseModel):
    equipment_id: uuid.UUID
    quantity: int = Field(default=1, ge=1, le=100)


@router.post("", response_model=LoanOut, status_code=status.HTTP_201_CREATED)
def borrow(
    request: NewLoan,
    begin: Annotated[Begin, Depends(get_begin)],
    user: Annotated[User, Depends(current_user)],
):
    """Borrow equipment. 409 if not enough is available."""
    with begin() as connection:
        return stock.borrow(connection, user, request.equipment_id, request.quantity)


@router.get("/me", response_model=list[MyLoan])
def my_loans(begin: Annotated[Begin, Depends(get_begin)], user: Annotated[User, Depends(current_user)]):
    """Your own loans, newest first, with due dates."""
    with begin() as connection:
        return stock.loans_of(connection, user.id)


@router.post("/{loan_id}/return", response_model=LoanOut)
def return_loan(
    loan_id: uuid.UUID,
    begin: Annotated[Begin, Depends(get_begin)],
    user: Annotated[User, Depends(current_user)],
):
    """Return a loan: your own, or anyone's if you are an administrator."""
    with begin() as connection:
        return stock.return_loan(connection, user, loan_id)
