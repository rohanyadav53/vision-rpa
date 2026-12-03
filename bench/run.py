"""Benchmark: plain Playwright vs vrpa on the demo site under 15 kinds of page change.

    python -m bench.run                    # offline tiers only
    python -m bench.run --vision claude    # also the vision tier (needs Anthropic credentials, costs money)
    python -m bench.run --vision ollama --ollama-model qwen2.5vl:7b

Two measurements:

* per step: each of the 14 steps is set up on its own (the page is put straight
  into the right state), so one failure does not hide the next.
* end to end: the whole flow from the login page, as a real test would run.

Grading uses the demo site's answer key (window.__bench), which the engine
never reads. Results go to bench/results/.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from vrpa import DomHealer, Engine, LocatorStore, Policy, StepFailed, VisionHealer, VisualHealer
from vrpa.providers import ClaudeProvider, OllamaProvider

from .flow import HELD_OUT, HELD_OUT_2, STEPS, TUNING, Step, url_for

RESULTS = Path(__file__).resolve().parent / "results"
VIEWPORT = {"width": 1280, "height": 800}
ACTED = "() => (window.__vrpa && window.__vrpa.acted) ? window.__bench.idOf(window.__vrpa.acted) : null"
# Whether the engine acted at all (a decoy has no answer-key id, so ACTED alone can't tell).
STRICT = True  # --lenient turns it off
ACTED_ANY = "() => !!(window.__vrpa && window.__vrpa.acted)"


class CallBudget:
    """Wraps a vision provider and refuses calls past a cap, so a run can't overspend.

    A refused call raises; the engine treats that as the vision tier failing, so
    the step is refused rather than guessed.
    """

    def __init__(self, provider, max_calls: int):
        self.provider = provider
        self.name = provider.name
        self.model = getattr(provider, "model", "")
        self.max_calls = max_calls
        self.calls = 0
        self.cost = 0.0

    def choose(self, request):
        if self.calls >= self.max_calls:
            raise RuntimeError(f"vision call cap of {self.max_calls} reached")
        self.calls += 1
        choice = self.provider.choose(request)
        self.cost += choice.cost_usd
        return choice


def run_engine_step(engine: Engine, step: Step):
    fn = {"click": engine.click, "fill": engine.fill, "select": engine.select}[step.action]
    args = (step.key, step.selector) if step.action == "click" else (step.key, step.selector, step.arg)
    return fn(*args, intent=step.intent, expect=step.expect)


def setup(page, mutations: str, state: dict) -> None:
    page.goto("about:blank")  # force a fresh document: app state and the in-page agent start clean
    page.goto(url_for(mutations))
    page.evaluate("st => window.__bench.setup(st)", state)


def playwright_resolution(page, step: Step) -> str:
    """What plain Playwright's locator would hit: ok, broken (0 or 2+ matches) or wrong (a different element)."""
    loc = page.locator(step.selector)
    try:
        n = loc.count()
    except PlaywrightError:
        return "broken"
    if n != 1:
        return "broken"
    return "ok" if loc.evaluate("el => window.__bench.idOf(el)") == step.bench_id else "wrong"


def make_healers(config: str, provider) -> list:
    healers = [DomHealer()]
    if "visual" in config:
        healers.append(VisualHealer())
    if "vision" in config:
        healers.append(VisionHealer(provider))
    return healers


def record_baseline(page, path: Path) -> None:
    store = LocatorStore(path)
    engine = Engine(page, store, policy=Policy(find_timeout_ms=400))
    for step in STEPS:
        setup(page, "", step.state)
        res = run_engine_step(engine, step)
        acted = page.evaluate(ACTED)
        assert res.tier == "direct" and acted == step.bench_id, f"baseline broken at {step.key}"
    store.close()


def per_step(page, scenario: str, mutations: str, config: str, baseline: Path, provider, tmp: Path) -> List[dict]:
    db = tmp / f"{config}-{scenario}.db"
    store = LocatorStore(baseline).copy_to(db)
    engine = Engine(page, store, healers=make_healers(config, provider), policy=Policy(find_timeout_ms=400, strict=STRICT))
    rows = []
    for step in STEPS:
        setup(page, mutations, step.state)
        pw = playwright_resolution(page, step)
        err = None
        t0 = time.perf_counter()
        try:
            res = run_engine_step(engine, step)
        except StepFailed as e:
            res, err = e.result, str(e)
        wall_ms = (time.perf_counter() - t0) * 1000
        acted = page.evaluate(ACTED)
        if not page.evaluate(ACTED_ANY):
            outcome = "refused"  # no element confident enough: nothing was clicked
        elif acted == step.bench_id:
            outcome = "ok" if res.verified is not False else "ok-unverified"
        else:
            outcome = "wrong-caught" if res.verified is False else "wrong-uncaught"
        rows.append({
            "config": config, "scenario": scenario, "mutations": mutations, "step": step.key,
            "playwright": pw, "outcome": outcome, "tier": res.tier, "healed": res.healed, "drift": res.drift,
            "score": res.score, "margin": res.margin, "verified": res.verified, "selector": res.selector_used,
            "heal_ms": round(res.heal_ms, 1), "wall_ms": round(wall_ms, 1), "cost_usd": res.cost_usd,
            "attempts": res.attempts, "error": err,
        })
    store.close()
    return rows


