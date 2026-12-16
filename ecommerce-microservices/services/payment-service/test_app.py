"""Tests for the payment service."""
import os
import sys

os.environ.pop("PAYMENTS_API_KEY", None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi.testclient import TestClient

import app as svc

client = TestClient(svc.app)


def test_the_amount_comes_from_the_order(monkeypatch):
    monkeypatch.setattr(svc, "order_totals", lambda oid: {"order_id": oid, "user_id": "u1", "total_price": 34.75})
    r = client.post("/payments", json={
        "order_id": 1, "user_id": "u1", "amount": 0.01, "method": "credit_card",
    })
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == 34.75


def test_paying_for_someone_elses_order_is_refused(monkeypatch):
    monkeypatch.setattr(svc, "order_totals", lambda oid: {"order_id": oid, "user_id": "u1", "total_price": 10.0})
    r = client.post("/payments", json={
        "order_id": 1, "user_id": "u2", "amount": 10.0, "method": "credit_card",
    })
    assert r.status_code == 409


def test_a_missing_order_is_reported(monkeypatch):
    from fastapi import HTTPException

    def missing(oid):
        raise HTTPException(404, "Order not found")

    monkeypatch.setattr(svc, "order_totals", missing)
    r = client.post("/payments", json={
        "order_id": 99, "user_id": "u1", "amount": 10.0, "method": "credit_card",
    })
    assert r.status_code == 404
