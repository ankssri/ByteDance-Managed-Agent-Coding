import pytest

from shop.cart import Cart


def test_add_item():
    cart = Cart()
    cart.add("apple", 2)
    assert cart.items == {"apple": 2}


def test_add_unknown_product_raises():
    with pytest.raises(KeyError):
        Cart().add("caviar")


def test_subtotal():
    cart = Cart()
    cart.add("apple", 2)   # 2 x 50
    assert cart.subtotal_cents() == 100


def test_no_discount_below_three_items():
    cart = Cart()
    cart.add("coffee")
    cart.add("milk")
    assert cart.discount_cents() == 0
    assert cart.total_cents() == 1380


def test_discount_from_three_items():
    cart = Cart()
    cart.add("bread", 3)   # 3 x 450 = 1350, 10% off = 135
    assert cart.discount_cents() == 135


def test_remove_last_unit():
    cart = Cart()
    cart.add("tea")
    cart.remove("tea")
    assert cart.items == {}
