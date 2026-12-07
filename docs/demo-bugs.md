# Presenter notes: the planted bugs in `sample-app`

These notes are for the person running the demo. They live outside `sample-app/` on purpose: only
`sample-app/` is zipped and sent to the agent, so the agent never sees this file and has to find the bugs
itself.

The sample project is a small shop API (Flask). Its 9 tests all pass, but two bugs are hidden in
`shop/cart.py` and no test covers them. That is realistic: "the tests are green, but a customer found a
bug" is exactly the kind of task a developer would hand to a cloud agent.

## Bug 1: the bulk discount is applied twice

**What the customer sees:** 3 loaves of bread at 4.50 each cost 13.50. With the 10% bulk discount the
total should be **12.15**, but the cart shows **10.93**.

**Cause:** `Cart.total_cents()` subtracts `discount_cents()` (which is already the 10% discount) and then
multiplies by 0.9 again under the comment `# apply bulk pricing`.

**Expected fix:** delete the second discount, so `total_cents()` returns
`subtotal_cents() - discount_cents()`. A good agent also adds a test, for example
3 × bread → `total_cents == 1215`.

**Example task in the demo:** "Fix a bug report: discount applied twice".

## Bug 2: removing one item removes all of them

**What the customer sees:** a cart has 3 apples. `DELETE /carts/<id>/items/apple?quantity=1` empties the
apple line completely instead of leaving 2.

**Cause:** `Cart.remove()` ignores its `quantity` argument and always runs `del self.items[sku]`.

**Expected fix:** subtract `quantity`, and delete the line only when it reaches zero. The agent has to
choose what happens when you remove more than are in the cart (delete the line, or return an error). Both
are reasonable; what matters for the demo is that it states its choice in `summary.md` and tests it.

**Example task in the demo:** "Fix a bug report: remove deletes everything".

## Good follow-ups to show "edit in the same session"

- After bug 1: "Explain the root cause in two sentences for the changelog."
- After the /health feature: "Also return the app version in the /health response."
- After any task: "Rename the test you added to match the existing naming style."

The follow-up runs in the **same** session, so the agent does not unzip or install again. The new
`changes.patch` contains all changes since the start (it is diffed against the `baseline` git tag the
agent created on its first turn).
