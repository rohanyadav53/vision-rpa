import pytest

from vrpa import DomHealer, Engine, HealFailed, MockProvider, Policy, StepFailed, VisionHealer, VisualHealer, expect
from vrpa.providers import VisionChoice

from .conftest import acted, open_demo

FAST = Policy(find_timeout_ms=300, expect_timeout_ms=1000)


def engine(page, store, vision=None, policy=FAST):
    healers = [DomHealer(), VisualHealer()] + ([VisionHealer(vision)] if vision else [])
    return Engine(page, store, healers=healers, policy=policy)


# -- demo site -------------------------------------------------------------

def test_first_run_records_then_reuses(page, store):
    open_demo(page, path="/login", user=None)
    r = engine(page, store).fill("login.username", "#username", "qa")
    assert r.tier == "direct" and r.recorded and r.verified
    rec = store.get("login.username")
    assert rec.fingerprint["name"] == "username" and rec.crop

    open_demo(page, path="/login", user=None)
    r = engine(page, store).fill("login.username", "#username", "qa")
    assert r.tier == "direct" and not r.recorded


def test_renamed_id_heals_and_updates_store(page, store):
    open_demo(page, path="/login", user=None, login={"u": "qa", "p": "pw"})
    engine(page, store).click("login.submit", "#login-btn", expect=expect.url_endswith("#/dashboard"))

    open_demo(page, "ids", path="/login", user=None, login={"u": "qa", "p": "pw"})
    r = engine(page, store).click("login.submit", "#login-btn", expect=expect.url_endswith("#/dashboard"))
    assert r.healed and r.tier == "dom" and r.verified
    assert acted(page) == "signin"
    assert r.heal_status == "approved"
    assert store.get("login.submit").active_selector == r.selector_used != "#login-btn"

    # Next run goes straight to the healed selector.
    open_demo(page, "ids", path="/login", user=None, login={"u": "qa", "p": "pw"})
    r2 = engine(page, store).click("login.submit", "#login-btn", expect=expect.url_endswith("#/dashboard"))
    assert r2.tier == "direct" and r2.selector_used == r.selector_used


def test_selector_that_now_points_elsewhere_is_caught(page, store):
    # After reordering, ".dropdown-menu > a:last-child" is "Settings", not "Sign out".
    sel = ".dropdown-menu > a:last-child"
    open_demo(page, path="/tickets", menuOpen=True)
    engine(page, store).click("menu.signout", sel, expect=expect.url_endswith("#/login"))

    open_demo(page, "reorder", path="/tickets", menuOpen=True)
    assert page.locator(sel).inner_text() == "Settings"
    r = engine(page, store).click("menu.signout", sel, expect=expect.url_endswith("#/login"))
    assert r.drift and r.healed and acted(page) == "signout"


def test_row_button_is_found_by_its_row(page, store):
    open_demo(page, path="/tickets")
    engine(page, store).click("row.archive", "#row-1042 .btn-archive")

    open_demo(page, "ids,reorder", path="/tickets")
    r = engine(page, store).click("row.archive", "#row-1042 .btn-archive")
    assert r.healed and acted(page) == "archive-1042"
    assert "TCK-1042" in r.selector_used


# -- small pages --------------------------------------------------------------

TWO_CARDS = """
<div style="padding:20px"><h3>Plan</h3><button id="{a}" onclick="window.clicked='a'">Delete</button></div>
<div style="padding:20px"><h3>Plan</h3><button id="{b}" onclick="window.clicked='b'">Delete</button></div>
"""


def test_ambiguous_match_refuses_and_clicks_nothing(page, store):
    page.set_content(TWO_CARDS.format(a="del-a", b="del-b"))
    engine(page, store).click("card.delete", "#del-a")

    page.set_content(TWO_CARDS.format(a="x1", b="x2"))
    page.evaluate("window.clicked = null")
    with pytest.raises(HealFailed) as e:
        engine(page, store).click("card.delete", "#del-a")
    assert "ambiguous" in str(e.value)
    assert page.evaluate("window.clicked") is None


