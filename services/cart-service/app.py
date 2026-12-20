"""
Cart Service - Microservice for shopping cart management
Provides REST API for cart operations (add, remove, view items)
"""

import os

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Optional, Dict
from datetime import datetime
import uuid

app = FastAPI(
    title="Cart Service",
    description="Microservice for managing shopping carts",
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

# In-memory database for carts
# Structure: {user_id: {items: [{product_id, quantity, price}], created_at, updated_at}}
carts: Dict[str, dict] = {}

# Pydantic models
class CartItem(BaseModel):
    product_id: int
    quantity: int
    price: float

class AddToCartRequest(BaseModel):
    product_id: int
    # One line has to be at least one unit: a quantity of zero or below would let a
    # request take money off a cart instead of adding it.
    quantity: int = Field(1, ge=1)
    price: float

class UpdateCartItemRequest(BaseModel):
    quantity: int

class Cart(BaseModel):
    user_id: str
    items: List[CartItem]
    total_price: float
    created_at: str
    updated_at: str

# Helper functions
def get_or_create_cart(user_id: str) -> dict:
    """Get or create a cart for a user"""
    if user_id not in carts:
        carts[user_id] = {
            "items": [],
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat()
        }
    return carts[user_id]

def calculate_total(items: List[dict]) -> float:
    """Calculate total price of items in cart, rounded to whole cents"""
    # Prices are floats, so three items at 0.10 add up to 0.30000000000000004 and a
    # checkout page would show that number to a customer. Money is rounded once, at
    # the end, the way the order service does it.
    return round(sum(item["price"] * item["quantity"] for item in items), 2)

# API Endpoints

@app.get("/health")
def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "cart-service",
        "timestamp": datetime.utcnow().isoformat()
    }

@app.get("/carts/{user_id}", response_model=Cart)
def get_cart(user_id: str):
    """Get cart for a specific user"""
    cart = get_or_create_cart(user_id)
    
    return {
        "user_id": user_id,
        "items": cart["items"],
        "total_price": calculate_total(cart["items"]),
        "created_at": cart["created_at"],
        "updated_at": cart["updated_at"]
    }

@app.post("/carts/{user_id}/items", response_model=Cart)
def add_to_cart(user_id: str, item: AddToCartRequest):
    """Add an item to the cart"""
    cart = get_or_create_cart(user_id)
    
    # Check if item already exists in cart
    existing_item = next(
        (i for i in cart["items"] if i["product_id"] == item.product_id),
        None
    )
    
    if existing_item:
        # Update quantity if item exists
        existing_item["quantity"] += item.quantity
    else:
        # Add new item
        cart["items"].append({
            "product_id": item.product_id,
            "quantity": item.quantity,
            "price": item.price
        })
    
    cart["updated_at"] = datetime.utcnow().isoformat()
    
    return {
        "user_id": user_id,
        "items": cart["items"],
        "total_price": calculate_total(cart["items"]),
        "created_at": cart["created_at"],
        "updated_at": cart["updated_at"]
    }

@app.put("/carts/{user_id}/items/{product_id}", response_model=Cart)
def update_cart_item(user_id: str, product_id: int, request: UpdateCartItemRequest):
    """Update quantity of an item in the cart"""
    cart = get_or_create_cart(user_id)
    
    item = next(
        (i for i in cart["items"] if i["product_id"] == product_id),
        None
    )
    
    if not item:
        raise HTTPException(status_code=404, detail="Item not found in cart")
    
    if request.quantity <= 0:
        # Remove item if quantity is 0 or negative
        cart["items"].remove(item)
    else:
        item["quantity"] = request.quantity
    
    cart["updated_at"] = datetime.utcnow().isoformat()
    
    return {
        "user_id": user_id,
        "items": cart["items"],
        "total_price": calculate_total(cart["items"]),
        "created_at": cart["created_at"],
        "updated_at": cart["updated_at"]
    }

@app.delete("/carts/{user_id}/items/{product_id}", response_model=Cart)
def remove_from_cart(user_id: str, product_id: int):
    """Remove an item from the cart"""
    cart = get_or_create_cart(user_id)
    
    item = next(
        (i for i in cart["items"] if i["product_id"] == product_id),
        None
    )
    
    if not item:
        raise HTTPException(status_code=404, detail="Item not found in cart")
    
    cart["items"].remove(item)
    cart["updated_at"] = datetime.utcnow().isoformat()
    
    return {
        "user_id": user_id,
        "items": cart["items"],
        "total_price": calculate_total(cart["items"]),
        "created_at": cart["created_at"],
        "updated_at": cart["updated_at"]
    }

@app.delete("/carts/{user_id}")
def clear_cart(user_id: str):
    """Clear all items from the cart"""
    if user_id in carts:
        carts[user_id]["items"] = []
        carts[user_id]["updated_at"] = datetime.utcnow().isoformat()
        return {"message": "Cart cleared successfully", "user_id": user_id}
    
    raise HTTPException(status_code=404, detail="Cart not found")

@app.post("/carts/{user_id}/checkout")
def checkout_cart(user_id: str):
    """Checkout cart (returns cart summary for order creation)"""
    cart = get_or_create_cart(user_id)
    
    if not cart["items"]:
        raise HTTPException(status_code=400, detail="Cart is empty")
    
    checkout_data = {
        "user_id": user_id,
        "items": cart["items"],
        "total_price": calculate_total(cart["items"]),
        "checkout_time": datetime.utcnow().isoformat()
    }
    
    # Clear cart after checkout
    cart["items"] = []
    cart["updated_at"] = datetime.utcnow().isoformat()
    
    return checkout_data

@app.get("/carts/{user_id}/summary")
def get_cart_summary(user_id: str):
    """Get a summary of the cart"""
    cart = get_or_create_cart(user_id)
    
    return {
        "user_id": user_id,
        "item_count": len(cart["items"]),
        "total_price": calculate_total(cart["items"]),
        "items": cart["items"]
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
