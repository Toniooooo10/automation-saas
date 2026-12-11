from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime

class LineItem(BaseModel):
    title: str
    quantity: int
    price: str
    product_id: Optional[int] = None
    variant_id: Optional[int] = None
    image_url: Optional[str] = None

class CustomerData(BaseModel):
    id: Optional[int] = None
    email: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    phone: Optional[str] = None

class AbandonedCartWebhook(BaseModel):
    token: str
    abandoned_checkout_url: str
    customer: CustomerData
    line_items: List[LineItem]
    total_price: str
    currency: str
    created_at: str

class AbandonedCartResponse(BaseModel):
    id: int
    customer_id: int
    checkout_url: str
    cart_total: float
    currency: str
    abandoned_at: datetime
    recovered: bool
    
    class Config:
        from_attributes = True