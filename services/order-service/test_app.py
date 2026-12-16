"""Tests for the order service, on a temporary SQLite file."""
import os
import sys
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="orders-test-"), "orders.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app as svc

client = TestClient(svc.app)

PRICES = {1: 12.5, 2: 3.25}


def fake_price(product_id):
    return PRICES[product_id]


def test_total_is_built_from_the_catalog_not_the_request(monkeypatch):
    monkeypatch.setattr(svc, "catalog_price", fake_price)
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [
            {"product_id": 1, "quantity": 2, "price": 0.01},
            {"product_id": 2, "quantity": 3, "price": 0.01},
        ],
        "total_price": 0.01,
        "shipping_address": "1 Test Street",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    # 12.50 * 2 + 3.25 * 3 = 34.75, whatever the body claimed
    assert body["total_price"] == 34.75
    assert '"price": 12.5' in body["items"]
    assert "0.01" not in body["items"]


def test_an_order_without_items_is_refused(monkeypatch):
    monkeypatch.setattr(svc, "catalog_price", fake_price)
    r = client.post("/orders", json={"user_id": "u1", "items": [], "shipping_address": "x"})
    assert r.status_code == 400


def test_a_negative_quantity_is_refused(monkeypatch):
    monkeypatch.setattr(svc, "catalog_price", fake_price)
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [{"product_id": 1, "quantity": -5}],
        "shipping_address": "x",
    })
    assert r.status_code == 400


def test_an_unreachable_catalog_is_an_error_not_a_trusted_price(monkeypatch):
    def broken(product_id):
        raise HTTPException(502, "Could not read the product from the catalog service")

    monkeypatch.setattr(svc, "catalog_price", broken)
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [{"product_id": 1, "quantity": 1, "price": 0.01}],
        "total_price": 0.01,
        "shipping_address": "x",
    })
    assert r.status_code == 502
