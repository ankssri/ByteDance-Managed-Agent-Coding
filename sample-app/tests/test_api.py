import pytest

from shop.app import create_app


@pytest.fixture()
def client():
    return create_app().test_client()


def test_list_products(client):
    res = client.get("/products")
    assert res.status_code == 200
    assert {p["sku"] for p in res.get_json()} >= {"apple", "coffee"}


def test_add_and_get_cart(client):
    res = client.post("/carts/c1/items", json={"sku": "milk", "quantity": 2})
    assert res.status_code == 201
    cart = client.get("/carts/c1").get_json()
    assert cart["item_count"] == 2
    assert cart["subtotal_cents"] == 360


def test_add_unknown_product_returns_404(client):
    res = client.post("/carts/c1/items", json={"sku": "caviar"})
    assert res.status_code == 404
