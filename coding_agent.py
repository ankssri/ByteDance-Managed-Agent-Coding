"""The coding agent used by the demo: its rules (system prompt), tools, example tasks and the sample project.

Kept apart from the page code (app.py) so it is easy to read what the agent is told to do.
"""
import io
import zipfile
from pathlib import Path

from ui_common import short_id, toolset

SAMPLE_DIR = Path(__file__).resolve().parent / "sample-app"
MOUNT_PATH = "project/project.zip"          # -> /mnt/session/uploads/project/project.zip

SYSTEM = """You are a senior software engineer. A developer has handed you a task on their project.
You work in a cloud sandbox; the developer reviews your work as a diff.

Setup (only if /workspace/project does not exist yet):
1. Unzip /mnt/session/uploads/project/project.zip into /workspace/project.
2. In /workspace/project run:
   git init -q && git add -A && git -c user.name=agent -c user.email=agent@example.com commit -qm baseline && git tag baseline
3. Install the project's dependencies (pip install -r requirements.txt if it exists; npm install if package.json exists).
4. Run the existing tests once, so you know the starting state.

How to work:
- Read the relevant code before changing it. Make the smallest change that fully solves the request,
  in the project's existing style.
- Add or update tests for what you changed. Run the whole test suite; fix failures before you finish.
- Never edit files under /mnt/session/uploads (read-only). Work only in /workspace/project.
- Do not commit; the developer reviews the diff first.

At the end of EVERY turn (including follow-up requests):
1. In /workspace/project run: git add -A && git diff --cached baseline > /mnt/session/outputs/changes.patch
   (this is the full change since the start, so it includes earlier turns too).
2. Write /mnt/session/outputs/summary.md with: ## What I changed (bullets), ## Files touched,
   ## Tests (the exact command and the pass/fail counts), ## Notes for the reviewer.
3. Reply in chat with 3-6 short bullets and the test result. Do not paste the whole diff in chat."""

EXAMPLES = {
    "Add a feature: health check endpoint":
        "Add a GET /health endpoint that returns {\"status\": \"ok\", \"products\": <number of products>}. "
        "Add a test for it.",
    "Fix a bug report: discount applied twice":
        "Bug report from a customer: \"I bought 3 loaves of bread (4.50 each). The cart says the total is "
        "10.93, but with your 10% bulk discount it should be 12.15.\" Find the cause, fix it, and add a test "
        "that would have caught it.",
    "Fix a bug report: remove deletes everything":
        "Bug report: \"I had 3 apples in my cart and removed 1, but all 3 disappeared.\" "
        "DELETE /carts/<id>/items/<sku>?quantity=1 should only remove that many units. Fix it and add tests, "
        "including what happens when you remove more units than are in the cart.",
    "Add a feature: coupon codes":
        "Add coupon codes. POST /carts/<id>/coupon with {\"code\": \"WELCOME5\"} gives 5.00 off the total "
        "(never below zero). Unknown codes return 400. Show the coupon in the cart JSON. Add tests.",
    "Add input validation":
        "Validate input on POST /carts/<id>/items: quantity must be a whole number from 1 to 99, otherwise "
        "return 400 with a clear error message. Add tests.",
}
GENERIC_FOLLOW_UPS = ["Explain the change in two sentences for the changelog",
                      "Add one more test for an edge case you think is missing"]
FOLLOW_UPS = {  # example task -> follow-ups that make sense after it
    "Add a feature: health check endpoint": ["Also return the app version in the /health response"],
    "Fix a bug report: discount applied twice": ["Explain the root cause of the bug in two sentences for the changelog"],
    "Fix a bug report: remove deletes everything": ["Return 400 instead when removing more units than are in the cart"],
    "Add a feature: coupon codes": ["Also add a code SAVE10 that gives 10% off"],
    "Add input validation": ["Apply the same validation to the quantity in DELETE requests"],
}


def zip_folder(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            rel = f.relative_to(folder)
            if f.is_file() and not any(p in ("__pycache__", ".pytest_cache", ".git", "node_modules", ".venv")
                                       for p in rel.parts):
                z.write(f, rel.as_posix())
    return buf.getvalue()


def agent_builder(ask_bash: bool):
    def build(model: str) -> dict:
        configs = [{"name": "bash", "enabled": True, "permission_policy": {"type": "always_ask"}}] if ask_bash else []
        # web tools are not needed for working on a local project: turn them off
        configs += [{"name": n, "enabled": False} for n in ("web_search", "web_fetch")]
        return {"name": f"demo-coder-{short_id()}", "description": "Cloud coding agent (Send to cloud demo)",
                "model": {"id": model}, "system": SYSTEM, "tools": [toolset("always_allow", configs=configs)]}
    return build

