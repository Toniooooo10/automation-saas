"""Recovery tracking, email sequence state, unsubscribes, UTC timestamps.

Revision ID: 0002_recovery_tracking
Revises: 0001_baseline
Create Date: 2026-12-11
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_recovery_tracking"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

TIMESTAMP_COLUMNS = {
    "customers": ["created_at", "updated_at"],
    "abandoned_carts": ["abandoned_at", "recovered_at", "created_at"],
    "email_campaigns": ["sent_at", "created_at"],
}


def upgrade() -> None:
    # Existing naive timestamps are treated as UTC.
    for table, cols in TIMESTAMP_COLUMNS.items():
        for col in cols:
            op.alter_column(
                table,
                col,
                type_=sa.DateTime(timezone=True),
                postgresql_using=f"{col} AT TIME ZONE 'UTC'",
            )

    # customers
    op.execute("UPDATE customers SET email = lower(trim(email))")
    op.drop_index("ix_customers_email", table_name="customers")
    op.create_index("ix_customers_email", "customers", ["email"], unique=True)
    op.alter_column("customers", "phone", type_=sa.String(32))
    op.add_column("customers", sa.Column("unsubscribed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("customers", sa.Column("unsubscribed_at", sa.DateTime(timezone=True), nullable=True))

    # abandoned_carts
    op.alter_column("abandoned_carts", "shopify_cart_token", new_column_name="checkout_token")
    op.execute("UPDATE abandoned_carts SET checkout_token = 'legacy_' || id WHERE checkout_token IS NULL")
    op.alter_column("abandoned_carts", "checkout_token", nullable=False)
    op.execute(
        "ALTER TABLE abandoned_carts RENAME CONSTRAINT abandoned_carts_shopify_cart_token_key "
        "TO abandoned_carts_checkout_token_key"
    )
    op.add_column("abandoned_carts", sa.Column("shopify_checkout_id", sa.BigInteger(), nullable=True))
    op.add_column("abandoned_carts", sa.Column("email", sa.String(255), nullable=True))
    op.add_column("abandoned_carts", sa.Column("sequence_step", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("abandoned_carts", sa.Column("next_email_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("abandoned_carts", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("abandoned_carts", sa.Column("recovered_amount", sa.Numeric(10, 2), nullable=True))
    op.add_column("abandoned_carts", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE abandoned_carts SET recovered = false WHERE recovered IS NULL")
    op.alter_column("abandoned_carts", "recovered", nullable=False, server_default=sa.false())
    op.execute(
        "UPDATE abandoned_carts c SET email = cu.email FROM customers cu WHERE cu.id = c.customer_id"
    )
    op.create_index("ix_abandoned_carts_email", "abandoned_carts", ["email"])
    op.create_index("ix_abandoned_carts_next_email_at", "abandoned_carts", ["next_email_at"])

    # email_campaigns
    op.add_column(
        "email_campaigns", sa.Column("status", sa.String(20), nullable=False, server_default="sending")
    )
    op.execute("UPDATE email_campaigns SET status = 'sent' WHERE sent_at IS NOT NULL")
    op.add_column("email_campaigns", sa.Column("error", sa.Text(), nullable=True))
    op.add_column("email_campaigns", sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("email_campaigns", sa.Column("clicked_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_email_campaigns_abandoned_cart_id", "email_campaigns", ["abandoned_cart_id"])


def downgrade() -> None:
    op.drop_index("ix_email_campaigns_abandoned_cart_id", table_name="email_campaigns")
    for col in ("clicked_at", "opened_at", "error", "status"):
        op.drop_column("email_campaigns", col)

    op.drop_index("ix_abandoned_carts_next_email_at", table_name="abandoned_carts")
    op.drop_index("ix_abandoned_carts_email", table_name="abandoned_carts")
    op.alter_column("abandoned_carts", "recovered", nullable=True, server_default=None)
    for col in (
        "updated_at",
        "recovered_amount",
        "completed_at",
        "next_email_at",
        "sequence_step",
        "email",
        "shopify_checkout_id",
    ):
        op.drop_column("abandoned_carts", col)
    op.execute(
        "ALTER TABLE abandoned_carts RENAME CONSTRAINT abandoned_carts_checkout_token_key "
        "TO abandoned_carts_shopify_cart_token_key"
    )
    op.alter_column("abandoned_carts", "checkout_token", nullable=True, new_column_name="shopify_cart_token")

    op.drop_column("customers", "unsubscribed_at")
    op.drop_column("customers", "unsubscribed")
    op.alter_column("customers", "phone", type_=sa.String(20))
    op.drop_index("ix_customers_email", table_name="customers")
    op.create_index("ix_customers_email", "customers", ["email"])

    for table, cols in TIMESTAMP_COLUMNS.items():
        for col in cols:
            op.alter_column(
                table, col, type_=sa.DateTime(), postgresql_using=f"{col} AT TIME ZONE 'UTC'"
            )
