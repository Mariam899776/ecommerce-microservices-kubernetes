"""
Order Service - Microservice for order management
Provides REST API for creating and tracking orders
"""

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import sqlite3
import os
import json
import urllib.error
import urllib.request
from datetime import datetime
from enum import Enum

app = FastAPI(
    title="Order Service",
    description="Microservice for managing orders",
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

# Database configuration
DB_PATH = os.getenv("DB_PATH", "orders.db")

# Enums
class OrderStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"

# Pydantic models
class OrderItem(BaseModel):
    product_id: int
    quantity: int
    # The price the browser sent is kept only for reference: the total is built from the
    # catalog, so a client cannot set what it pays.
    price: Optional[float] = None

class CreateOrderRequest(BaseModel):
    user_id: str
    items: List[OrderItem]
    # Any total_price in the request body is ignored, so the field is not part of the model.
    shipping_address: str

class Order(BaseModel):
    id: Optional[int] = None
    user_id: str
    items: str  # JSON string
    total_price: float
    status: str
    shipping_address: str
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

class OrderStatusUpdate(BaseModel):
    status: OrderStatus

# Database initialization
def init_db():
    """Initialize SQLite database with orders table"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            items TEXT NOT NULL,
            total_price REAL NOT NULL,
            status TEXT DEFAULT 'pending',
            shipping_address TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    conn.commit()
    conn.close()

# Initialize database on startup
init_db()

# Where the prices come from. The catalog service owns them, so an order total is built
# from the catalog and never from the request body.
CATALOG_URL = os.getenv("CATALOG_URL", "http://catalog-service:8001")


def catalog_price(product_id: int) -> float:
    """Read one product's price from the catalog service."""
    url = f"{CATALOG_URL.rstrip('/')}/products/{product_id}"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            product = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Could not read the product from the catalog service") from exc
    price = product.get("price")
    if price is None:
        raise HTTPException(status_code=502, detail="The catalog service did not return a price")
    return float(price)


# Helper functions
def get_db_connection():
    """Get SQLite database connection"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def dict_from_row(row):
    """Convert SQLite row to dictionary"""
    if row is None:
        return None
    return dict(row)

# API Endpoints

@app.get("/health")
def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "order-service",
        "timestamp": datetime.utcnow().isoformat()
    }

@app.post("/orders", response_model=Order)
def create_order(order_request: CreateOrderRequest):
    """Create a new order, priced from the catalog"""
    if not order_request.items:
        raise HTTPException(status_code=400, detail="An order needs at least one item")

    # Price every line from the catalog and add the money up in cents, so the total is
    # the server's own number whatever the request body said.
    items = []
    total_cents = 0
    for item in order_request.items:
        if item.quantity < 1:
            raise HTTPException(status_code=400, detail="Item quantity must be at least 1")
        price = catalog_price(item.product_id)
        total_cents += int(round(price * 100)) * item.quantity
        items.append({"product_id": item.product_id, "quantity": item.quantity, "price": price})

    conn = get_db_connection()
    cursor = conn.cursor()
    
    items_json = json.dumps(items)
    
    cursor.execute("""
        INSERT INTO orders (user_id, items, total_price, status, shipping_address)
        VALUES (?, ?, ?, ?, ?)
    """, (
        order_request.user_id,
        items_json,
        total_cents / 100,
        OrderStatus.PENDING.value,
        order_request.shipping_address
    ))
    
    order_id = cursor.lastrowid
    conn.commit()
    
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    new_order = cursor.fetchone()
    conn.close()
    
    return dict_from_row(new_order)

@app.get("/orders/{order_id}", response_model=Order)
def get_order(order_id: int):
    """Get a specific order by ID"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    order = cursor.fetchone()
    conn.close()
    
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    
    return dict_from_row(order)

@app.get("/orders", response_model=List[Order])
def list_orders(
    user_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100)
):
    """
    List orders with optional filtering
    
    Query parameters:
    - user_id: Filter by user ID
    - status: Filter by order status
    - skip: Number of orders to skip (pagination)
    - limit: Number of orders to return (pagination)
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if user_id and status:
        cursor.execute("""
            SELECT * FROM orders 
            WHERE user_id = ? AND status = ? 
            ORDER BY id DESC 
            LIMIT ? OFFSET ?
        """, (user_id, status, limit, skip))
    elif user_id:
        cursor.execute("""
            SELECT * FROM orders 
            WHERE user_id = ? 
            ORDER BY id DESC 
            LIMIT ? OFFSET ?
        """, (user_id, limit, skip))
    elif status:
        cursor.execute("""
            SELECT * FROM orders 
            WHERE status = ? 
            ORDER BY id DESC 
            LIMIT ? OFFSET ?
        """, (status, limit, skip))
    else:
        cursor.execute("""
            SELECT * FROM orders 
            ORDER BY id DESC 
            LIMIT ? OFFSET ?
        """, (limit, skip))
    
    orders = [dict_from_row(row) for row in cursor.fetchall()]
    conn.close()
    
    return orders

@app.put("/orders/{order_id}/status", response_model=Order)
def update_order_status(order_id: int, status_update: OrderStatusUpdate):
    """Update the status of an order"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check if order exists
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Order not found")
    
    cursor.execute("""
        UPDATE orders 
        SET status = ?, updated_at = CURRENT_TIMESTAMP 
        WHERE id = ?
    """, (status_update.status.value, order_id))
    
    conn.commit()
    
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    updated_order = cursor.fetchone()
    conn.close()
    
    return dict_from_row(updated_order)

@app.delete("/orders/{order_id}")
def cancel_order(order_id: int):
    """Cancel an order"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check if order exists
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    order = cursor.fetchone()
    
    if not order:
        conn.close()
        raise HTTPException(status_code=404, detail="Order not found")
    
    if order["status"] == OrderStatus.DELIVERED.value:
        conn.close()
        raise HTTPException(status_code=400, detail="Cannot cancel delivered order")
    
    cursor.execute("""
        UPDATE orders 
        SET status = ?, updated_at = CURRENT_TIMESTAMP 
        WHERE id = ?
    """, (OrderStatus.CANCELLED.value, order_id))
    
    conn.commit()
    
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    cancelled_order = cursor.fetchone()
    conn.close()
    
    return {
        "message": "Order cancelled successfully",
        "order": dict_from_row(cancelled_order)
    }

@app.get("/orders/{order_id}/status")
def get_order_status(order_id: int):
    """Get the status of an order"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT id, status, updated_at FROM orders WHERE id = ?", (order_id,))
    order = cursor.fetchone()
    conn.close()
    
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    
    return {
        "order_id": order["id"],
        "status": order["status"],
        "updated_at": order["updated_at"]
    }

@app.get("/orders/user/{user_id}", response_model=List[Order])
def get_user_orders(user_id: str):
    """Get all orders for a specific user"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT * FROM orders 
        WHERE user_id = ? 
        ORDER BY created_at DESC
    """, (user_id,))
    
    orders = [dict_from_row(row) for row in cursor.fetchall()]
    conn.close()
    
    return orders

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8003)
