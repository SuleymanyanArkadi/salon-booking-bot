"""services, staff, schedules and bookings"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ExcludeConstraint

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _id() -> sa.Column:
    return sa.Column("id", sa.Integer(), primary_key=True)


def _staff_fk(**kwargs) -> sa.Column:
    return sa.Column(
        "staff_id", sa.Integer(), sa.ForeignKey("staff.id", ondelete="CASCADE"), **kwargs
    )


def _timestamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _active() -> sa.Column:
    return sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False)


def upgrade() -> None:
    # Lets a GiST index compare the integer staff_id next to a time range.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "services",
        _id(),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("price_minor", sa.Integer(), nullable=False),
        _active(),
        sa.CheckConstraint("duration_minutes > 0", name="services_duration_positive"),
    )
    op.create_table(
        "staff", _id(), sa.Column("name", sa.String(100), nullable=False, unique=True), _active()
    )
    op.create_table(
        "staff_services",
        _staff_fk(primary_key=True),
        sa.Column(
            "service_id",
            sa.Integer(),
            sa.ForeignKey("services.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_table(
        "working_hours",
        _id(),
        _staff_fk(nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("starts", sa.Time(), nullable=False),
        sa.Column("ends", sa.Time(), nullable=False),
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name="working_hours_weekday"),
        sa.CheckConstraint("ends > starts", name="working_hours_order"),
    )
    op.create_table(
        "time_off",
        _id(),
        _staff_fk(nullable=False),
        _timestamp("starts_at"),
        _timestamp("ends_at"),
        sa.CheckConstraint("ends_at > starts_at", name="time_off_order"),
    )
    op.create_table(
        "bookings",
        _id(),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.telegram_id"), nullable=False),
        sa.Column("staff_id", sa.Integer(), sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("service_id", sa.Integer(), sa.ForeignKey("services.id"), nullable=False),
        _timestamp("starts_at"),
        _timestamp("ends_at"),
        sa.Column("status", sa.String(16), nullable=False),
        _timestamp("expires_at", nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("ends_at > starts_at", name="bookings_order"),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'cancelled', 'expired')", name="bookings_status"
        ),
        ExcludeConstraint(
            ("staff_id", "="),
            (sa.func.tstzrange(sa.column("starts_at"), sa.column("ends_at")), "&&"),
            where=sa.text("status IN ('pending', 'confirmed')"),
            using="gist",
            name="bookings_no_overlap",
        ),
    )


def downgrade() -> None:
    for table in ("bookings", "time_off", "working_hours", "staff_services", "staff", "services"):
        op.drop_table(table)
