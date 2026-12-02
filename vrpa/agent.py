"""Python side of the in-page agent (vrpa/js/page_agent.js)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page

AGENT_JS = (Path(__file__).parent / "js" / "page_agent.js").read_text(encoding="utf-8")

Fingerprint = Dict[str, Any]


class PageAgent:
    def __init__(self, page: Page):
        self.page = page

    def ensure(self) -> None:
        """Install the agent. Idempotent; needed again after every navigation."""
        self.page.evaluate(AGENT_JS)

    def collect(self, kinds: Optional[Sequence[str]] = None) -> List[Fingerprint]:
        self.ensure()
        return self.page.evaluate("opts => window.__vrpa.collect(opts)", {"kinds": list(kinds) if kinds else None})

    def fingerprint(self, locator: Locator) -> Fingerprint:
        self.ensure()
        return locator.evaluate("el => window.__vrpa.fingerprint(el)")

    def candidate_handle(self, index: int):
        return self.page.evaluate_handle("i => window.__vrpa.candidate(i)", index).as_element()

    def index_of(self, locator: Locator) -> int:
        """Position of the locator's element among the last collected candidates, or -1."""
        return int(locator.evaluate("el => window.__vrpa.cands.indexOf(el)"))

    def is_candidate(self, locator: Locator, index: int) -> bool:
        return bool(locator.evaluate("(el, i) => el === window.__vrpa.candidate(i)", index))

    def best_selector(self, index: int) -> Optional[str]:
        """First proposed selector that resolves to exactly this candidate."""
        proposals = self.page.evaluate("i => window.__vrpa.selectorsFor(window.__vrpa.candidate(i))", index)
        for sel in proposals:
            try:
                loc = self.page.locator(sel)
                if loc.count() == 1 and self.is_candidate(loc, index):
                    return sel
            except PlaywrightError:
                continue
        return None

    def crop(self, index: int) -> Optional[bytes]:
        handle = self.candidate_handle(index)
        return element_png(handle)

    def mark_acted(self, target) -> None:
        """Remember the element about to be acted on (used for grading in the benchmark)."""
        try:
            target.evaluate("el => { window.__vrpa.acted = el; }")
        except PlaywrightError:
            pass

    def screenshot(self) -> bytes:
        return self.page.screenshot(scale="css", animations="disabled")


def element_png(target) -> Optional[bytes]:
    try:
        return target.screenshot(scale="css", animations="disabled", timeout=2000)
    except PlaywrightError:
        return None