def test_failed_outcome_check_rejects_the_heal(page, store):
    page.set_content('<button id="save" onclick="document.title=\'saved\'">Save</button>')
    engine(page, store).click("doc.save", "#save", expect=expect.js("document.title === 'saved'"))

    # Same-looking button, different id, does something else.
    page.set_content('<button id="save2" onclick="document.title=\'draft\'">Save</button>')
    with pytest.raises(StepFailed) as e:
        engine(page, store).click("doc.save", "#save", expect=expect.js("document.title === 'saved'"))
    res = e.value.result
    assert res.healed and res.verified is False and res.heal_status == "rejected"
    assert store.get("doc.save").active_selector == "#save"


THREE_BUTTONS = """
<div style="display:flex;gap:20px;padding:40px">
  <button onclick="window.clicked='a'">Export</button>
  <button onclick="window.clicked='b'">Pay invoice</button>
  <button onclick="window.clicked='c'">Archive</button>
</div>
"""


def test_vision_tier_picks_numbered_mark(page, store):
    # Nothing recorded and the selector never existed: only the vision tier can help.
    page.set_content(THREE_BUTTONS)
    provider = MockProvider.fixed(2, confidence=0.93)  # marks are numbered left to right
    r = engine(page, store, vision=provider).click("invoice.pay", "#pay", intent="the button that pays the invoice")
    assert page.evaluate("window.clicked") == "b"
    assert r.tier == "vision" and r.heal_status == "pending"  # vision heals always wait for review
    req = provider.requests[0]
    assert req.n_marks == 3 and "pays the invoice" in req.prompt and req.screenshot_png[:4] == b"\x89PNG"


def test_vision_low_confidence_refuses(page, store):
    page.set_content(THREE_BUTTONS)
    with pytest.raises(HealFailed):
        engine(page, store, vision=MockProvider.fixed(2, confidence=0.4)).click("invoice.pay", "#pay", intent="pay")
    assert page.evaluate("window.clicked") is None


def test_vision_provider_error_fails_the_tier_not_the_run(page, store):
    def boom(req):
        raise ConnectionError("model unreachable")
    page.set_content(THREE_BUTTONS)
    with pytest.raises(HealFailed) as e:
        engine(page, store, vision=MockProvider(boom)).click("invoice.pay", "#pay", intent="pay")
    assert "model unreachable" in str(e.value)


def test_vision_none_answer_refuses(page, store):
    page.set_content(THREE_BUTTONS)
    with pytest.raises(HealFailed):
        engine(page, store, vision=MockProvider(lambda r: VisionChoice(-1, 0.9, "no match"))).click("x", "#pay", intent="pay")


def test_pick_accepts_low_score_only_with_a_wide_lead():
    from vrpa.healers.base import pick

    class Ctx:
        candidates = [{"tag": "input"}, {"tag": "input"}]
        def ranked(self, scores):
            return sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)

    assert pick("dom", Ctx(), [0.55, 0.28], 0.62, 0.08, 0.45, 0.20).accepted       # far ahead
    assert not pick("dom", Ctx(), [0.55, 0.48], 0.62, 0.08, 0.45, 0.20).accepted   # close call
    assert not pick("dom", Ctx(), [0.40, 0.05], 0.62, 0.08, 0.45, 0.20).accepted   # below the floor


def test_strict_mode_refuses_when_second_opinion_is_inconclusive(page, store):
    # After copy changes and a reorder, `nav.topnav > a:nth-child(2)` points at "Analytics"
    # and no tier is sure the relabelled "Requests" link is right.
    sel = "nav.topnav > a:nth-child(2)"
    open_demo(page, path="/dashboard")
    engine(page, store).click("nav.tickets", sel, expect=expect.url_endswith("#/tickets"))

    open_demo(page, "relabel,reorder,decoy", path="/dashboard")
    strict = Policy(find_timeout_ms=300, expect_timeout_ms=1000, strict=True)
    with pytest.raises(HealFailed):
        engine(page, store, policy=strict).click("nav.tickets", sel, expect=expect.url_endswith("#/tickets"))
    assert acted(page) is None  # nothing was clicked
