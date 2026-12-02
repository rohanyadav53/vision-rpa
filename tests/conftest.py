import sys
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vrpa import LocatorStore  # noqa: E402

SITE = (ROOT / "demo" / "site" / "index.html").as_uri()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page(browser):
    pg = browser.new_page(viewport={"width": 1280, "height": 800})
    yield pg
    pg.close()


@pytest.fixture
def store(tmp_path):
    s = LocatorStore(tmp_path / "locators.db")
    yield s
    s.close()


def open_demo(page, mutations: str = "", **state):
    """Load the demo site with the given mutations and jump to a state."""
    page.goto("about:blank")
    page.goto(SITE + (f"?m={mutations}" if mutations else ""))
    page.evaluate("st => window.__bench.setup(st)", state)


def acted(page):
    return page.evaluate("() => window.__vrpa && window.__vrpa.acted ? window.__bench.idOf(window.__vrpa.acted) : null")
