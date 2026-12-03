"""Build docs/demo.gif from a real engine run on the demo app.

    python examples/make_demo_gif.py      (needs Pillow: pip install pillow)

Every box and number in the GIF comes from what the engine did in this run.
"""
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vrpa import Engine, LocatorStore, Policy, expect  # noqa: E402
from vrpa.cli import _fmt  # noqa: E402

SITE = (ROOT / "demo" / "site" / "index.html").as_uri()
W, H, BAR = 1280, 640, 96
FONT = ImageFont.load_default(size=26)
SMALL = ImageFont.load_default(size=20)
MONO = ImageFont.load_default(size=19)


def open_demo(page, mutations, **state):
    page.goto("about:blank")
    page.goto(SITE + (f"?m={mutations}" if mutations else ""))
    page.evaluate("st => window.__bench.setup(st)", state)


def shot(page):
    path = Path(tempfile.mkstemp(suffix=".png")[1])
    page.screenshot(path=str(path), clip={"x": 0, "y": 0, "width": W, "height": H})
    return Image.open(path).convert("RGB")


def frame(img, title, detail="", boxes=()):
    """Screenshot with optional boxes [(bbox, colour, label)] and a caption bar."""
    out = Image.new("RGB", (W, H + BAR), (17, 19, 23))
    out.paste(img, (0, 0))
    d = ImageDraw.Draw(out)
    for b, colour, label, *where in boxes:
        x0, y0, x1, y1 = b["x"] - 4, b["y"] - 4, b["x"] + b["width"] + 4, b["y"] + b["height"] + 4
        d.rectangle([x0, y0, x1, y1], outline=colour, width=4)
        if label:
            tw = d.textlength(label, font=SMALL)
            if where and where[0] == "left":  # beside the box, so it can't cover a neighbour
                lx, ly = x0 - tw - 22, y0 + (y1 - y0 - 30) / 2
            else:
                lx, ly = x0, y1 + 4
            d.rectangle([lx, ly, lx + tw + 14, ly + 30], fill=colour)
            d.text((lx + 7, ly + 4), label, font=SMALL, fill=(255, 255, 255))
    d.text((24, H + 16), title, font=FONT, fill=(240, 242, 245))
    if detail:
        d.text((24, H + 56), detail, font=SMALL, fill=(150, 160, 175))
    return out


def text_frame(lines, title):
    out = Image.new("RGB", (W, H + BAR), (11, 13, 16))
    d = ImageDraw.Draw(out)
    y = 40
    for line in lines:
        colour = (230, 90, 90) if line.lstrip().startswith("- ") else (90, 210, 130) if line.lstrip().startswith("+ ") else (200, 205, 215)
        d.text((40, y), line, font=MONO, fill=colour)
        y += 30
    d.text((24, H + 16), title, font=FONT, fill=(240, 242, 245))
    return out


def main():
    frames = []
    store = LocatorStore(Path(tempfile.mkdtemp()) / "demo.db")
    green, red = (22, 150, 90), (210, 50, 50)
    with sync_playwright() as p:
        page = p.chromium.launch().new_page(viewport={"width": W, "height": 800})
        login = {"path": "/login", "user": None, "login": {"u": "qa.lead", "p": "hunter2"}}
        check = expect.url_endswith("#/dashboard")

        # 1. Record on the original site.
        open_demo(page, "", **login)
        old_box = page.locator("#login-btn").bounding_box()
        frames.append(frame(shot(page), "Run 1: the test clicks #login-btn and records the element",
                            "tag, label, test id, surrounding text, position and a screenshot crop",
                            [(old_box, green, "#login-btn")]))
        Engine(page, store, policy=Policy(auto_approve_tiers=())).click("login.submit", "#login-btn", expect=check)

        # 2. Run again after a redesign.
        open_demo(page, "ids,classes,relabel", **login)
        before = shot(page)
        frames.append(frame(before, "Run 2: the site was redesigned",
                            "ids renamed, classes hashed, 'Sign in' became 'Log in'. #login-btn matches nothing."))
        r = Engine(page, store, policy=Policy(auto_approve_tiers=())).click("login.submit", "#login-btn", expect=check)
        open_demo(page, "ids,classes,relabel", **login)
        new_box = page.locator(r.selector_used).bounding_box()
        frames.append(frame(before, f"DOM tier found it in {r.heal_ms:.0f} ms (score {r.score:.2f})",
                            f"new selector: {r.selector_used}", [(new_box, green, "healed")]))
        open_demo(page, "ids,classes,relabel", path="/dashboard")
        frames.append(frame(shot(page), "Clicked, then checked: the URL ends with #/dashboard",
                            "the heal only counts once the step's outcome check passes"))

        # 3. A selector that still matches but now hits the wrong element.
        sel = ".dropdown-menu > a:last-child"
        open_demo(page, "", path="/tickets", menuOpen=True)
        Engine(page, store).click("menu.signout", sel, expect=expect.url_endswith("#/login"))
        open_demo(page, "reorder", path="/tickets", menuOpen=True)
        img = shot(page)
        wrong = page.locator(sel).bounding_box()
        r2 = Engine(page, store).click("menu.signout", sel, expect=expect.url_endswith("#/login"))
        open_demo(page, "reorder", path="/tickets", menuOpen=True)
        right = page.locator(r2.selector_used).bounding_box()
        frames.append(frame(img, "The menu was reordered: a:last-child now points at Settings",
                            "plain Playwright would click it; vrpa noticed and clicked Sign out",
                            [(wrong, red, "old selector", "left"), (right, green, "vrpa", "left")]))

    # 4. The review queue.
    review = []
    for h in store.heals(status="pending"):
        review += _fmt(h).splitlines() + [""]
    frames.append(text_frame(["$ python -m vrpa review", ""] + review[:16],
                             "Heals wait for review, like a code diff"))

    out = ROOT / "docs" / "demo.gif"
    small = [f.resize((W * 3 // 4, (H + BAR) * 3 // 4), Image.LANCZOS) for f in frames]
    small[0].save(out, save_all=True, append_images=small[1:], duration=[2600] * (len(small) - 1) + [4200], loop=0,
                  optimize=True)
    print(f"wrote {out} ({out.stat().st_size // 1024} KB, {len(frames)} frames)")


if __name__ == "__main__":
    main()
