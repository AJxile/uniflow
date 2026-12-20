"""Tables in analytics_db. After a change here, add a migration."""

from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, MetaData, String, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    # Predictable names, so later migrations can refer to a constraint.
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )


class DailyStatistic(Base):
    """How many events of each type happened on each day (UTC)."""

    __tablename__ = "daily_statistics"
    __table_args__ = (CheckConstraint("event_count >= 0", name="event_count_not_negative"),)

    stat_date: Mapped[date] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(100), primary_key=True)
    event_count: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))


class ResourceUsage(Base):
    """How much each room or piece of equipment was requested, per day (UTC)."""

    __tablename__ = "resource_usage"
    __table_args__ = (
        CheckConstraint("resource_type IN ('room', 'equipment')", name="resource_type_known"),
        CheckConstraint("request_count >= 0", name="request_count_not_negative"),
        CheckConstraint("reserved_minutes >= 0", name="reserved_minutes_not_negative"),
    )

    usage_date: Mapped[date] = mapped_column(primary_key=True)
    resource_type: Mapped[str] = mapped_column(String(20), primary_key=True)
    resource_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    request_count: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    # Rooms only: the total booked time, needed for room utilization.
    reserved_minutes: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))


class ProcessedEvent(Base):
    """Events already counted. The primary key refuses the same event twice."""

    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(100))
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
