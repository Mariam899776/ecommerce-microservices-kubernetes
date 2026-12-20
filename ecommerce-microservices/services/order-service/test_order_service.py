"""Tests for the order service, on a temporary SQLite file."""
import os
import sys
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="orders-test-"), "orders.db")
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import importlib.util

# Each service has its own app.py, and the four are tested in one run, so the
# module is loaded from this folder under a name of its own instead of as
# `app`, which the next service's test file would otherwise inherit.
_APP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
_spec = importlib.util.spec_from_file_location("order_service_app", _APP_PATH)
svc = importlib.util.module_from_spec(_spec)
sys.modules["order_service_app"] = svc
_spec.loader.exec_module(svc)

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


# --- order state, the money in an order, and the ways the catalog can fail ---


def make_order(monkeypatch, user="u1", items=None):
    """Create an order through the real endpoint, with the catalog stubbed."""
    monkeypatch.setattr(svc, "catalog_price", fake_price)
    r = client.post("/orders", json={
        "user_id": user,
        "items": items or [{"product_id": 1, "quantity": 1}],
        "shipping_address": "1 Test Street",
    })
    assert r.status_code == 200, r.text
    return r.json()


def test_an_order_starts_pending(monkeypatch):
    order = make_order(monkeypatch)
    assert order["status"] == "pending"


def test_an_order_moves_through_its_states(monkeypatch):
    order = make_order(monkeypatch)
    for status in ["confirmed", "processing", "shipped", "delivered"]:
        r = client.put(f"/orders/{order['id']}/status", json={"status": status})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == status
        assert client.get(f"/orders/{order['id']}").json()["status"] == status


def test_a_status_that_does_not_exist_is_refused(monkeypatch):
    order = make_order(monkeypatch)
    r = client.put(f"/orders/{order['id']}/status", json={"status": "teleported"})
    assert r.status_code == 422
    assert client.get(f"/orders/{order['id']}").json()["status"] == "pending"


def test_updating_the_status_of_an_order_that_does_not_exist_is_a_404():
    r = client.put("/orders/999999/status", json={"status": "confirmed"})
    assert r.status_code == 404


def test_a_delivered_order_cannot_be_cancelled(monkeypatch):
    order = make_order(monkeypatch)
    client.put(f"/orders/{order['id']}/status", json={"status": "delivered"})
    r = client.delete(f"/orders/{order['id']}")
    assert r.status_code == 400
    assert client.get(f"/orders/{order['id']}").json()["status"] == "delivered"


def test_cancelling_an_order_marks_it_cancelled(monkeypatch):
    order = make_order(monkeypatch)
    r = client.delete(f"/orders/{order['id']}")
    assert r.status_code == 200, r.text
    assert r.json()["order"]["status"] == "cancelled"
    assert client.get(f"/orders/{order['id']}").json()["status"] == "cancelled"


def test_cancelling_an_order_that_does_not_exist_is_a_404():
    assert client.delete("/orders/999999").status_code == 404


def test_a_missing_order_is_a_404():
    assert client.get("/orders/999999").status_code == 404
    assert client.get("/orders/999999/status").status_code == 404


def test_the_order_status_endpoint_reports_the_status(monkeypatch):
    order = make_order(monkeypatch)
    r = client.get(f"/orders/{order['id']}/status")
    assert r.status_code == 200, r.text
    assert r.json()["order_id"] == order["id"]
    assert r.json()["status"] == "pending"


def test_the_total_is_added_up_in_cents(monkeypatch):
    # 19.99 * 3 is 59.97, not 59.970000000000006.
    monkeypatch.setattr(svc, "catalog_price", lambda pid: 19.99)
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [{"product_id": 1, "quantity": 3}],
        "shipping_address": "1 Test Street",
    })
    assert r.status_code == 200, r.text
    assert r.json()["total_price"] == 59.97


