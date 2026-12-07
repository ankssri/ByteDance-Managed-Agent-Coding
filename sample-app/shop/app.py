"""A small JSON API for the shop, built with Flask.

Run it locally with:  flask --app shop.app run
"""
from __future__ import annotations

from flask import Flask, jsonify, request

from .cart import Cart
from .catalog import PRODUCTS


def create_app() -> Flask:
    app = Flask(__name__)
    carts: dict[str, Cart] = {}  # cart id -> cart (in memory only)

    def cart_for(cart_id: str) -> Cart:
        return carts.setdefault(cart_id, Cart())

    @app.get("/products")
    def list_products():
        return jsonify([{"sku": sku, **p} for sku, p in PRODUCTS.items()])

    @app.get("/carts/<cart_id>")
    def get_cart(cart_id: str):
        return jsonify(cart_for(cart_id).to_dict())

    @app.post("/carts/<cart_id>/items")
    def add_item(cart_id: str):
        body = request.get_json(silent=True) or {}
        try:
            cart_for(cart_id).add(body.get("sku", ""), body.get("quantity", 1))
        except KeyError as e:
            return jsonify({"error": str(e).strip("'")}), 404
        return jsonify(cart_for(cart_id).to_dict()), 201

    @app.delete("/carts/<cart_id>/items/<sku>")
    def remove_item(cart_id: str, sku: str):
        quantity = request.args.get("quantity", default=1, type=int)
        try:
            cart_for(cart_id).remove(sku, quantity)
        except KeyError as e:
            return jsonify({"error": str(e).strip("'")}), 404
        return jsonify(cart_for(cart_id).to_dict())

    return app
