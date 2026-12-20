"""Tests for the payment service."""
import os
import sys

os.environ.pop("PAYMENTS_API_KEY", None)
from fastapi.testclient import TestClient

import importlib.util

# Each service has its own app.py, and the four are tested in one run, so the
# module is loaded from this folder under a name of its own instead of as
# `app`, which the next service's test file would otherwise inherit.
_APP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
_spec = importlib.util.spec_from_file_location("payment_service_app", _APP_PATH)
svc = importlib.util.module_from_spec(_spec)
sys.modules["payment_service_app"] = svc
_spec.loader.exec_module(svc)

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


# --- payment outcomes, the API key, refunds, and the ways the order service can fail ---

import pytest


@pytest.fixture(autouse=True)
def clean_state():
    """Each test starts with no payments and no key, as a fresh container would."""
    svc.payments.clear()
    svc.API_KEY = ""
    yield
    svc.payments.clear()
    svc.API_KEY = ""


def an_order(monkeypatch, order_id=1, user="u1", total=34.75):
    monkeypatch.setattr(
        svc, "order_totals",
        lambda oid: {"order_id": oid, "user_id": user, "total_price": total},
    )


def pay(monkeypatch, order_id=1, user="u1", method="credit_card", **kwargs):
    an_order(monkeypatch, order_id=order_id, user=user, **kwargs)
    return client.post("/payments", json={
        "order_id": order_id, "user_id": user, "method": method,
    })