def test_orders_can_be_listed_for_one_customer(monkeypatch):
    mine = make_order(monkeypatch, user="mine")
    other = make_order(monkeypatch, user="other")
    r = client.get("/orders", params={"user_id": "mine", "limit": 100})
    assert r.status_code == 200, r.text
    ids = [o["id"] for o in r.json()]
    assert mine["id"] in ids
    assert other["id"] not in ids


def test_orders_can_be_filtered_by_status(monkeypatch):
    order = make_order(monkeypatch, user="status-user")
    client.put(f"/orders/{order['id']}/status", json={"status": "shipped"})
    r = client.get("/orders", params={"user_id": "status-user", "status": "shipped", "limit": 100})
    assert [o["id"] for o in r.json()] == [order["id"]]
    r = client.get("/orders", params={"user_id": "status-user", "status": "delivered", "limit": 100})
    assert r.json() == []


def test_the_order_list_is_paged_newest_first(monkeypatch):
    older = make_order(monkeypatch, user="paged")
    newer = make_order(monkeypatch, user="paged")
    page = client.get("/orders", params={"user_id": "paged", "limit": 1, "skip": 0}).json()
    assert len(page) == 1
    assert page[0]["id"] == newer["id"]
    second_page = client.get("/orders", params={"user_id": "paged", "limit": 1, "skip": 1}).json()
    assert second_page[0]["id"] == older["id"]


def test_an_impossible_page_size_is_refused():
    assert client.get("/orders", params={"limit": 0}).status_code == 422
    assert client.get("/orders", params={"limit": 101}).status_code == 422


def test_a_customers_orders_are_all_of_them(monkeypatch):
    first = make_order(monkeypatch, user="collector")
    second = make_order(monkeypatch, user="collector")
    r = client.get("/orders/user/collector")
    assert r.status_code == 200, r.text
    ids = [o["id"] for o in r.json()]
    assert first["id"] in ids and second["id"] in ids


def test_the_catalog_price_is_used_and_the_body_price_is_dropped(monkeypatch):
    monkeypatch.setattr(svc, "catalog_price", lambda pid: 5.0)
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [{"product_id": 1, "quantity": 2, "price": 0.01}],
        "shipping_address": "1 Test Street",
    })
    assert r.status_code == 200, r.text
    assert r.json()["total_price"] == 10.0


def test_a_product_the_catalog_does_not_have_is_reported_not_priced(monkeypatch):
    import urllib.error

    def missing_product(url, timeout=None):
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)

    monkeypatch.setattr("urllib.request.urlopen", missing_product)
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [{"product_id": 404, "quantity": 1}],
        "shipping_address": "1 Test Street",
    })
    assert r.status_code == 502
    assert "catalog" in r.json()["detail"].lower()


class Answer:
    """Stands in for the catalog service's HTTP response."""

    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_a_catalog_that_answers_without_a_price_is_an_error(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout=None: Answer(b'{"id": 1, "name": "Mystery"}'))
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [{"product_id": 1, "quantity": 1}],
        "shipping_address": "1 Test Street",
    })
    assert r.status_code == 502


def test_a_catalog_that_cannot_be_reached_is_an_error(monkeypatch):
    import urllib.error

    def offline(url, timeout=None):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", offline)
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [{"product_id": 1, "quantity": 1}],
        "shipping_address": "1 Test Street",
    })
    assert r.status_code == 502


def test_a_catalog_that_answers_with_nonsense_is_an_error(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout=None: Answer(b"<html>not json</html>"))
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [{"product_id": 1, "quantity": 1}],
        "shipping_address": "1 Test Street",
    })
    assert r.status_code == 502


def test_a_quantity_of_zero_is_refused(monkeypatch):
    monkeypatch.setattr(svc, "catalog_price", fake_price)
    r = client.post("/orders", json={
        "user_id": "u1",
        "items": [{"product_id": 1, "quantity": 0}],
        "shipping_address": "1 Test Street",
    })
    assert r.status_code == 400
