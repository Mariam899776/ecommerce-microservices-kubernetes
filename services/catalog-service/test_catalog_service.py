"""Tests for the catalog service: the products, and the stock it hands out."""
import os
import sys
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="catalog-test-"), "catalog.db")
import pytest
from fastapi.testclient import TestClient

import importlib.util

# Each service has its own app.py, and the four are tested in one run, so the
# module is loaded from this folder under a name of its own instead of as
# `app`, which the next service's test file would otherwise inherit.
_APP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
_spec = importlib.util.spec_from_file_location("catalog_service_app", _APP_PATH)
svc = importlib.util.module_from_spec(_spec)
sys.modules["catalog_service_app"] = svc
_spec.loader.exec_module(svc)

client = TestClient(svc.app)


@pytest.fixture()
def product():
    """A fresh product for tests that change one, so the sample rows stay untouched."""
    r = client.post("/products", json={
        "name": "Test Lamp",
        "description": "A lamp for the tests",
        "price": 19.99,
        "stock": 4,
        "category": "Testing",
    })
    assert r.status_code == 200, r.text
    return r.json()


def test_the_catalog_starts_with_sample_products():
    r = client.get("/products", params={"limit": 100})
    assert r.status_code == 200, r.text
    names = [p["name"] for p in r.json()]
    assert "Laptop" in names
    assert len(names) >= 5


def test_products_are_filtered_by_category():
    r = client.get("/products", params={"category": "Accessories", "limit": 100})
    assert r.status_code == 200, r.text
    assert [p["name"] for p in r.json()] == ["Mouse", "Keyboard"]


def test_the_product_list_is_paged():
    first = client.get("/products", params={"limit": 2, "skip": 0}).json()
    second = client.get("/products", params={"limit": 2, "skip": 2}).json()
    assert len(first) == 2
    assert {p["id"] for p in first}.isdisjoint({p["id"] for p in second})


def test_an_impossible_page_size_is_refused():
    assert client.get("/products", params={"limit": 0}).status_code == 422
    assert client.get("/products", params={"limit": 101}).status_code == 422


def test_a_product_that_does_not_exist_is_a_404():
    assert client.get("/products/9999").status_code == 404


def test_a_created_product_can_be_read_back(product):
    r = client.get(f"/products/{product['id']}")
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Test Lamp"
    assert r.json()["price"] == 19.99


def test_updating_a_product_changes_only_what_was_sent(product):
    r = client.put(f"/products/{product['id']}", json={"price": 24.5})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["price"] == 24.5
    assert body["name"] == "Test Lamp"
    assert body["stock"] == 4


def test_an_update_with_no_fields_is_refused(product):
    r = client.put(f"/products/{product['id']}", json={})
    assert r.status_code == 400


def test_updating_a_product_that_does_not_exist_is_a_404():
    r = client.put("/products/9999", json={"price": 1.0})
    assert r.status_code == 404


def test_deleting_a_product_removes_it(product):
    assert client.delete(f"/products/{product['id']}").status_code == 200
    assert client.get(f"/products/{product['id']}").status_code == 404


def test_deleting_a_product_that_does_not_exist_is_a_404():
    assert client.delete("/products/9999").status_code == 404


def test_the_stock_endpoint_reports_availability(product):
    r = client.get(f"/products/{product['id']}/stock")
    assert r.status_code == 200, r.text
    assert r.json()["stock"] == 4
    assert r.json()["available"] is True

    client.put(f"/products/{product['id']}", json={"stock": 0})
    r = client.get(f"/products/{product['id']}/stock")
    assert r.json()["available"] is False


def test_reserving_stock_takes_it_off_the_shelf(product):
    r = client.post(f"/products/{product['id']}/reserve", params={"quantity": 3})
    assert r.status_code == 200, r.text
    assert r.json()["reserved_quantity"] == 3
    assert r.json()["remaining_stock"] == 1
    assert client.get(f"/products/{product['id']}").json()["stock"] == 1


def test_reserving_more_than_the_shelf_holds_is_refused(product):
    r = client.post(f"/products/{product['id']}/reserve", params={"quantity": 5})
    assert r.status_code == 400
    # The refused reservation left the stock alone.
    assert client.get(f"/products/{product['id']}").json()["stock"] == 4


def test_reserving_nothing_is_refused(product):
    assert client.post(f"/products/{product['id']}/reserve", params={"quantity": 0}).status_code == 422


def test_reserving_on_a_missing_product_is_a_404():
    assert client.post("/products/9999/reserve", params={"quantity": 1}).status_code == 404