def test_a_payment_that_goes_through_is_completed(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    r = pay(monkeypatch)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "completed"
    assert body["amount"] == 34.75
    assert body["method"] == "credit_card"
    # It is stored, so the customer can look it up afterwards.
    assert client.get(f"/payments/{body['payment_id']}").json()["status"] == "completed"


def test_a_declined_payment_is_recorded_as_failed(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.99)
    r = pay(monkeypatch)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "failed"
    assert client.get(f"/payments/{body['payment_id']}").json()["status"] == "failed"


def test_the_amount_is_rounded_to_cents(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    r = pay(monkeypatch, total=34.756)
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == 34.76


def test_every_payment_gets_its_own_id(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    first = pay(monkeypatch, order_id=1).json()
    second = pay(monkeypatch, order_id=2).json()
    assert first["payment_id"] != second["payment_id"]


def test_an_order_without_a_total_is_an_error(monkeypatch):
    monkeypatch.setattr(svc, "order_totals", lambda oid: {"order_id": oid, "user_id": "u1"})
    r = client.post("/payments", json={"order_id": 1, "user_id": "u1", "method": "credit_card"})
    assert r.status_code == 502


def test_an_unreachable_order_service_is_an_error(monkeypatch):
    import urllib.error

    def offline(url, timeout=None):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", offline)
    r = client.post("/payments", json={"order_id": 1, "user_id": "u1", "method": "credit_card"})
    assert r.status_code == 502


def test_an_order_service_failure_is_a_502(monkeypatch):
    import urllib.error

    def broken(url, timeout=None):
        raise urllib.error.HTTPError(url, 500, "Internal Server Error", None, None)

    monkeypatch.setattr("urllib.request.urlopen", broken)
    r = client.post("/payments", json={"order_id": 1, "user_id": "u1", "method": "credit_card"})
    assert r.status_code == 502


def test_an_order_that_does_not_exist_is_a_404_from_the_order_service(monkeypatch):
    import urllib.error

    def missing(url, timeout=None):
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)

    monkeypatch.setattr("urllib.request.urlopen", missing)
    r = client.post("/payments", json={"order_id": 999, "user_id": "u1", "method": "credit_card"})
    assert r.status_code == 404


def test_a_payment_method_that_does_not_exist_is_refused(monkeypatch):
    an_order(monkeypatch)
    r = client.post("/payments", json={"order_id": 1, "user_id": "u1", "method": "goat"})
    assert r.status_code == 422


def test_a_missing_payment_is_a_404():
    assert client.get("/payments/nope").status_code == 404
    assert client.get("/payments/nope/status").status_code == 404
    assert client.post("/payments/nope/refund").status_code == 404


def test_the_status_endpoint_reports_the_payment(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    payment = pay(monkeypatch).json()
    r = client.get(f"/payments/{payment['payment_id']}/status")
    assert r.status_code == 200, r.text
    assert r.json()["payment_id"] == payment["payment_id"]
    assert r.json()["status"] == "completed"


def test_a_completed_payment_can_be_refunded(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    payment = pay(monkeypatch).json()
    r = client.post(f"/payments/{payment['payment_id']}/refund")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "refunded"
    assert client.get(f"/payments/{payment['payment_id']}").json()["status"] == "refunded"


def test_a_payment_can_only_be_refunded_once(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    payment = pay(monkeypatch).json()
    assert client.post(f"/payments/{payment['payment_id']}/refund").status_code == 200
    r = client.post(f"/payments/{payment['payment_id']}/refund")
    assert r.status_code == 400


def test_a_failed_payment_cannot_be_refunded(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.99)
    payment = pay(monkeypatch).json()
    r = client.post(f"/payments/{payment['payment_id']}/refund")
    assert r.status_code == 400
    assert client.get(f"/payments/{payment['payment_id']}").json()["status"] == "failed"


def test_a_payment_status_can_be_moved_on(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    payment = pay(monkeypatch).json()
    r = client.put(f"/payments/{payment['payment_id']}/status", json={"status": "processing"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "processing"


def test_a_payment_status_that_does_not_exist_is_refused(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    payment = pay(monkeypatch).json()
    r = client.put(f"/payments/{payment['payment_id']}/status", json={"status": "refunded-ish"})
    assert r.status_code == 422


def test_updating_the_status_of_a_missing_payment_is_a_404():
    r = client.put("/payments/nope/status", json={"status": "processing"})
    assert r.status_code == 404


def test_payments_can_be_listed_for_one_order(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    mine = pay(monkeypatch, order_id=1).json()
    other = pay(monkeypatch, order_id=2).json()
    r = client.get("/payments", params={"order_id": 1, "limit": 100})
    assert r.status_code == 200, r.text
    ids = [p["payment_id"] for p in r.json()]
    assert ids == [mine["payment_id"]]
    assert other["payment_id"] not in ids


def test_payments_can_be_filtered_by_status(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    completed = pay(monkeypatch, order_id=1).json()
    client.post(f"/payments/{completed['payment_id']}/refund")
    r = client.get("/payments", params={"status": "refunded", "limit": 100})
    assert [p["payment_id"] for p in r.json()] == [completed["payment_id"]]


def test_payments_can_be_listed_for_one_customer(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    mine = pay(monkeypatch, order_id=1, user="mine").json()
    other = pay(monkeypatch, order_id=2, user="other").json()
    r = client.get("/payments/user/mine")
    assert r.status_code == 200, r.text
    ids = [p["payment_id"] for p in r.json()]
    assert mine["payment_id"] in ids
    assert other["payment_id"] not in ids


def test_the_payment_list_is_paged(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    for order_id in range(1, 4):
        pay(monkeypatch, order_id=order_id, user="paged")
    first = client.get("/payments", params={"user_id": "paged", "limit": 2}).json()
    rest = client.get("/payments", params={"user_id": "paged", "limit": 2, "skip": 2}).json()
    assert len(first) == 2
    assert len(rest) == 1
    assert {p["payment_id"] for p in first}.isdisjoint({p["payment_id"] for p in rest})


def test_the_newest_payment_for_an_order_is_the_one_reported(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    older = pay(monkeypatch, order_id=7).json()
    # Push the first payment into the past so the order of the two is unambiguous.
    svc.payments[older["payment_id"]]["created_at"] = "2000-01-01T00:00:00"
    newer = pay(monkeypatch, order_id=7).json()
    r = client.get("/payments/order/7")
    assert r.status_code == 200, r.text
    assert r.json()["payment_id"] == newer["payment_id"]


def test_an_order_with_no_payment_is_a_404():
    assert client.get("/payments/order/404").status_code == 404


def test_the_api_key_is_required_when_one_is_configured(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    an_order(monkeypatch)
    svc.API_KEY = "s3cret"
    body = {"order_id": 1, "user_id": "u1", "method": "credit_card"}

    assert client.post("/payments", json=body).status_code == 401
    assert client.post("/payments", json=body, headers={"x-api-key": "wrong"}).status_code == 401
    assert client.get("/payments").status_code == 401

    r = client.post("/payments", json=body, headers={"x-api-key": "s3cret"})
    assert r.status_code == 200, r.text


def test_the_service_is_open_when_no_key_is_configured(monkeypatch):
    monkeypatch.setattr("random.random", lambda: 0.0)
    r = pay(monkeypatch)
    assert r.status_code == 200
    assert client.get("/payments").status_code == 200
