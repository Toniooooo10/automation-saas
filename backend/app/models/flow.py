from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base, utcnow


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    shopify_order_id = Column(BigInteger, unique=True, nullable=True)
    order_number = Column(String(50), nullable=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True, index=True)
    email = Column(String(255), nullable=True, index=True)
    total_price = Column(Numeric(10, 2), nullable=False, default=0)
    currency = Column(String(10), default="CAD")
    line_items = Column(JSON)
    checkout_token = Column(String(255), nullable=True, index=True)
    order_status_url = Column(String, nullable=True)
    placed_at = Column(DateTime(timezone=True), nullable=False, index=True)
    # Which flow earned this order (abandoned cart recovery, or last click within the attribution window).
    attributed_flow = Column(String(50), nullable=True, index=True)
    attributed_campaign_id = Column(Integer, ForeignKey("email_campaigns.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, server_default=func.now())

    customer = relationship("Customer")


class FlowEnrollment(Base):
    """A customer's progress through one run of a flow (e.g. their welcome series)."""

    __tablename__ = "flow_enrollments"
    __table_args__ = (UniqueConstraint("flow_key", "customer_id", "dedupe_key", name="uq_enrollment_once"),)

    id = Column(Integer, primary_key=True)
    flow_key = Column(String(50), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    # Stops the same thing being enrolled twice, e.g. the order id or "christmas:2026".
    dedupe_key = Column(String(255), nullable=False)
    # active | completed | exited
    status = Column(String(20), nullable=False, default="active", server_default="active", index=True)
    step = Column(Integer, nullable=False, default=0, server_default="0")
    next_run_at = Column(DateTime(timezone=True), nullable=True, index=True)
    context = Column(JSON, nullable=True)
    exit_reason = Column(String(100), nullable=True)
    enrolled_at = Column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)

    customer = relationship("Customer")
    campaigns = relationship("EmailCampaign", back_populates="enrollment")


class FlowSetting(Base):
    __tablename__ = "flow_settings"

    flow_key = Column(String(50), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default=true())
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class JobRun(Base):
    """Remembers when periodic jobs last ran so they run once per period, even across restarts."""

    __tablename__ = "job_runs"

    key = Column(String(50), primary_key=True)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    # Free-form marker, e.g. the local date a daily job last covered.
    last_value = Column(String(50), nullable=True)
