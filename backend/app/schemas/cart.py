from datetime import datetime

from pydantic import BaseModel, ConfigDict


class LoginRequest(BaseModel):
    password: str


class LoginResponse(BaseModel):
    token: str
    expires_in: int


class CartItem(BaseModel):
    title: str
    quantity: int
    price: str
    variant_title: str | None = None


class AbandonedCartResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int | None
    email: str | None
    checkout_url: str | None
    cart_total: float
    currency: str
    cart_items: list[CartItem] | None = None
    abandoned_at: datetime | None
    sequence_step: int
    next_email_at: datetime | None
    completed_at: datetime | None
    recovered: bool
    recovered_amount: float | None
    status: str


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    first_name: str | None
    last_name: str | None
    phone: str | None
    total_spent: float | None
    orders_count: int | None
    unsubscribed: bool
    created_at: datetime | None


class StatsResponse(BaseModel):
    store_name: str
    carts_emailed: int
    carts_recovered: int
    recovery_rate: float
    revenue_recovered: float
    revenue_at_risk: float
    emails_sent: int
    emails_failed: int
    emails_opened: int
    emails_clicked: int
    currency: str
