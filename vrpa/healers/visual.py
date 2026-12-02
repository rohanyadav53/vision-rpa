"""Tier 2: compare how each candidate looks now with how the element looked when recorded.

The recorded crop is matched against every candidate's on-screen region with
OpenCV (normalised cross-correlation on blurred greyscale), and the result is
fused with the DOM score. Appearance helps most when markup changed but the
page looks the same (renamed ids, hashed classes, swapped tags).
"""
from __future__ import annotations

import time
from typing import Optional

import cv2
import numpy as np

from .base import HealContext, HealOutcome, decode_png, pick


def appearance_sim(template: np.ndarray, region: np.ndarray) -> float:
    """Similarity in [0, 1] of two greyscale images of possibly different sizes."""
    if template.size == 0 or region.size == 0:
        return 0.0
    th, tw = template.shape[:2]
    rh, rw = region.shape[:2]
    size = np.sqrt(min(th * tw, rh * rw) / max(th * tw, rh * rw))
    resized = cv2.resize(region, (tw, th), interpolation=cv2.INTER_AREA)
    a = cv2.GaussianBlur(template, (3, 3), 0).astype(np.float32)
    b = cv2.GaussianBlur(resized, (3, 3), 0).astype(np.float32)
    if a.std() < 4 or b.std() < 4:
        # Flat images (an empty text box): correlation is undefined, compare levels instead.
        sim = 1.0 - float(np.mean(np.abs(a - b))) / 255.0
    else:
        sim = float(cv2.matchTemplate(b, a, cv2.TM_CCOEFF_NORMED)[0][0])
    return max(0.0, sim) * (0.7 + 0.3 * size)


def region_of(shot: np.ndarray, bbox) -> Optional[np.ndarray]:
    h, w = shot.shape[:2]
    x0, y0 = int(round(bbox["x"])), int(round(bbox["y"]))
    x1, y1 = int(round(bbox["x"] + bbox["w"])), int(round(bbox["y"] + bbox["h"]))
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None  # off screen
    return shot[y0:y1, x0:x1]


class VisualHealer:
    name = "visual"

    def __init__(self, accept: float = 0.6, margin: float = 0.06, weight: float = 0.5):
        self.accept = accept
        self.margin = margin
        self.weight = weight  # share of the fused score that comes from appearance

    def heal(self, ctx: HealContext) -> HealOutcome:
        t0 = time.perf_counter()
        if ctx.baseline_crop is None:
            return HealOutcome(self.name, False, reason="no recorded image for this step")
        template = decode_png(ctx.baseline_crop)
        shot = decode_png(ctx.screenshot)
        fused = []
        for cand, dom in zip(ctx.candidates, ctx.dom_scores):
            region = region_of(shot, cand["bbox"])
            vis = appearance_sim(template, region) if region is not None else 0.0
            fused.append(self.weight * vis + (1 - self.weight) * dom)
        out = pick(self.name, ctx, fused, self.accept, self.margin)
        out.elapsed_ms = (time.perf_counter() - t0) * 1000
        return out
