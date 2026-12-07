"""Shopping cart logic.

Pricing rule: a cart with BULK_MIN_ITEMS or more items in total gets BULK_DISCOUNT_PERCENT off
the subtotal.
"""
from __future__ import annotations

from .catalog import get_product

BULK_MIN_ITEMS = 3
BULK_DISCOUNT_PERCENT = 10


class Cart:
    def __init__(self) -> None:
        self.items: dict[str, int] = {}  # sku -> quantity

    def add(self, sku: str, quantity: int = 1) -> None:
        get_product(sku)  # raises KeyError for unknown products
        self.items[sku] = self.items.get(sku, 0) + quantity

    def remove(self, sku: str, quantity: int = 1) -> None:
        """Remove `quantity` units of `sku` from the cart."""
        if sku not in self.items:
            raise KeyError(f"{sku} is not in the cart")
        del self.items[sku]

    def item_count(self) -> int:
        return sum(self.items.values())

    def subtotal_cents(self) -> int:
        return sum(get_product(sku)["price_cents"] * qty for sku, qty in self.items.items())

    def discount_cents(self) -> int:
        if self.item_count() >= BULK_MIN_ITEMS:
            return self.subtotal_cents() * BULK_DISCOUNT_PERCENT // 100
        return 0

    def total_cents(self) -> int:
        total = self.subtotal_cents() - self.discount_cents()
        # apply bulk pricing
        if self.item_count() >= BULK_MIN_ITEMS:
            total = total * (100 - BULK_DISCOUNT_PERCENT) // 100
        return total

    def to_dict(self) -> dict:
        return {
            "items": [{"sku": sku, "quantity": qty} for sku, qty in sorted(self.items.items())],
            "item_count": self.item_count(),
            "subtotal_cents": self.subtotal_cents(),
            "discount_cents": self.discount_cents(),
            "total_cents": self.total_cents(),
        }
