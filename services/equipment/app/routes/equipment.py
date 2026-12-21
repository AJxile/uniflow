"""Stock: /api/equipment"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from app import stock
from app.database import Begin, get_begin
from app.security import User, admin, current_user

router = APIRouter(prefix="/api/equipment", tags=["equipment"])


class EquipmentOut(BaseModel):
    equipment_id: uuid.UUID
    name: str
    category: str
    total_quantity: int
    available_quantity: int
    created_at: datetime


class NewEquipment(BaseModel):
    name: str = Field(min_length=1, max_length=100, examples=["Epson projector"])
    category: str = Field(min_length=1, max_length=50, examples=["projector"])
    total_quantity: int = Field(ge=0, le=100_000)


class TotalChange(BaseModel):
    total_quantity: int = Field(ge=0, le=100_000)


@router.get("", response_model=list[EquipmentOut])
def list_equipment(
    begin: Annotated[Begin, Depends(get_begin)], _: Annotated[User, Depends(current_user)]
):
    """All equipment and how many are available. Any signed-in user."""
    with begin() as connection:
        return stock.list_equipment(connection)


@router.get("/{equipment_id}", response_model=EquipmentOut)
def get_equipment(
    equipment_id: uuid.UUID,
    begin: Annotated[Begin, Depends(get_begin)],
    _: Annotated[User, Depends(current_user)],
):
    with begin() as connection:
        return stock.get_equipment(connection, equipment_id)


@router.post("", response_model=EquipmentOut, status_code=status.HTTP_201_CREATED)
def add_equipment(
    item: NewEquipment, begin: Annotated[Begin, Depends(get_begin)], _: Annotated[User, Depends(admin)]
):
    """Add a new kind of equipment. Administrators only."""
    with begin() as connection:
        return stock.add_equipment(connection, item.name, item.category, item.total_quantity)


@router.patch("/{equipment_id}", response_model=EquipmentOut)
def change_total(
    equipment_id: uuid.UUID,
    change: TotalChange,
    begin: Annotated[Begin, Depends(get_begin)],
    _: Annotated[User, Depends(admin)],
):
    """Change how many exist in total, for example after buying more. Administrators only."""
    with begin() as connection:
        return stock.change_total(connection, equipment_id, change.total_quantity)
