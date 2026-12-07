"""The products the shop sells. Prices are in cents to avoid rounding errors."""

PRODUCTS = {
    "apple": {"name": "Apple", "price_cents": 50},
    "bread": {"name": "Sourdough bread", "price_cents": 450},
    "coffee": {"name": "Coffee beans 250g", "price_cents": 1200},
    "milk": {"name": "Milk 1L", "price_cents": 180},
    "tea": {"name": "Green tea, 20 bags", "price_cents": 390},
}


def get_product(sku: str) -> dict:
    """Return the product for `sku`, or raise KeyError if the shop does not sell it."""
    if sku not in PRODUCTS:
        raise KeyError(f"Unknown product: {sku}")
    return PRODUCTS[sku]
