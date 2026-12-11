from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, Numeric, String, false
from sqlalchemy.sql import func

from app.core.database import Base, utcnow


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    shopify_customer_id = Column(BigInteger, unique=True, index=True, nullable=True)
    # Stored lowercased.
    email = Column(String(255), nullable=False, unique=True, index=True)
    first_name = Column(String(100))
    last_name = Column(String(100))
    phone = Column(String(32))
    total_spent = Column(Numeric(10, 2), default=0)
    orders_count = Column(Integer, default=0)
    # Express consent to marketing (Shopify "subscribed", or ticked at checkout).
    accepts_marketing = Column(Boolean, nullable=False, default=False, server_default=false())
    first_order_at = Column(DateTime(timezone=True), nullable=True)
    last_order_at = Column(DateTime(timezone=True), nullable=True, index=True)
    unsubscribed = Column(Boolean, nullable=False, default=False, server_default=false())
    unsubscribed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
