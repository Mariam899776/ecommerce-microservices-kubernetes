"""
Catalog Service - Microservice for product catalog management
Provides REST API for product CRUD operations
"""

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import sqlite3
import os
from datetime import datetime
import json

app = FastAPI(
    title="Catalog Service",
    description="Microservice for managing product catalog",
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
DB_PATH = os.getenv("DB_PATH", "catalog.db")

# Pydantic models
class Product(BaseModel):
    id: Optional[int] = None
    name: str
    description: str
    price: float
    stock: int
    category: str
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

class ProductUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    price: Optional[float] = None
    stock: Optional[int] = None
    category: Optional[str] = None

# Database initialization
def init_db():
    """Initialize SQLite database with products table"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            price REAL NOT NULL,
            stock INTEGER NOT NULL DEFAULT 0,
            category TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Insert sample products if table is empty
    cursor.execute("SELECT COUNT(*) FROM products")
    if cursor.fetchone()[0] == 0:
        sample_products = [
            ("Laptop", "High-performance laptop", 999.99, 10, "Electronics"),
            ("Mouse", "Wireless mouse", 29.99, 50, "Accessories"),
            ("Keyboard", "Mechanical keyboard", 79.99, 30, "Accessories"),
            ("Monitor", "4K monitor", 399.99, 15, "Electronics"),
            ("Headphones", "Noise-cancelling headphones", 199.99, 25, "Audio"),
        ]
        
        for product in sample_products:
            cursor.execute("""
                INSERT INTO products (name, description, price, stock, category)
                VALUES (?, ?, ?, ?, ?)
            """, product)
    
    conn.commit()
    conn.close()

# Initialize database on startup
init_db()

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
        "service": "catalog-service",
        "timestamp": datetime.utcnow().isoformat()
    }

@app.get("/products", response_model=List[Product])
def list_products(
    category: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100)
):
    """
    List all products with optional filtering
    
    Query parameters:
    - category: Filter by product category
    - skip: Number of products to skip (pagination)
    - limit: Number of products to return (pagination)
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if category:
        cursor.execute("""
            SELECT * FROM products 
            WHERE category = ? 
            ORDER BY id 
            LIMIT ? OFFSET ?
        """, (category, limit, skip))
    else:
        cursor.execute("""
            SELECT * FROM products 
            ORDER BY id 
            LIMIT ? OFFSET ?
        """, (limit, skip))
    
    products = [dict_from_row(row) for row in cursor.fetchall()]
    conn.close()
    
    return products

@app.get("/products/{product_id}", response_model=Product)
def get_product(product_id: int):
    """Get a specific product by ID"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM products WHERE id = ?", (product_id,))
    product = cursor.fetchone()
    conn.close()
    
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    
    return dict_from_row(product)

@app.post("/products", response_model=Product)
def create_product(product: Product):
    """Create a new product"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        INSERT INTO products (name, description, price, stock, category)
        VALUES (?, ?, ?, ?, ?)
    """, (product.name, product.description, product.price, product.stock, product.category))
    
    product_id = cursor.lastrowid
    conn.commit()
    
    cursor.execute("SELECT * FROM products WHERE id = ?", (product_id,))
    new_product = cursor.fetchone()
    conn.close()
    
    return dict_from_row(new_product)

@app.put("/products/{product_id}", response_model=Product)
def update_product(product_id: int, product_update: ProductUpdate):
    """Update an existing product"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check if product exists
    cursor.execute("SELECT * FROM products WHERE id = ?", (product_id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Product not found")
    
    # Build update query dynamically
    update_fields = []
    update_values = []
    
    if product_update.name is not None:
        update_fields.append("name = ?")
        update_values.append(product_update.name)
    if product_update.description is not None:
        update_fields.append("description = ?")
        update_values.append(product_update.description)
    if product_update.price is not None:
        update_fields.append("price = ?")
        update_values.append(product_update.price)
    if product_update.stock is not None:
        update_fields.append("stock = ?")
        update_values.append(product_update.stock)
    if product_update.category is not None:
        update_fields.append("category = ?")
        update_values.append(product_update.category)
    
    if not update_fields:
        conn.close()
        raise HTTPException(status_code=400, detail="No fields to update")
    
    update_fields.append("updated_at = CURRENT_TIMESTAMP")
    update_values.append(product_id)
    
    query = f"UPDATE products SET {', '.join(update_fields)} WHERE id = ?"
    cursor.execute(query, update_values)
    conn.commit()
    
    cursor.execute("SELECT * FROM products WHERE id = ?", (product_id,))
    updated_product = cursor.fetchone()
    conn.close()
    
    return dict_from_row(updated_product)

@app.delete("/products/{product_id}")
def delete_product(product_id: int):
    """Delete a product"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check if product exists
    cursor.execute("SELECT * FROM products WHERE id = ?", (product_id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Product not found")
    
    cursor.execute("DELETE FROM products WHERE id = ?", (product_id,))
    conn.commit()
    conn.close()
    
    return {"message": "Product deleted successfully", "product_id": product_id}

@app.get("/products/{product_id}/stock")
def check_stock(product_id: int):
    """Check stock availability for a product"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT id, name, stock FROM products WHERE id = ?", (product_id,))
    product = cursor.fetchone()
    conn.close()
    
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    
    return {
        "product_id": product["id"],
        "name": product["name"],
        "stock": product["stock"],
        "available": product["stock"] > 0
    }

@app.post("/products/{product_id}/reserve")
def reserve_stock(product_id: int, quantity: int = Query(1, ge=1)):
    """Reserve stock for a product (used by order service)"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM products WHERE id = ?", (product_id,))
    product = cursor.fetchone()
    
    if not product:
        conn.close()
        raise HTTPException(status_code=404, detail="Product not found")
    
    if product["stock"] < quantity:
        conn.close()
        raise HTTPException(status_code=400, detail="Insufficient stock")
    
    cursor.execute("""
        UPDATE products 
        SET stock = stock - ? 
        WHERE id = ?
    """, (quantity, product_id))
    
    conn.commit()
    
    cursor.execute("SELECT * FROM products WHERE id = ?", (product_id,))
    updated_product = cursor.fetchone()
    conn.close()
    
    return {
        "product_id": product_id,
        "reserved_quantity": quantity,
        "remaining_stock": updated_product["stock"]
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
