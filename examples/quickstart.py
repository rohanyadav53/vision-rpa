"""Record a login on the demo site, then run the same test after a redesign.

    python examples/quickstart.py

The first run records each element. The second run loads the demo site with
renamed ids, hashed classes and new button labels; the selectors in the test
are unchanged, and vrpa heals them. Afterwards: python -m vrpa --db .vrpa/quickstart.db review
"""
import logging
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vrpa import Engine, LocatorStore, Policy, expect  # noqa: E402

SITE = (Path(__file__).resolve().parent.parent / "demo" / "site" / "index.html").as_uri()
DB = Path(".vrpa/quickstart.db")


def login_test(engine: Engine) -> None:
    engine.fill("login.username", "#username", "qa.lead", intent="username field")
    engine.fill("login.password", "#password", "hunter2", intent="password field")
    engine.click("login.submit", "#login-btn", intent="the sign-in button",
                 expect=expect.url_endswith("#/dashboard"))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="  %(message)s", stream=sys.stdout)
    if DB.exists():
        DB.unlink()
    store = LocatorStore(DB)
    with sync_playwright() as p:
        page = p.chromium.launch().new_page()
        print("Run 1: original site (records fingerprints)")
        page.goto(SITE)
        login_test(Engine(page, store, policy=Policy(auto_approve_tiers=())))

        print("\nRun 2: after a redesign (ids, classes and labels changed)")
        page.goto("about:blank")
        page.goto(SITE + "?m=ids,classes,relabel")
        engine = Engine(page, store, policy=Policy(auto_approve_tiers=()))
        login_test(engine)
        for r in engine.results:
            how = f"healed by {r.tier} -> {r.selector_used}" if r.healed else "selector worked"
            print(f"  {r.key:<16} {how}")
    print(f"\nReview the heals: python -m vrpa --db {DB} review")


if __name__ == "__main__":
    main()
