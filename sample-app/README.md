# Shop API (sample project)

A small online-shop API used as the **project the agent works on** in the demos. It is written in
Python with Flask and has a pytest test suite.

## What it does

| Endpoint | What it does |
|---|---|
| `GET /products` | Lists the products the shop sells |
| `GET /carts/<cart_id>` | Shows a cart: items, subtotal, discount and total (all prices in cents) |
| `POST /carts/<cart_id>/items` | Adds a product to a cart. Body: `{"sku": "apple", "quantity": 2}` |
| `DELETE /carts/<cart_id>/items/<sku>?quantity=1` | Removes units of a product from a cart |

Pricing rule: carts with 3 or more items get 10% off the subtotal.

## Run it

```bash
pip install -r requirements.txt
pytest                      # run the tests
flask --app shop.app run    # start the API on http://127.0.0.1:5000
```
