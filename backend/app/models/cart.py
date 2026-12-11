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
    Text,
    false,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base, utcnow


class AbandonedCart(Base):
    """One Shopify checkout. It becomes "abandoned" if no order arrives before the first email is due."""

    __tablename__ = "abandoned_carts"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    shopify_checkout_id = Column(BigInteger, nullable=True)
    # Shopify checkout token; orders reference it as `checkout_token`.
    checkout_token = Column(String(255), unique=True, nullable=False)
    email = Column(String(255), nullable=True, index=True)
    checkout_url = Column(String)
    cart_total = Column(Numeric(10, 2))
    currency = Column(String(10), default="CAD")
    cart_items = Column(JSON)
    # Time of the customer's last checkout activity. Email delays count from here.
    abandoned_at = Column(DateTime(timezone=True))
    # Number of sequence steps already processed (sent or failed).
    sequence_step = Column(Integer, nullable=False, default=0, server_default="0")
    # When the next email is due. NULL means nothing more to send.
    next_email_at = Column(DateTime(timezone=True), nullable=True, index=True)
    # Set when an order is placed for this checkout (with or without our emails).
    completed_at = Column(DateTime(timezone=True), nullable=True)
    # True only when the order came after at least one of our emails was sent.
    recovered = Column(Boolean, nullable=False, default=False, server_default=false())
    recovered_at = Column(DateTime(timezone=True), nullable=True)
    recovered_amount = Column(Numeric(10, 2), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    customer = relationship("Customer")
    campaigns = relationship("EmailCampaign", back_populates="cart", order_by="EmailCampaign.email_sequence_number")


class EmailCampaign(Base):
    """One email sent (or attempted) to a customer by any flow."""

    __tablename__ = "email_campaigns"

    id = Column(Integer, primary_key=True, index=True)
    flow_key = Column(String(50), nullable=False, default="abandoned_cart", server_default="abandoned_cart", index=True)
    abandoned_cart_id = Column(Integer, ForeignKey("abandoned_carts.id"), nullable=True, index=True)
    enrollment_id = Column(Integer, ForeignKey("flow_enrollments.id"), nullable=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True, index=True)
    email_sequence_number = Column(Integer)
    subject = Column(String(255), nullable=True)
    # Where the email's button leads (click tracking redirects here).
    cta_url = Column(String, nullable=True)
    # sending | sent | failed
    status = Column(String(20), nullable=False, default="sending", server_default="sending")
    error = Column(Text, nullable=True)
    sent_at = Column(DateTime(timezone=True), index=True)
    opened = Column(Boolean, default=False)
    opened_at = Column(DateTime(timezone=True), nullable=True)
    clicked = Column(Boolean, default=False)
    clicked_at = Column(DateTime(timezone=True), nullable=True)
    converted = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, server_default=func.now())

    cart = relationship("AbandonedCart", back_populates="campaigns")
    customer = relationship("Customer")
    enrollment = relationship("FlowEnrollment", back_populates="campaigns")
