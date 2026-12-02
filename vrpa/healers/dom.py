"""Tier 1: find the element whose attributes, text, context and position best match the recording."""
from __future__ import annotations

import time

from .base import HealContext, HealOutcome, pick


class DomHealer:
    name = "dom"

    def __init__(self, accept: float = 0.62, margin: float = 0.08, floor: float = 0.45, strong_margin: float = 0.20):
        self.accept = accept
        self.margin = margin
        self.floor = floor
        self.strong_margin = strong_margin

    def heal(self, ctx: HealContext) -> HealOutcome:
        t0 = time.perf_counter()
        if ctx.baseline is None:
            return HealOutcome(self.name, False, reason="no recorded fingerprint for this step")
        out = pick(self.name, ctx, ctx.dom_scores, self.accept, self.margin, self.floor, self.strong_margin)
        out.elapsed_ms = (time.perf_counter() - t0) * 1000
        return out
