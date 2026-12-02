"""Post-action checks. A heal only counts once the step's expected outcome actually happened."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page


@dataclass
class Expectation:
    description: str
    check: Callable[[Page], bool]

    def wait(self, page: Page, timeout_ms: int) -> bool:
        deadline = time.monotonic() + timeout_ms / 1000
        while True:
            try:
                if self.check(page):
                    return True
            except PlaywrightError:
                pass
            if time.monotonic() >= deadline:
                return False
            page.wait_for_timeout(100)


def url_contains(fragment: str) -> Expectation:
    return Expectation(f"URL contains {fragment!r}", lambda page: fragment in page.url)


def url_endswith(suffix: str) -> Expectation:
    return Expectation(f"URL ends with {suffix!r}", lambda page: page.url.endswith(suffix))


def text_visible(text: str) -> Expectation:
    return Expectation(f"text {text!r} is visible", lambda page: page.get_by_text(text).first.is_visible())


def element_visible(selector: str) -> Expectation:
    return Expectation(f"{selector} is visible", lambda page: page.locator(selector).first.is_visible())


def js(expression: str, description: str = "") -> Expectation:
    return Expectation(description or f"JS: {expression}", lambda page: bool(page.evaluate(expression)))


def custom(description: str, fn: Callable[[Page], bool]) -> Expectation:
    return Expectation(description, fn)
