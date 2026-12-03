# vision-rpa

[![CI](https://github.com/rohanyadav53/vision-rpa/actions/workflows/ci.yml/badge.svg)](https://github.com/rohanyadav53/vision-rpa/actions/workflows/ci.yml)

Self-healing browser automation on top of Playwright. When a test's selector
breaks because the page changed, vrpa looks for the element another way, checks
that the step still did what it should, and queues the new selector for review
instead of quietly rewriting the test.

![A real run: a selector breaks after a redesign, vrpa heals it, checks the outcome, catches a selector that now points at the wrong menu item, and queues the heal for review](docs/demo.gif)

*A real run on the demo app (regenerate it with `python examples/make_demo_gif.py`).*

## How it heals

Each step names an element (`"login.submit"`), gives its selector, and optionally
says what should happen next:

```python
from vrpa import Engine, LocatorStore, expect

engine = Engine(page, LocatorStore(".vrpa/locators.db"))
engine.fill("login.username", "#username", "qa.lead")
engine.click("login.submit", "#login-btn", intent="the sign-in button",
             expect=expect.url_endswith("#/dashboard"))
```

On the first passing run vrpa records a fingerprint of each element: tag, role,
accessible name, label, test id, `name`, `href`, classes, the text of the row
or form it sits in, position, and a cropped screenshot. On later runs:

| Step | What happens | Cost |
|---|---|---|
| 1. Stored selector | Used if it matches exactly one visible element. | free |
| 2. Second opinion | If that element no longer resembles the recording, or another element resembles it more, the healers are asked. The selector is overridden only if one of them is confident about a different element; if none can decide, the step is refused (strict mode, the default). This catches selectors that still match but now point elsewhere, like `a:last-child` after a menu was reordered. | 10–40 ms, only when triggered |
| 3. DOM tier | Scores every candidate against the fingerprint. Rare classes count more than common ones, and row text separates repeated buttons. Accepts only a clear winner. | ~10 ms |
| 4. Visual tier | Compares each candidate's on-screen pixels with the recorded crop (OpenCV, normalised cross-correlation) and combines that with the DOM score. | ~20–70 ms |
| 5. Vision tier (optional) | Numbers the candidates on a screenshot (below) and asks a vision-language model which one it is. The answer is a mark number, so it always maps to a real element. Claude and Ollama adapters are included. | one model call (median 24 s with a local 7B model) |
| 6. Act and check | Fills are read back. The step's `expect` must pass, or the heal is rejected and the step fails. | |
| 7. Cache | Verified heals from the DOM and visual tiers with a score of 0.80 or more update the stored selector. Everything else waits for `vrpa review`. | |

If no tier is confident, the step fails **without clicking anything**. A loud
failure costs less than a wrong click that passes.

<img src="docs/marks.png" width="300" alt="Login page with candidate elements outlined and numbered">

*What the vision tier sends: candidates outlined and numbered. On this page
"Sign in" became "LOG IN" and a "SIGN IN WITH SSO" decoy appeared.*

Reviewing heals works like reviewing a diff:

```
$ python -m vrpa review
#3  login.submit  [pending]  tier=dom  score=0.65  margin=0.44  outcome check passed
  - #login-btn
  + [data-testid="login-submit"]
    why: no element matches
       dom: accepted

$ python -m vrpa review approve 3
```

## Results

The benchmark runs a 14-step helpdesk flow on a demo app that ships in this repo
(`demo/site`). The flow covers sign-in, navigation, a modal form with a drop-down,
a per-row action in a table, search and a dropdown menu. Its selectors are the
kind real suites contain: ids, utility classes, `>` combinators and
`nth-child`. The app can apply 11 kinds of change:

* renamed ids
* hashed class names
* removed test ids
* extra wrapper elements
* reordered elements
* new labels
* a restyle
* buttons turned into `div role=button`
* the form moved into shadow DOM
* look-alike decoy elements
* a new layout

An answer key hidden from the engine records which element each step should
hit, and the grader uses it to classify every action.

Each step is tested on its own: the app is put straight into that step's state,
so one failure doesn't hide the next. The table counts steps; vrpa ran with the
DOM and visual tiers only, with no model calls.

| | Steps | Playwright: broken | Playwright: **wrong element** | vrpa: correct | vrpa: refused (nothing clicked) | vrpa: wrong, caught by check | vrpa: **wrong, not caught** |
|---|---|---|---|---|---|---|---|
| Single changes | 154 | 23 | 3 | **154** | 0 | 0 | 0 |
| Combinations, set 1 | 56 | 36 | 2 | **47** | 9 | 0 | 0 |
| Combinations, set 2 | 56 | 34 | 2 | **50** | 6 | 0 | 0 |

Running the whole flow end to end, as a real test would, plain Playwright
finished **5 of 19** variants and vrpa finished **15 of 19**, with **no wrong
clicks**. Healing took a median of 9–10 ms per healed step.

Strict mode is what removed the last wrong clicks. Without it (`--lenient`,
[`results-lenient.md`](bench/results/results-lenient.md)), the engine trusted
the old selector when its second opinion was inconclusive: two steps clicked
the wrong link (both caught by the outcome check) instead of being refused. The
correct counts are the same either way.

### With the vision tier (free, local model)

The same benchmark with Qwen2.5-VL 7B running locally through Ollama as the
last tier (run before strict mode existed). It is only called when the DOM and visual tiers can't decide.

| | Steps | vrpa: correct | refused | wrong, caught by check | **wrong, not caught** |
|---|---|---|---|---|---|
| Single changes | 154 | **154** | 0 | 0 | 0 |
| Combinations, set 1 | 56 | **50** | 1 | 5 | 0 |
| Combinations, set 2 | 56 | **54** | 0 | 2 | 0 |

In the per-step runs, the model made 15 calls and picked an element 14 times:
**7 right and 7 wrong**. It refused once. Every wrong pick was caught by the
step's outcome check.

**Its confidence is no guide.** It reported 0.95 for right and wrong picks
alike, so vision heals are never approved automatically; they always wait for
`vrpa review`.

With this model, the vision tier trades refusals for attempts: more steps pass,
but more wrong clicks happen. Whether that is worth it depends on what a wrong
click costs in your app. End to end it finished 15 of 19 variants, the same as
without it.

Cost: $0. Calls took a median of 24 s each on an M1 Pro with 16 GB of RAM, and
the run took 13 minutes. Claude is supported through the same interface but
has not been benchmarked.

**How the thresholds were set:**

1. **Single changes:** thresholds were set while looking at these.
2. **Set 1** (redesign, framework migration, copy changes, everything at once):
   run once with frozen settings, scoring 46/56 correct with 2 wrong clicks,
   both caught. That run is kept in
   [`bench/results/results-first-run.md`](bench/results/results-first-run.md).
3. **Changes after seeing set 1:** rare classes weighted higher, `href`
   weighted higher, the second-opinion check, and a second acceptance rule for
   a low score with a wide lead.
4. **Set 2** (rebrand, accessibility refactor, shadow-DOM migration, content
   reshuffle): written down before those changes and run once after them. Its
   numbers are the fairest estimate here.

Full tables, per-scenario end-to-end results and every heal's evidence:
[`bench/results/results.md`](bench/results/results.md) (no model, strict) and
[`bench/results/results-ollama.md`](bench/results/results-ollama.md) (with the
local model), each with its `.json`.

### What it doesn't do (yet)

- **A vision model brings wrong clicks back.** Without a model, strict mode
  made no wrong clicks in this benchmark. With the local model, 7 of its 14
  picks were wrong; the outcome checks caught all of them, but the clicks
  happened.
- **"Everything at once" is still hard.** Without a model, 6 of 14 steps are
  correct, 8 refused and 0 wrong. With the local model, 9 correct, 1 refused
  and 4 wrong (caught).
- **Claude hasn't been benchmarked.** Its adapter is tested against a fake
  client only. `python -m bench.run --vision claude` runs it; it calls Claude
  only when the cheaper tiers can't decide (21 calls in the local-model run).
- **One app, written for this purpose.** The demo app is mine. The mutations
  copy real failure modes, but this is not a measurement on production sites.
- **Browser only.** Chromium is tested, through the sync Playwright API. There
  is no desktop automation.
- **The outcome check is only as good as the `expect` you write.** A step with
  no `expect` can't catch a wrong click on its own.

## Running it

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]" && .venv/bin/playwright install chromium
```

```bash
.venv/bin/python -m pytest
```

```bash
.venv/bin/python examples/quickstart.py
```

```bash
.venv/bin/python -m bench.run
```

The benchmark takes about 4 minutes. For the vision tier:

- **Local model (free):** install [Ollama](https://ollama.com), run
  `ollama serve`, then `ollama pull qwen2.5vl:7b` (6 GB). Then run
  `python -m bench.run --vision ollama --ollama-model qwen2.5vl:7b`, which
  takes about 13 minutes on an M1 Pro.
- **Claude:** `python -m bench.run --vision claude`. Uses `claude-opus-5-5` by
  default; credentials come from `ANTHROPIC_API_KEY` or an `ant auth login`
  profile.

`--max-vision-calls` (default 80) caps the number of model calls per run.

Tested with Python 3.9 on macOS (Apple silicon) and Playwright 1.60 (Chromium
148); CI runs the tests on Ubuntu with Python 3.10 and 3.12, then the offline
benchmark.

## Layout

```
vrpa/
  engine.py          step runner: stored selector, second opinion, healing, checks, caching
  js/page_agent.js   in-page candidate collection, fingerprints, selector proposals
  similarity.py      fingerprint scoring
  healers/           dom.py, visual.py (OpenCV), vision.py (numbered screenshot + model)
  providers.py       Claude, Ollama and mock vision-model adapters
  store.py           SQLite: recorded locators and the review queue
  cli.py             python -m vrpa review / locators
bench/               flow, scenarios and the benchmark runner
demo/site/           the demo app and its mutations
tests/               36 tests (unit + Playwright against the demo app)
```

## Related work

Self-healing locators are not new:

- **Healenium:** open source, for Selenium.
- **Testim and mabl:** commercial tools with self-healing built in.
- **Skyvern and Browser Use:** drive browsers with vision models.

This project focuses on two questions those tools leave to the user: how often
a heal clicks the wrong thing, and what stops a wrong heal from becoming the
new normal. Its answers are verifying before caching, a review queue, and a
benchmark that counts wrong clicks separately from refusals.

## Licence

MIT. See [LICENSE](LICENSE).
