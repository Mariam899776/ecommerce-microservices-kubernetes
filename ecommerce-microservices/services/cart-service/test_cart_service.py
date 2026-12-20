"""Tests for the cart service: what a cart adds up to, and what it refuses."""
import os
import sys

import pytest
from fastapi.testclient import TestClient

import importlib.util

# Each service has its own app.py, and the four are tested in one run, so the
# module is loaded from this folder under a name of its own instead of as
# `app`, which the next service's test file would otherwise inherit.
_APP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
_spec = importlib.util.spec_from_file_location("cart_service_app", _APP_PATH)
svc = importlib.util.module_from_spec(_spec)
sys.modules["cart_service_app"] = svc
_spec.loader.exec_module(svc)

client = TestClient(svc.app)


@pytest.fixture(autouse=True)
def empty_carts():
    """Every test starts with no carts; the service keeps them in module memory."""
    svc.carts.clear()
    yield
    svc.carts.clear()


def add(user, product_id, quantity=1, price=10.0):
    return client.post(
        f"/carts/{user}/items",
        json={"product_id": product_id, "quantity": quantity, "price": price},
    )


def test_a_new_cart_is_empty():
    r = client.get("/carts/someone")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["items"] == []
    assert body["total_price"] == 0


def test_the_total_adds_up_every_line():
    add("u1", 1, quantity=2, price=12.5)
    r = add("u1", 2, quantity=3, price=3.25)
    assert r.status_code == 200, r.text
    assert r.json()["total_price"] == 34.75


def test_adding_the_same_product_again_merges_the_line():
    add("u1", 7, quantity=1, price=5.0)
    r = add("u1", 7, quantity=2, price=5.0)
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["quantity"] == 3
    assert body["total_price"] == 15.0


def test_the_total_is_money_and_not_a_float_remainder():
    r = add("u1", 3, quantity=3, price=0.1)
    assert r.status_code == 200, r.text
    assert r.json()["total_price"] == 0.3


def test_a_quantity_below_one_is_refused():
    assert add("u1", 1, quantity=0).status_code == 422
    assert add("u1", 1, quantity=-2).status_code == 422
    # Nothing was added by the refused requests.
    assert client.get("/carts/u1").json()["items"] == []


def test_updating_a_quantity_changes_the_total():
    add("u1", 1, quantity=1, price=4.0)
    r = client.put("/carts/u1/items/1", json={"quantity": 5})
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["quantity"] == 5
    assert r.json()["total_price"] == 20.0


def test_setting_a_quantity_to_zero_removes_the_line():
    add("u1", 1, quantity=2, price=4.0)
    r = client.put("/carts/u1/items/1", json={"quantity": 0})
    assert r.status_code == 200, r.text
    assert r.json()["items"] == []
    assert r.json()["total_price"] == 0


def test_updating_an_item_that_is_not_in_the_cart_is_a_404():
    add("u1", 1, price=4.0)
    r = client.put("/carts/u1/items/99", json={"quantity": 2})
    assert r.status_code == 404


def test_removing_an_item_takes_it_out_of_the_total():
    add("u1", 1, quantity=1, price=4.0)
    add("u1", 2, quantity=1, price=6.0)
    r = client.delete("/carts/u1/items/1")
    assert r.status_code == 200, r.text
    assert r.json()["total_price"] == 6.0
    assert [i["product_id"] for i in r.json()["items"]] == [2]


def test_removing_an_item_that_is_not_there_is_a_404():
    assert client.delete("/carts/u1/items/5").status_code == 404


def test_clearing_a_cart_empties_it():
    add("u1", 1, quantity=2, price=4.0)
    r = client.delete("/carts/u1")
    assert r.status_code == 200, r.text
    assert r.json()["message"] == "Cart cleared successfully"
    assert client.get("/carts/u1").json()["total_price"] == 0


def test_clearing_a_cart_that_was_never_opened_is_a_404():
    assert client.delete("/carts/stranger").status_code == 404


def test_checkout_returns_the_cart_and_empties_it():
    add("u1", 1, quantity=2, price=4.0)
    r = client.post("/carts/u1/checkout")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_price"] == 8.0
    assert body["items"][0]["quantity"] == 2
    assert "checkout_time" in body
    # The cart is empty afterwards, so the same items cannot be checked out twice.
    assert client.get("/carts/u1").json()["items"] == []


def test_checking_out_an_empty_cart_is_refused():
    r = client.post("/carts/u1/checkout")
    assert r.status_code == 400


def test_the_summary_counts_lines_not_units():
    add("u1", 1, quantity=4, price=2.5)
    add("u1", 2, quantity=1, price=5.0)
    r = client.get("/carts/u1/summary")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["item_count"] == 2
    assert body["total_price"] == 15.0


def test_a_line_without_a_price_is_refused():
    r = client.post("/carts/u1/items", json={"product_id": 1, "quantity": 1})
    assert r.status_code == 422


def test_carts_are_separate_for_each_customer():
    add("u1", 1, quantity=1, price=4.0)
    add("u2", 2, quantity=1, price=9.0)
    assert client.get("/carts/u1").json()["total_price"] == 4.0
    assert client.get("/carts/u2").json()["total_price"] == 9.0
    assert [i["product_id"] for i in client.get("/carts/u2").json()["items"]] == [2]
