"""
Payment Service - Microservice for payment processing
Provides REST API for payment confirmation and processing (fake payments)
"""

import json
import os
import urllib.error
import urllib.request

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional, Dict
from datetime import datetime
from enum import Enum
import uuid

app = FastAPI(
    title="Payment Service",
    description="Microservice for processing payments",
    version="1.0.0"
)

# CORS middleware for cross-service communication
# Only origins listed in ALLOWED_ORIGINS may call this service from a browser.
# The dashboard talks to it server to server, so the normal value is empty.
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared key for this service. Set PAYMENTS_API_KEY here and in the dashboard.
# With it empty the service runs open, which is only for a local demo.
API_KEY = os.environ.get("PAYMENTS_API_KEY", "")


def require_key(x_api_key: str | None = Header(default=None)):
    if not API_KEY:
        return
    if x_api_key != API_KEY:
        raise HTTPException(401, "missing or wrong api key")


# In-memory database for payments
# Structure: {payment_id: {order_id, user_id, amount, status, method, created_at, updated_at}}
payments: Dict[str, dict] = {}

# Enums
class PaymentStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    REFUNDED = "refunded"

class PaymentMethod(str, Enum):
    CREDIT_CARD = "credit_card"
    DEBIT_CARD = "debit_card"
    PAYPAL = "paypal"
    BANK_TRANSFER = "bank_transfer"

# Pydantic models
class ProcessPaymentRequest(BaseModel):
    order_id: int
    user_id: str
    # Any amount in the request body is ignored: the order service knows what the order
    # costs, so the field is not part of the model.
    method: PaymentMethod
    card_last_four: Optional[str] = None

class Payment(BaseModel):
    payment_id: str
    order_id: int
    user_id: str
    amount: float
    status: str
    method: str
    card_last_four: Optional[str] = None
    created_at: str
    updated_at: str

class PaymentStatusUpdate(BaseModel):
    status: PaymentStatus

# The order service owns what an order costs, so the amount is read from it instead of
# from the request body.
ORDER_SERVICE_URL = os.environ.get("ORDER_SERVICE_URL", "http://order-service:8003")


def order_totals(order_id: int) -> dict:
    """Read the order's own total and owner from the order service."""
    url = f"{ORDER_SERVICE_URL.rstrip('/')}/orders/{order_id}"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise HTTPException(404, "Order not found") from exc
        raise HTTPException(502, "The order service could not answer") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise HTTPException(502, "Could not read the order from the order service") from exc


# Helper functions
def generate_payment_id():
    """Generate a unique payment ID"""
    return str(uuid.uuid4())

# API Endpoints

@app.get("/health")
def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "payment-service",
        "timestamp": datetime.utcnow().isoformat()
    }

@app.post("/payments", response_model=Payment, dependencies=[Depends(require_key)])
def process_payment(payment_request: ProcessPaymentRequest):
    """Process a payment for an order, for the amount the order service reports"""
    order = order_totals(payment_request.order_id)
    if order.get("user_id") and str(order["user_id"]) != str(payment_request.user_id):
        raise HTTPException(409, "That order belongs to another customer")
    try:
        amount = round(float(order["total_price"]), 2)
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(502, "The order service did not return a total") from exc
    payment_id = generate_payment_id()
    
    # Simulate payment processing - in real world, integrate with payment gateway
    # For demo, randomly succeed or fail (90% success rate)
    import random
    success = random.random() < 0.9
    
    payment = {
        "payment_id": payment_id,
        "order_id": payment_request.order_id,
        "user_id": payment_request.user_id,
        "amount": amount,
        "status": PaymentStatus.COMPLETED.value if success else PaymentStatus.FAILED.value,
        "method": payment_request.method.value,
        "card_last_four": payment_request.card_last_four,
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat()
    }
    
    payments[payment_id] = payment
    
    return payment

@app.get("/payments/{payment_id}", response_model=Payment, dependencies=[Depends(require_key)])
def get_payment(payment_id: str):
    """Get a specific payment by ID"""
    if payment_id not in payments:
        raise HTTPException(status_code=404, detail="Payment not found")
    
    return payments[payment_id]

@app.get("/payments", response_model=List[Payment], dependencies=[Depends(require_key)])
def list_payments(
    order_id: Optional[int] = Query(None),
    user_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100)
):
    """
    List payments with optional filtering
    
    Query parameters:
    - order_id: Filter by order ID
    - user_id: Filter by user ID
    - status: Filter by payment status
    - skip: Number of payments to skip (pagination)
    - limit: Number of payments to return (pagination)
    """
    filtered_payments = list(payments.values())
    
    if order_id:
        filtered_payments = [p for p in filtered_payments if p["order_id"] == order_id]
    
    if user_id:
        filtered_payments = [p for p in filtered_payments if p["user_id"] == user_id]
    
    if status:
        filtered_payments = [p for p in filtered_payments if p["status"] == status]
    
    # Sort by creation time (newest first)
    filtered_payments.sort(key=lambda x: x["created_at"], reverse=True)
    
    # Apply pagination
    return filtered_payments[skip:skip + limit]

@app.put("/payments/{payment_id}/status", response_model=Payment, dependencies=[Depends(require_key)])
def update_payment_status(payment_id: str, status_update: PaymentStatusUpdate):
    """Update the status of a payment"""
    if payment_id not in payments:
        raise HTTPException(status_code=404, detail="Payment not found")
    
    payment = payments[payment_id]
    payment["status"] = status_update.status.value
    payment["updated_at"] = datetime.utcnow().isoformat()
    
    return payment

@app.post("/payments/{payment_id}/refund", response_model=Payment, dependencies=[Depends(require_key)])
def refund_payment(payment_id: str):
    """Refund a payment"""
    if payment_id not in payments:
        raise HTTPException(status_code=404, detail="Payment not found")
    
    payment = payments[payment_id]
    
    if payment["status"] != PaymentStatus.COMPLETED.value:
        raise HTTPException(status_code=400, detail="Can only refund completed payments")
    
    payment["status"] = PaymentStatus.REFUNDED.value
    payment["updated_at"] = datetime.utcnow().isoformat()
    
    return payment

@app.get("/payments/order/{order_id}", dependencies=[Depends(require_key)])
def get_order_payment(order_id: int):
    """Get payment information for a specific order"""
    order_payments = [p for p in payments.values() if p["order_id"] == order_id]
    
    if not order_payments:
        raise HTTPException(status_code=404, detail="No payment found for this order")
    
    # Return the most recent payment for the order
    return max(order_payments, key=lambda x: x["created_at"])

@app.get("/payments/user/{user_id}", dependencies=[Depends(require_key)])
def get_user_payments(user_id: str):
    """Get all payments for a specific user"""
    user_payments = [p for p in payments.values() if p["user_id"] == user_id]
    
    # Sort by creation time (newest first)
    user_payments.sort(key=lambda x: x["created_at"], reverse=True)
    
    return user_payments

@app.get("/payments/{payment_id}/status", dependencies=[Depends(require_key)])
def get_payment_status(payment_id: str):
    """Get the status of a payment"""
    if payment_id not in payments:
        raise HTTPException(status_code=404, detail="Payment not found")
    
    payment = payments[payment_id]
    
    return {
        "payment_id": payment_id,
        "order_id": payment["order_id"],
        "status": payment["status"],
        "updated_at": payment["updated_at"]
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8004)
