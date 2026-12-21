"""GET /api/analytics/overview: the numbers for the admin dashboard."""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, select

from app.config import settings
from app.database import get_connection
from app.models import DailyStatistic, ResourceUsage
from app.security import admin

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

DEFAULT_DAYS = 30
MAX_DAYS = 366
TOP = 10


class DayCount(BaseModel):
    date: date
    count: int


class ResourceTypeRequests(BaseModel):
    resource_type: str
    requests: int


class ResourceRequests(BaseModel):
    resource_type: str
    resource_id: str
    requests: int


class RoomUse(BaseModel):
    room_id: str
    reserved_minutes: int
    utilization: float = Field(description="Share of opening hours booked, from 0 to 1")


class Overview(BaseModel):
    period_start: date
    period_end: date
    reservations_per_day: list[DayCount]
    booking_status: dict[str, int]
    events_by_type: dict[str, int]
    requests_by_resource_type: list[ResourceTypeRequests]
    most_requested_resources: list[ResourceRequests]
    room_utilization: list[RoomUse]


@router.get("/overview", response_model=Overview, dependencies=[Depends(admin)])
def overview(
    connection: Annotated[Connection, Depends(get_connection)],
    start: Annotated[date | None, Query(alias="from", description="First day (UTC)")] = None,
    end: Annotated[date | None, Query(alias="to", description="Last day (UTC), included")] = None,
) -> Overview:
    """Statistics for a period. Without dates: the last 30 days. Administrators only."""
    end = end or datetime.now(UTC).date()
    start = start or end - timedelta(days=DEFAULT_DAYS - 1)
    days = (end - start).days + 1
    if days < 1:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "'from' must not be after 'to'")
    if days > MAX_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"at most {MAX_DAYS} days")

    daily = connection.execute(
        select(DailyStatistic.stat_date, DailyStatistic.event_type, DailyStatistic.event_count)
        .where(DailyStatistic.stat_date.between(start, end))
    ).all()
    totals: dict[str, int] = {}
    bookings_by_day: dict[date, int] = {}
    for day, event_type, count in daily:
        totals[event_type] = totals.get(event_type, 0) + count
        if event_type == "BookingCreated":
            bookings_by_day[day] = count

    in_period = ResourceUsage.usage_date.between(start, end)
    requests = func.sum(ResourceUsage.request_count)
    by_type = connection.execute(
        select(ResourceUsage.resource_type, requests)
        .where(in_period)
        .group_by(ResourceUsage.resource_type)
        .order_by(requests.desc(), ResourceUsage.resource_type)
    ).all()
    top = connection.execute(
        select(ResourceUsage.resource_type, ResourceUsage.resource_id, requests)
        .where(in_period)
        .group_by(ResourceUsage.resource_type, ResourceUsage.resource_id)
        .having(requests > 0)
        .order_by(requests.desc(), ResourceUsage.resource_id)
        .limit(TOP)
    ).all()
    minutes = func.sum(ResourceUsage.reserved_minutes)
    rooms = connection.execute(
        select(ResourceUsage.resource_id, minutes)
        .where(in_period, ResourceUsage.resource_type == "room")
        .group_by(ResourceUsage.resource_id)
        .order_by(minutes.desc(), ResourceUsage.resource_id)
    ).all()
    open_minutes = settings.room_open_minutes_per_day * days

    return Overview(
        period_start=start,
        period_end=end,
        reservations_per_day=[
            DayCount(date=start + timedelta(days=n), count=bookings_by_day.get(start + timedelta(days=n), 0))
            for n in range(days)
        ],
        booking_status={
            "created": totals.get("BookingCreated", 0),
            "cancelled": totals.get("BookingCancelled", 0),
            "rejected": totals.get("BookingRejected", 0),
        },
        events_by_type=dict(sorted(totals.items())),
        requests_by_resource_type=[ResourceTypeRequests(resource_type=t, requests=n) for t, n in by_type],
        most_requested_resources=[
            ResourceRequests(resource_type=t, resource_id=i, requests=n) for t, i, n in top
        ],
        room_utilization=[
            RoomUse(room_id=i, reserved_minutes=m, utilization=round(min(m / open_minutes, 1), 4))
            for i, m in rooms
        ],
    )
