"""Baseline: the schema as it existed before migrations were introduced.

Existing databases created by the old `create_all` should run `alembic stamp 0001_baseline`
once, then `alembic upgrade head`. New databases just run `alembic upgrade head`.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-11
"""

import sqlalchemy as sa

from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shopify_customer_id", sa.BigInteger(), nullable=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("first_name", sa.String(100)),
        sa.Column("last_name", sa.String(100)),
        sa.Column("phone", sa.String(20)),
        sa.Column("total_spent", sa.Numeric(10, 2)),
        sa.Column("orders_count", sa.Integer()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_index("ix_customers_id", "customers", ["id"])
    op.create_index("ix_customers_email", "customers", ["email"])
    op.create_index("ix_customers_shopify_customer_id", "customers", ["shopify_customer_id"], unique=True)

    op.create_table(
        "abandoned_carts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=True),
        sa.Column("shopify_cart_token", sa.String(255), nullable=True),
        sa.Column("checkout_url", sa.String()),
        sa.Column("cart_total", sa.Numeric(10, 2)),
        sa.Column("currency", sa.String(10)),
        sa.Column("cart_items", sa.JSON()),
        sa.Column("abandoned_at", sa.DateTime()),
        sa.Column("recovered", sa.Boolean()),
        sa.Column("recovered_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("shopify_cart_token", name="abandoned_carts_shopify_cart_token_key"),
    )
    op.create_index("ix_abandoned_carts_id", "abandoned_carts", ["id"])

    op.create_table(
        "email_campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("abandoned_cart_id", sa.Integer(), sa.ForeignKey("abandoned_carts.id")),
        sa.Column("email_sequence_number", sa.Integer()),
        sa.Column("sent_at", sa.DateTime()),
        sa.Column("opened", sa.Boolean()),
        sa.Column("clicked", sa.Boolean()),
        sa.Column("converted", sa.Boolean()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_email_campaigns_id", "email_campaigns", ["id"])


def downgrade() -> None:
    op.drop_table("email_campaigns")
    op.drop_table("abandoned_carts")
    op.drop_table("customers")
