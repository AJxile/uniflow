"""Create daily_statistics, resource_usage and processed_events"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "daily_statistics",
        sa.Column("stat_date", sa.Date(), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("event_count", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint("stat_date", "event_type", name=op.f("pk_daily_statistics")),
        sa.CheckConstraint(
            "event_count >= 0", name=op.f("ck_daily_statistics_event_count_not_negative")
        ),
    )
    op.create_table(
        "resource_usage",
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("resource_type", sa.String(20), nullable=False),
        sa.Column("resource_id", sa.String(100), nullable=False),
        sa.Column("request_count", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("reserved_minutes", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint(
            "usage_date", "resource_type", "resource_id", name=op.f("pk_resource_usage")
        ),
        sa.CheckConstraint(
            "resource_type IN ('room', 'equipment')",
            name=op.f("ck_resource_usage_resource_type_known"),
        ),
        sa.CheckConstraint(
            "request_count >= 0", name=op.f("ck_resource_usage_request_count_not_negative")
        ),
        sa.CheckConstraint(
            "reserved_minutes >= 0", name=op.f("ck_resource_usage_reserved_minutes_not_negative")
        ),
    )
    op.create_table(
        "processed_events",
        sa.Column("event_id", sa.String(100), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_processed_events")),
    )


def downgrade() -> None:
    op.drop_table("processed_events")
    op.drop_table("resource_usage")
    op.drop_table("daily_statistics")
