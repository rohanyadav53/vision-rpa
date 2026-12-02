"""Tier 3: ask a vision-language model to pick the element from a numbered screenshot.

Candidates are outlined and numbered on the screenshot ("set of marks"), so the
model answers with a number that maps back to a real DOM element. It never
returns free-form coordinates, which keeps a wrong answer from landing on
empty space or on an element nobody listed.
"""
from __future__ import annotations

import time
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np

from ..providers import VisionProvider, VisionRequest
from .base import HealContext, HealOutcome, decode_png, describe, encode_png

ACTION_WORDS = {"click": "click", "fill": "type into", "select": "choose an option in", "press": "press keys in",
                "check": "tick"}


def draw_marks(shot: np.ndarray, boxes: Sequence[Tuple[int, dict]]) -> np.ndarray:
    """Outline each box and label it with its number. `boxes` is [(number, bbox), ...]."""
    img = shot.copy()
    h, w = img.shape[:2]
    red = (40, 40, 220)
    for number, b in boxes:
        x0, y0 = int(b["x"]), int(b["y"])
        x1, y1 = int(b["x"] + b["w"]), int(b["y"] + b["h"])
        cv2.rectangle(img, (x0, y0), (x1, y1), red, 2)
        label = str(number)
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        lx, ly = max(0, x0), y0 - th - 6
        if ly < 0:
            ly = min(h - th - 6, y1 + 2)
        lx = min(lx, w - tw - 6)
        cv2.rectangle(img, (lx, ly), (lx + tw + 6, ly + th + 6), red, -1)
        cv2.putText(img, label, (lx + 3, ly + th + 2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    return img


def build_prompt(ctx: HealContext, n_marks: int) -> str:
    lines = [
        "A UI test step can no longer find its element because the page changed.",
        f"The step wants to {ACTION_WORDS.get(ctx.action, ctx.action)} this element: {ctx.intent or 'see the reference'}.",
    ]
    if ctx.baseline:
        b = ctx.baseline
        facts = {
            "visible text": b.get("text"), "label": b.get("label"), "accessible name": b.get("acc_name"),
            "role": b.get("role"), "placeholder": b.get("placeholder"), "surrounding text": b.get("context"),
        }
        lines.append("When the test last passed, the element had: " +
                     "; ".join(f"{k} = {v!r}" for k, v in facts.items() if v) + ".")
        lines.append("The first image shows how it looked then.")
    lines += [
        f"The last image is the page now. {n_marks} candidate elements are outlined in red and numbered 1 to {n_marks}.",
        "Labels and styling may have changed. Pick the candidate that does the same job for the user,",
        "not one that merely looks similar (for example 'Sign in with SSO' is not 'Sign in', and",
        "'Archive all' is not the archive button for one row).",
        "If none of them is that element, answer index -1. Give a confidence from 0 to 1.",
    ]
    return "\n".join(lines)


class VisionHealer:
    name = "vision"

    def __init__(self, provider: VisionProvider, accept: float = 0.7, max_marks: int = 24):
        self.provider = provider
        self.accept = accept
        self.max_marks = max_marks

    def heal(self, ctx: HealContext) -> HealOutcome:
        t0 = time.perf_counter()
        shot = decode_png(ctx.screenshot, gray=False)
        sh, sw = shot.shape[:2]

        def on_screen(fp) -> bool:
            b = fp["bbox"]
            return b["x"] + b["w"] > 0 and b["y"] + b["h"] > 0 and b["x"] < sw and b["y"] < sh

        order = [i for i in ctx.ranked(ctx.dom_scores) if on_screen(ctx.candidates[i])]
        chosen: List[int] = order[: self.max_marks]
        if not chosen:
            return HealOutcome(self.name, False, reason="no candidates on screen")
        # Number the marks in reading order, not by DOM score, so the numbering gives nothing away.
        chosen.sort(key=lambda i: (round(ctx.candidates[i]["bbox"]["y"] / 10), ctx.candidates[i]["bbox"]["x"]))
        marks = {n + 1: idx for n, idx in enumerate(chosen)}
        annotated = draw_marks(shot, [(n, ctx.candidates[i]["bbox"]) for n, i in marks.items()])
        request = VisionRequest(
            prompt=build_prompt(ctx, len(marks)),
            screenshot_png=encode_png(annotated),
            reference_png=ctx.baseline_crop,
            n_marks=len(marks),
        )
        choice = self.provider.choose(request)
        out = HealOutcome(self.name, False, score=choice.confidence, cost_usd=choice.cost_usd)
        out.top = [{"mark": choice.index, "confidence": choice.confidence, "reason": choice.reason}]
        if choice.index not in marks:
            out.reason = f"model found no match ({choice.reason})" if choice.index == -1 else \
                f"model answered {choice.index}, which is not a mark"
        elif choice.confidence < self.accept:
            out.index = marks[choice.index]
            out.reason = f"model confidence {choice.confidence:.2f} is below {self.accept:.2f}"
        else:
            out.index = marks[choice.index]
            out.accepted = True
            out.reason = f"model picked mark {choice.index}: {describe(ctx.candidates[out.index])}"
        out.elapsed_ms = (time.perf_counter() - t0) * 1000
        return out
