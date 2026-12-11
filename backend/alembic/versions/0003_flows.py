"""Flows: orders, flow enrolments and settings, periodic job state, consent and order dates.

Revision ID: 0003_flows
Revises: 0002_recovery_tracking
Create Date: 2026-12-11
"""

import sqlalchemy as sa

from alembic import op

revision = "0003_flows"
down_revision = "0002_recovery_tracking"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # customers
    op.add_column("customers", sa.Column("accepts_marketing", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("customers", sa.Column("first_order_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("customers", sa.Column("last_order_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_customers_last_order_at", "customers", ["last_order_at"])

    # flows
    op.create_table(
        "flow_enrollments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("flow_key", sa.String(50), nullable=False),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("dedupe_key", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("step", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("context", sa.JSON(), nullable=True),
        sa.Column("exit_reason", sa.String(100), nullable=True),
        sa.Column("enrolled_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("flow_key", "customer_id", "dedupe_key", name="uq_enrollment_once"),
    )
    op.create_index("ix_flow_enrollments_flow_key", "flow_enrollments", ["flow_key"])
    op.create_index("ix_flow_enrollments_customer_id", "flow_enrollments", ["customer_id"])
    op.create_index("ix_flow_enrollments_status", "flow_enrollments", ["status"])
    op.create_index("ix_flow_enrollments_next_run_at", "flow_enrollments", ["next_run_at"])

    op.create_table(
        "flow_settings",
        sa.Column("flow_key", sa.String(50), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "job_runs",
        sa.Column("key", sa.String(50), primary_key=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_value", sa.String(50), nullable=True),
    )

    # email_campaigns: now shared by every flow
    op.add_column(
        "email_campaigns", sa.Column("flow_key", sa.String(50), nullable=False, server_default="abandoned_cart")
    )
    op.add_column(
        "email_campaigns", sa.Column("enrollment_id", sa.Integer(), sa.ForeignKey("flow_enrollments.id"), nullable=True)
    )
    op.add_column(
        "email_campaigns", sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=True)
    )
    op.add_column("email_campaigns", sa.Column("subject", sa.String(255), nullable=True))
    op.add_column("email_campaigns", sa.Column("cta_url", sa.String(), nullable=True))
    op.create_index("ix_email_campaigns_flow_key", "email_campaigns", ["flow_key"])
    op.create_index("ix_email_campaigns_enrollment_id", "email_campaigns", ["enrollment_id"])
    op.create_index("ix_email_campaigns_customer_id", "email_campaigns", ["customer_id"])
    op.create_index("ix_email_campaigns_sent_at", "email_campaigns", ["sent_at"])
    op.execute(
        "UPDATE email_campaigns e SET customer_id = c.customer_id FROM abandoned_carts c WHERE c.id = e.abandoned_cart_id"
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shopify_order_id", sa.BigInteger(), nullable=True, unique=True),
        sa.Column("order_number", sa.String(50), nullable=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("total_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("currency", sa.String(10), nullable=True),
        sa.Column("line_items", sa.JSON(), nullable=True),
        sa.Column("checkout_token", sa.String(255), nullable=True),
        sa.Column("order_status_url", sa.String(), nullable=True),
        sa.Column("placed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attributed_flow", sa.String(50), nullable=True),
        sa.Column("attributed_campaign_id", sa.Integer(), sa.ForeignKey("email_campaigns.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_orders_customer_id", "orders", ["customer_id"])
    op.create_index("ix_orders_email", "orders", ["email"])
    op.create_index("ix_orders_checkout_token", "orders", ["checkout_token"])
    op.create_index("ix_orders_placed_at", "orders", ["placed_at"])
    op.create_index("ix_orders_attributed_flow", "orders", ["attributed_flow"])


def downgrade() -> None:
    op.drop_table("orders")
    for ix in ("sent_at", "customer_id", "enrollment_id", "flow_key"):
        op.drop_index(f"ix_email_campaigns_{ix}", table_name="email_campaigns")
    for col in ("cta_url", "subject", "customer_id", "enrollment_id", "flow_key"):
        op.drop_column("email_campaigns", col)
    op.drop_table("job_runs")
    op.drop_table("flow_settings")
    op.drop_table("flow_enrollments")
    op.drop_index("ix_customers_last_order_at", table_name="customers")
    for col in ("last_order_at", "first_order_at", "accepts_marketing"):
        op.drop_column("customers", col)
