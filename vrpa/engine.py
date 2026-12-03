"""The healing engine: run a test step, and when its selector breaks, find the element another way.

Order of play for every step:

1. Try the stored selector (the original, or an approved heal).
2. If it matches exactly one element, compare that element with the recorded
   fingerprint. If it no longer resembles the recording, or another element
   resembles it more and a healer is confident about that other element, the
   selector is treated as broken (e.g. `nav a:nth-child(2)` after the links
   were reordered). Plain Playwright would click it.
3. Otherwise run the healers in order (DOM, appearance, vision model) and take
   the first confident, unambiguous answer. If none is confident, fail without
   acting: a loud failure is cheaper than a wrong click.
4. Act, then check the step's expected outcome. A heal whose outcome check
   fails is rejected and the step fails.
5. Verified heals from the cheap tiers with a high score update the stored
   selector automatically; the rest wait in the review queue (`vrpa review`).
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from .agent import PageAgent, element_png
from .expect import Expectation
from .healers import HealContext, HealOutcome, default_healers
from .store import LocatorStore

log = logging.getLogger("vrpa")


@dataclass
class Policy:
    find_timeout_ms: int = 1500        # how long the stored selector gets before healing starts
    action_timeout_ms: int = 5000
    expect_timeout_ms: int = 3000
    drift_threshold: float = 0.45      # below this, a matching selector is treated as pointing at the wrong element
    drift_check_below: float = 0.90    # below this, also check whether another element matches the recording better
    challenge_gap: float = 0.03        # ...and if one does by this much, ask the healers for a second opinion
    strict: bool = True                # refuse, instead of trusting the selector, when that second opinion is inconclusive
    auto_approve_score: float = 0.80
    auto_approve_tiers: Sequence[str] = ("dom", "visual")
    record: bool = True                # record fingerprints on the first passing run


@dataclass
class StepResult:
    key: str
    action: str
    requested_selector: str
    selector_used: Optional[str] = None
    tier: str = "direct"               # direct | dom | visual | vision
    healed: bool = False
    drift: bool = False
    recorded: bool = False
    broken_reason: Optional[str] = None
    score: Optional[float] = None
    margin: Optional[float] = None
    verified: Optional[bool] = None
    heal_id: Optional[int] = None
    heal_status: Optional[str] = None
    attempts: List[Dict[str, Any]] = field(default_factory=list)
    heal_ms: float = 0.0
    total_ms: float = 0.0
    cost_usd: float = 0.0
    error: Optional[str] = None


class StepFailed(AssertionError):
    def __init__(self, message: str, result: StepResult):
        super().__init__(message)
        self.result = result


class HealFailed(StepFailed):
    """The selector broke and no tier found the element confidently. Nothing was clicked."""


class Engine:
    def __init__(
        self,
        page: Page,
        store: LocatorStore,
        healers: Optional[list] = None,
        policy: Optional[Policy] = None,
        run_id: Optional[str] = None,
    ):
        self.page = page
        self.store = store
        self.healers = healers if healers is not None else default_healers()
        self.policy = policy or Policy()
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self.agent = PageAgent(page)
        self.results: List[StepResult] = []

    # -- public API ---------------------------------------------------------
    def click(self, key: str, selector: str, *, intent: Optional[str] = None,
              expect: Optional[Expectation] = None) -> StepResult:
        return self._step("click", key, selector, None, intent, expect)

    def fill(self, key: str, selector: str, value: str, *, intent: Optional[str] = None,
             expect: Optional[Expectation] = None) -> StepResult:
        return self._step("fill", key, selector, value, intent, expect)

    def select(self, key: str, selector: str, option: str, *, intent: Optional[str] = None,
               expect: Optional[Expectation] = None) -> StepResult:
        return self._step("select", key, selector, option, intent, expect)

    def press(self, key: str, selector: str, keys: str, *, intent: Optional[str] = None,
              expect: Optional[Expectation] = None) -> StepResult:
        return self._step("press", key, selector, keys, intent, expect)

    # -- internals ----------------------------------------------------------
    def _direct(self, selector: str):
        """The stored selector's element if it resolves to exactly one visible element."""
        loc = self.page.locator(selector)
        try:
            loc.first.wait_for(state="visible", timeout=self.policy.find_timeout_ms)
        except PlaywrightTimeoutError:
            n = loc.count()
            return None, ("no element matches" if n == 0 else f"{n} matching element(s), none visible")
        except PlaywrightError as e:
            return None, f"selector error: {e.message.splitlines()[0]}"
        n = loc.count()
        if n != 1:
            return None, f"{n} elements match"
        return loc, None

    def _step(self, action: str, key: str, selector: str, arg: Optional[str], intent: Optional[str],
              expect: Optional[Expectation]) -> StepResult:
        t0 = time.perf_counter()
        res = StepResult(key=key, action=action, requested_selector=selector)
        self.results.append(res)
        self.agent.ensure()

        rec = self.store.get(key)
        if rec and rec.original_selector != selector:
            log.info("%s: selector changed in the test code, recording it afresh", key)
            self.store.delete(key)
            rec = None
        active = rec.active_selector if rec else selector

        ctx = HealContext(self.agent, key, action, intent,
                          rec.fingerprint if rec else None, rec.crop if rec else None)
        chosen: Optional[HealOutcome] = None
        target, why = self._direct(active)
        if target is not None and rec and rec.fingerprint:
            target, why, chosen = self._second_opinion(target, ctx, res)

        new_fp = new_crop = None
        if target is not None:
            res.selector_used = active
            if rec is None and self.policy.record:
                self.store.put_baseline(key, selector, self.agent.fingerprint(target), element_png(target))
                res.recorded = True
        else:
            res.broken_reason = why
            if chosen is None:
                log.info("%s: %s (%s); healing", key, why, active)
                chosen = self._heal(ctx, res)
            if chosen is None:
                res.total_ms = (time.perf_counter() - t0) * 1000
                reasons = "; ".join(f"{a['tier']}: {a['reason']}" for a in res.attempts)
                res.error = f"could not heal {key}: {reasons}"
                raise HealFailed(res.error, res)
            idx = chosen.index
            new_fp = ctx.candidates[idx]
            new_crop = self.agent.crop(idx)
            new_sel = self.agent.best_selector(idx)
            target = self.page.locator(new_sel) if new_sel else self.agent.candidate_handle(idx)
            res.healed, res.tier, res.selector_used = True, chosen.tier, new_sel
            res.score, res.margin = chosen.score, chosen.margin
            log.info("%s: healed by %s (score %.2f) -> %s", key, chosen.tier, chosen.score, new_sel)

        self.agent.mark_acted(target)
        try:
            auto_ok = self._act(target, action, arg)
        except PlaywrightError as e:
            res.verified = False
            res.error = f"action failed: {e.message.splitlines()[0]}"
            self._record_heal(res, chosen, rec, active, new_fp, new_crop)
            res.total_ms = (time.perf_counter() - t0) * 1000
            raise StepFailed(res.error, res)

        verified: Optional[bool] = auto_ok
        if auto_ok is not False and expect is not None:
            verified = expect.wait(self.page, self.policy.expect_timeout_ms)
            if not verified:
                res.error = f"expected outcome did not happen: {expect.description}"
        elif auto_ok is False:
            res.error = "the element did not take the value"
        res.verified = verified
        self._record_heal(res, chosen, rec, active, new_fp, new_crop)
        res.total_ms = (time.perf_counter() - t0) * 1000
        if verified is False:
            raise StepFailed(res.error or "verification failed", res)
        return res

    def _second_opinion(self, target, ctx: HealContext, res: StepResult):
        """Check that a selector which still matches still points at the recorded element.

        Catches selectors like `a:last-child` that keep matching after the page
        changed but now hit something else. Returns (target, why, chosen):
        target is None when the selector's element should not be used, and
        chosen is set when a healer already picked the replacement.
        """
        t0 = time.perf_counter()
        s = ctx.score(self.agent.fingerprint(target))
        if s < self.policy.drift_threshold:
            res.drift = True
            res.heal_ms += (time.perf_counter() - t0) * 1000
            return None, f"selector still matches, but the element no longer looks like the recorded one ({s:.2f})", None
        if s >= self.policy.drift_check_below:
            return target, None, None
        mine = self.agent.index_of(target)
        better = any(sc > s + self.policy.challenge_gap for i, sc in enumerate(ctx.dom_scores) if i != mine)
        res.heal_ms += (time.perf_counter() - t0) * 1000  # scoring time, which the DOM tier then reuses
        if not better:
            return target, None, None
        # Another element resembles the recording more. Ask the healers; override the
        # selector only if one of them is confident about a different element.
        out = self._heal(ctx, res)
        res.attempts = [dict(a, second_opinion=True) for a in res.attempts]
        if out is not None and out.index != mine:
            res.drift = True
            name = ctx.candidates[out.index].get("acc_name") or ctx.candidates[out.index].get("tag")
            why = f"selector still matches, but the {out.tier} tier is confident that {name!r} is the recorded element"
            return None, why, out
        if out is None and self.policy.strict:
            # Strict: the selector's element is in doubt and no tier can settle it. Refuse.
            res.drift = True
            res.error = (f"selector still matches, but another element resembles the recording more "
                         f"and no tier is confident which is right ({res.key})")
            raise HealFailed(res.error, res)
        return target, None, None

    def _heal(self, ctx: HealContext, res: StepResult) -> Optional[HealOutcome]:
        for healer in self.healers:
            try:
                out = healer.heal(ctx)
            except Exception as e:  # a provider outage should fail the tier, not the run
                log.warning("%s: %s healer error: %s", ctx.key, healer.name, e)
                out = HealOutcome(healer.name, False, reason=f"error: {e}")
            res.attempts.append(out.as_dict())
            res.heal_ms += out.elapsed_ms
            res.cost_usd += out.cost_usd
            if out.accepted:
                return out
        return None

    def _act(self, target, action: str, arg: Optional[str]) -> Optional[bool]:
        """Perform the action. Returns the built-in check result for fill/select, else None."""
        t = self.policy.action_timeout_ms
        if action == "click":
            target.click(timeout=t)
            return None
        if action == "fill":
            target.fill(arg or "", timeout=t)
            try:
                return target.input_value(timeout=t) == (arg or "")
            except PlaywrightError:
                return None  # contenteditable and friends
        if action == "select":
            try:
                target.select_option(label=arg, timeout=t)
            except PlaywrightError:
                target.select_option(value=arg, timeout=t)
            picked = target.evaluate("el => [el.value, el.options[el.selectedIndex] && el.options[el.selectedIndex].text]")
            return arg in picked
        if action == "press":
            target.press(arg or "Enter", timeout=t)
            return None
        raise ValueError(f"unknown action {action!r}")

    def _record_heal(self, res: StepResult, chosen: Optional[HealOutcome], rec, old_selector: str,
                     new_fp, new_crop) -> None:
        if chosen is None:
            return
        if res.verified is False:
            status = "rejected"
        elif (res.verified and res.selector_used and chosen.tier in self.policy.auto_approve_tiers
              and chosen.score >= self.policy.auto_approve_score):
            status = "approved"
        else:
            status = "pending"
        if rec is None:
            # Nothing recorded yet (the step was healed from its intent alone): create the row the heal applies to.
            self.store.put_baseline(res.key, res.requested_selector, new_fp or {}, None)
        existing = [h for h in self.store.heals(status="pending", key=res.key) if h.new_selector == res.selector_used]
        if status == "pending" and existing:
            res.heal_id, res.heal_status = existing[0].id, "pending"
            return
        res.heal_id = self.store.record_heal(
            key=res.key, old_selector=old_selector, new_selector=res.selector_used, tier=chosen.tier,
            score=chosen.score, margin=chosen.margin, verified=res.verified, status=status,
            evidence={"broken_reason": res.broken_reason, "drift": res.drift, "attempts": res.attempts},
            new_fingerprint=new_fp, new_crop=new_crop, run_id=self.run_id,
        )
        res.heal_status = status