def end_to_end(page, scenario: str, mutations: str, config: Optional[str], baseline: Path, provider, tmp: Path) -> dict:
    """Run the whole flow once. config=None runs plain Playwright."""
    setup(page, mutations, {"path": "/login", "user": None})
    engine = None
    if config:
        store = LocatorStore(baseline).copy_to(tmp / f"e2e-{config}-{scenario}.db")
        engine = Engine(page, store, healers=make_healers(config, provider), policy=Policy(find_timeout_ms=400, strict=STRICT))
    done, wrong = 0, []
    failure = None
    for step in STEPS:
        page.evaluate("() => { if (window.__vrpa) window.__vrpa.acted = null; }")
        try:
            if engine:
                run_engine_step(engine, step)
                acted = page.evaluate(ACTED)
            else:
                loc = page.locator(step.selector)
                acted = loc.evaluate("el => window.__bench.idOf(el)", timeout=1000)
                if step.action == "click":
                    loc.click(timeout=1000)
                elif step.action == "fill":
                    loc.fill(step.arg, timeout=1000)
                else:
                    loc.select_option(label=step.arg, timeout=1000)
                if step.expect and not step.expect.wait(page, 1500):
                    raise AssertionError(f"expected: {step.expect.description}")
            if acted != step.bench_id:
                wrong.append(step.key)
            done += 1
        except (StepFailed, PlaywrightError, AssertionError) as e:
            if engine and page.evaluate(ACTED_ANY) and page.evaluate(ACTED) != step.bench_id:
                wrong.append(step.key)
            failure = {"step": step.key, "error": str(e).splitlines()[0][:200]}
            break
    if engine:
        engine.store.close()
    return {"config": config or "playwright", "scenario": scenario, "completed": done, "total": len(STEPS),
            "passed": done == len(STEPS), "wrong_actions": wrong, "failure": failure}


