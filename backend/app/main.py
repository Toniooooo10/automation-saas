from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from datetime import datetime
from typing import List
from .database import engine, get_db, Base
from .models import Customer, AbandonedCart, EmailCampaign
from .schemas.cart import AbandonedCartWebhook, AbandonedCartResponse

# Create all tables in the database
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Automation SaaS API")

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "*"],  # Allow all for testing
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def read_root():
    return {"message": "Automation SaaS API is running!"}

@app.get("/health")
def health_check():
    return {"status": "healthy", "database": "connected"}

@app.get("/api/customers")
def get_customers(db: Session = Depends(get_db)):
    customers = db.query(Customer).all()
    return customers

@app.get("/api/abandoned-carts", response_model=List[AbandonedCartResponse])
def get_abandoned_carts(db: Session = Depends(get_db)):
    carts = db.query(AbandonedCart).filter(
        AbandonedCart.recovered == False
    ).all()
    return carts

@app.post("/api/customers/test")
def create_test_customer(db: Session = Depends(get_db)):
    test_customer = Customer(
        email="test@example.com",
        first_name="Test",
        last_name="Customer",
        phone="555-1234"
    )
    db.add(test_customer)
    db.commit()
    db.refresh(test_customer)
    return test_customer

# SHOPIFY WEBHOOK ENDPOINT - This receives abandoned cart data
@app.post("/api/webhooks/shopify/checkouts/create")
async def shopify_checkout_created(payload: AbandonedCartWebhook, db: Session = Depends(get_db)):
    """
    Receives Shopify webhook when a checkout is created (potential abandoned cart)
    """
    try:
        # Create or update customer
        customer_data = payload.customer
        existing_customer = db.query(Customer).filter(
            Customer.email == customer_data.email
        ).first()
        
        if not existing_customer:
            new_customer = Customer(
                shopify_customer_id=customer_data.id,
                email=customer_data.email,
                first_name=customer_data.first_name,
                last_name=customer_data.last_name,
                phone=customer_data.phone
            )
            db.add(new_customer)
            db.commit()
            db.refresh(new_customer)
            customer_id = new_customer.id
        else:
            customer_id = existing_customer.id
        
        # Create abandoned cart record
        new_cart = AbandonedCart(
            customer_id=customer_id,
            shopify_cart_token=payload.token,
            checkout_url=payload.abandoned_checkout_url,
            cart_total=float(payload.total_price),
            currency=payload.currency,
            cart_items=[item.dict() for item in payload.line_items],
            abandoned_at=datetime.fromisoformat(payload.created_at.replace('Z', '+00:00'))
        )
        db.add(new_cart)
        db.commit()
        db.refresh(new_cart)
        
        # TODO: Trigger n8n workflow for email sequence
        
        return {
            "status": "success",
            "cart_id": new_cart.id,
            "customer_id": customer_id,
            "message": "Abandoned cart recorded successfully"
        }
    
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

# Manual test endpoint to simulate abandoned cart
@app.post("/api/carts/test")
async def create_test_cart(db: Session = Depends(get_db)):
    """Create a test abandoned cart for testing"""
    # Get or create test customer
    test_customer = db.query(Customer).filter(
        Customer.email == "test@example.com"
    ).first()
    
    if not test_customer:
        test_customer = Customer(
            email="test@example.com",
            first_name="Test",
            last_name="Customer",
            phone="555-1234"
        )
        db.add(test_customer)
        db.commit()
        db.refresh(test_customer)
    
    # Create abandoned cart with unique token each time
    import random
    unique_token = f"test_token_{random.randint(1000, 9999)}"
    
    test_cart = AbandonedCart(
        customer_id=test_customer.id,
        shopify_cart_token=unique_token,
        checkout_url="https://angelboutique.ca/checkout/test123",
        cart_total=129.99,
        currency="CAD",
        cart_items=[
            {
                "title": "Baptism Dress",
                "quantity": 1,
                "price": "129.99",
                "product_id": 12345
            }
        ],
        abandoned_at=datetime.now()
    )
    db.add(test_cart)
    db.commit()
    db.refresh(test_cart)
    
    # Trigger n8n workflow for email sequence
    import httpx
    try:
        webhook_data = {
            "cart_id": test_cart.id,
            "customer_email": test_customer.email,
            "customer_name": f"{test_customer.first_name} {test_customer.last_name}",
            "checkout_url": test_cart.checkout_url,
            "cart_total": float(test_cart.cart_total),
            "currency": test_cart.currency,
            "items": test_cart.cart_items
        }
        
        # Send to n8n webhook
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "http://localhost:5678/webhook-test/abandoned-cart",
                json=webhook_data,
                timeout=5.0
            )
            print(f"n8n webhook response: {response.status_code}")
    except Exception as e:
        print(f"Failed to trigger n8n workflow: {e}")
    
    return {
        "status": "success",
        "cart": {
            "id": test_cart.id,
            "customer_email": test_customer.email,
            "cart_total": test_cart.cart_total,
            "items": test_cart.cart_items,
            "n8n_triggered": True
        }
    }