from sqlalchemy import Column, Integer, String, DateTime, Numeric, Boolean, ForeignKey, JSON
from sqlalchemy.sql import func
from ..database import Base

class AbandonedCart(Base):
    __tablename__ = "abandoned_carts"
    
    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"))
    shopify_cart_token = Column(String(255), unique=True, nullable=True)
    checkout_url = Column(String)
    cart_total = Column(Numeric(10, 2))
    currency = Column(String(10), default="CAD")
    cart_items = Column(JSON)
    abandoned_at = Column(DateTime(timezone=True))
    recovered = Column(Boolean, default=False)
    recovered_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class EmailCampaign(Base):
    __tablename__ = "email_campaigns"
    
    id = Column(Integer, primary_key=True, index=True)
    abandoned_cart_id = Column(Integer, ForeignKey("abandoned_carts.id"))
    email_sequence_number = Column(Integer)
    sent_at = Column(DateTime(timezone=True))
    opened = Column(Boolean, default=False)
    clicked = Column(Boolean, default=False)
    converted = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())