def summarise(rows: List[dict], e2e: List[dict], configs: List[str], vision_name: Optional[str]) -> str:
    out = []
    ran = {r["scenario"] for r in rows}
    groups = [(title, [s for s in names if s in ran]) for title, names in
              [("Single changes", TUNING), ("Combinations, set 1", list(HELD_OUT)),
               ("Combinations, set 2", list(HELD_OUT_2))]]
    groups = [g for g in groups if g[1]]
    n_steps = len(STEPS)
    for config in configs:
        out.append(f"### Per step: {config}\n")
        out.append("| Change | Playwright: still works | broken | **wrong element** | vrpa: correct | refused (nothing clicked) "
                   "| wrong, caught by check | **wrong, not caught** | tiers used |")
        out.append("|---|---|---|---|---|---|---|---|---|")
        for title, scenarios in groups:
            tot = Counter()
            for sc in scenarios:
                rs = [r for r in rows if r["config"] == config and r["scenario"] == sc]
                pw = Counter(r["playwright"] for r in rs)
                oc = Counter(r["outcome"] for r in rs)
                tiers = Counter(r["tier"] for r in rs if r["healed"] and r["outcome"].startswith("ok"))
                tot.update({f"pw_{k}": v for k, v in pw.items()})
                tot.update({f"oc_{k}": v for k, v in oc.items()})
                tot.update({f"tier_{k}": v for k, v in tiers.items()})
                tier_txt = ", ".join(f"{k} {v}" for k, v in sorted(tiers.items())) or "-"
                out.append(f"| {sc} | {pw['ok']} | {pw['broken']} | {pw['wrong']} | {oc['ok'] + oc['ok-unverified']} | "
                           f"{oc['refused']} | {oc['wrong-caught']} | {oc['wrong-uncaught']} | {tier_txt} |")
            k = len(scenarios) * n_steps
            tier_txt = ", ".join(f"{t[5:]} {v}" for t, v in sorted(tot.items()) if t.startswith("tier_")) or "-"
            out.append(f"| **{title} total ({k} steps)** | {tot['pw_ok']} | {tot['pw_broken']} | "
                       f"{tot['pw_wrong']} | {tot['oc_ok'] + tot['oc_ok-unverified']} | {tot['oc_refused']} | "
                       f"{tot['oc_wrong-caught']} | {tot['oc_wrong-uncaught']} | {tier_txt} |")
        heal_ms = [r["heal_ms"] for r in rows if r["config"] == config and r["healed"]]
        if heal_ms:
            q = statistics.quantiles(heal_ms, n=20) if len(heal_ms) >= 20 else None
            p95 = f", p95 {q[18]:.0f} ms" if q else ""
            out.append(f"\nHealing time per healed step: median {statistics.median(heal_ms):.0f} ms{p95} "
                       f"({len(heal_ms)} heals).")
        cost = sum(r["cost_usd"] for r in rows if r["config"] == config)
        if cost:
            calls = sum(1 for r in rows if r["config"] == config for a in r["attempts"] if a["tier"] == "vision")
            out.append(f"Vision model ({vision_name}): {calls} calls, ${cost:.3f} total.")
        out.append("")

    out.append("### End to end (whole 14-step flow from the login page)\n")
    names = ["playwright"] + configs
    out.append("| Change | " + " | ".join(names) + " |")
    out.append("|---|" + "---|" * len(names))
    for sc in [s for s in TUNING + list(HELD_OUT) + list(HELD_OUT_2) if s in ran]:
        cells = []
        for name in names:
            r = next(x for x in e2e if x["scenario"] == sc and x["config"] == name)
            cell = "passed" if r["passed"] else f"stopped at step {r['completed'] + 1}"
            if r["wrong_actions"]:
                cell += f" (**wrong: {', '.join(r['wrong_actions'])}**)"
            cells.append(cell)
        out.append(f"| {sc} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vision", choices=["none", "claude", "ollama"], default="none")
    ap.add_argument("--ollama-model", default="qwen2.5vl:7b")
    ap.add_argument("--claude-model", default="claude-opus-5-5")
    ap.add_argument("--only", nargs="*", help="scenario names to run")
    ap.add_argument("--tag", default="", help="suffix for the output files")
    ap.add_argument("--lenient", action="store_true", help="trust the selector when a second opinion is inconclusive (old default)")
    ap.add_argument("--max-vision-calls", type=int, default=80,
                    help="stop calling the vision model after this many calls (spending cap)")
    args = ap.parse_args(argv)
    global STRICT
    STRICT = not args.lenient

    provider = None
    configs = ["dom", "dom+visual"]
    if args.vision == "claude":
        provider = CallBudget(ClaudeProvider(model=args.claude_model), args.max_vision_calls)
    elif args.vision == "ollama":
        provider = CallBudget(OllamaProvider(model=args.ollama_model), args.max_vision_calls)
    if provider:
        configs.append("dom+visual+vision")

    scenarios: Dict[str, str] = {m: m for m in TUNING}
    scenarios.update(HELD_OUT)
    scenarios.update(HELD_OUT_2)
    if args.only:
        scenarios = {k: v for k, v in scenarios.items() if k in args.only}

    RESULTS.mkdir(exist_ok=True)
    rows, e2e = [], []
    started = time.time()
    with tempfile.TemporaryDirectory() as tmpdir, sync_playwright() as p:
        tmp = Path(tmpdir)
        browser = p.chromium.launch()
        page = browser.new_page(viewport=VIEWPORT)
        baseline = tmp / "baseline.db"
        record_baseline(page, baseline)
        for name, mutations in scenarios.items():
            print(f"{name:<22}", end="", flush=True)
            for config in configs:
                rows += per_step(page, name, mutations, config, baseline, provider, tmp)
            e2e.append(end_to_end(page, name, mutations, None, baseline, provider, tmp))
            for config in configs:
                e2e.append(end_to_end(page, name, mutations, config, baseline, provider, tmp))
            ok = {c: sum(1 for r in rows if r["scenario"] == name and r["config"] == c and r["outcome"].startswith("ok"))
                  for c in configs}
            print("  ".join(f"{c}: {v}/{len(STEPS)}" for c, v in ok.items()))
        browser.close()

    meta = {"date": time.strftime("%Y-%m-%d"), "seconds": round(time.time() - started), "configs": configs,
            "vision": None if not provider else f"{provider.name}:{getattr(provider, 'model', '')}",
            "vision_calls": provider.calls if provider else 0,
            "vision_cost_usd": round(provider.cost, 4) if provider else 0.0,
            "strict": STRICT, "python": sys.version.split()[0]}
    if provider:
        print(f"Vision model calls: {provider.calls} (cap {provider.max_calls}), cost ${provider.cost:.3f}")
    suffix = ("" if not provider else f"-{provider.name}") + (f"-{args.tag}" if args.tag else "")
    (RESULTS / f"results{suffix}.json").write_text(json.dumps({"meta": meta, "steps": rows, "e2e": e2e}, indent=1))
    md = summarise(rows, e2e, configs, meta["vision"])
    (RESULTS / f"results{suffix}.md").write_text(f"<!-- generated by bench/run.py on {meta['date']} -->\n\n{md}\n")
    print()
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
