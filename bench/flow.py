"""The benchmark's test flow against the demo site.

The selectors are deliberately the kind real suites contain: ids, utility
classes, child combinators and nth-child positions. Each step also says which
element is correct (`bench_id`), which only the grader uses.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

from vrpa import expect
from vrpa.expect import Expectation

SITE = (Path(__file__).resolve().parent.parent / "demo" / "site" / "index.html").as_uri()

LOGIN = {"u": "qa.lead"}
DRAFT = {"title": "Printer on 2F offline", "priority": "High", "desc": "Paper tray 2 shows error E-104."}


def row_status(ticket: str, status: str) -> Expectation:
    def check(page) -> bool:
        row = page.locator("tr", has_text=ticket).first
        return status in row.inner_text(timeout=300)
    return expect.custom(f"row {ticket} shows {status}", check)


@dataclass
class Step:
    key: str
    bench_id: str
    action: str
    selector: str
    intent: str
    state: Dict[str, Any]
    arg: Optional[str] = None
    expect: Optional[Expectation] = None
    extra: Dict[str, Any] = field(default_factory=dict)


STEPS = [
    Step("login.username", "username", "fill", "#username", "username field on the sign-in form",
         {"path": "/login", "user": None}, arg="qa.lead"),
    Step("login.password", "password", "fill", "#password", "password field on the sign-in form",
         {"path": "/login", "user": None, "login": LOGIN}, arg="hunter2"),
    Step("login.submit", "signin", "click", "#login-btn", "the button that signs in with the username and password",
         {"path": "/login", "user": None, "login": {"u": "qa.lead", "p": "hunter2"}},
         expect=expect.url_endswith("#/dashboard")),
    Step("nav.tickets", "nav-tickets", "click", "nav.topnav > a:nth-child(2)", "the Tickets link in the main navigation",
         {"path": "/dashboard"}, expect=expect.url_endswith("#/tickets")),
    Step("tickets.new", "new-ticket", "click", "button.btn-new", "the button that opens the new-ticket form",
         {"path": "/tickets"}, expect=expect.url_endswith("#/tickets/new")),
    Step("ticket.title", "title", "fill", "#t-title", "title field in the new-ticket form",
         {"path": "/tickets/new"}, arg=DRAFT["title"]),
    Step("ticket.priority", "priority", "select", "#t-priority", "priority drop-down in the new-ticket form",
         {"path": "/tickets/new", "draft": {"title": DRAFT["title"]}}, arg=DRAFT["priority"]),
    Step("ticket.desc", "desc", "fill", ".modal textarea", "description box in the new-ticket form",
         {"path": "/tickets/new", "draft": {"title": DRAFT["title"], "priority": "High"}}, arg=DRAFT["desc"]),
    Step("ticket.submit", "create", "click", ".modal-actions > button.btn-primary",
         "the button that creates the ticket from the form",
         {"path": "/tickets/new", "draft": DRAFT}, expect=expect.text_visible("TCK-1046")),
    Step("row.archive", "archive-1042", "click", "#row-1042 .btn-archive", "the archive button in the row for ticket TCK-1042",
         {"path": "/tickets"}, expect=row_status("TCK-1042", "Archived")),
    Step("search.input", "search-input", "fill", "input.search-input", "the ticket search box",
         {"path": "/tickets"}, arg="printer"),
    Step("search.submit", "search-btn", "click", "form.search > button", "the button that runs the ticket search",
         {"path": "/tickets", "search": "printer"}, expect=expect.url_contains("q=printer")),
    Step("menu.open", "menu-btn", "click", "#user-menu-btn", "the account menu button in the header",
         {"path": "/tickets"}, expect=expect.element_visible("[role=menu]")),
    Step("menu.signout", "signout", "click", ".dropdown-menu > a:last-child", "the Sign out item in the account menu",
         {"path": "/tickets", "menuOpen": True}, expect=expect.url_endswith("#/login")),
]

# Single changes: thresholds were set while looking at these.
TUNING = ["ids", "classes", "testids", "wrap", "reorder", "relabel", "restyle", "tagswap", "shadow", "decoy", "layout"]
# Combinations: not looked at while setting thresholds.
HELD_OUT = {
    "redesign": "classes,restyle,layout,wrap",
    "framework-migration": "ids,classes,testids,wrap,tagswap",
    "copy-and-content": "relabel,reorder,decoy",
    "everything": "all",
}


# Second held-out set, written down after looking at the first set's results and
# before changing any weights in response. Run only after those changes.
HELD_OUT_2 = {
    "rebrand": "relabel,restyle,classes,decoy",
    "a11y-refactor": "tagswap,wrap,testids,reorder",
    "shadow-migration": "shadow,ids,classes,layout",
    "content-reshuffle": "reorder,relabel,layout,ids",
}


def url_for(mutations: str) -> str:
    return SITE + (f"?m={mutations}" if mutations else "")
