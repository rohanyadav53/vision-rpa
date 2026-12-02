"""Shared types for the healing tiers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

import cv2
import numpy as np

from ..agent import Fingerprint, PageAgent
from ..similarity import class_rarity
from ..similarity import score as similarity

# Which element kinds each action can work on.
ACTION_KINDS = {
    "fill": ("text",),
    "select": ("select",),
    "check": ("toggle",),
    "click": None,  # anything clickable
    "press": None,
}


@dataclass
class HealContext:
    """Everything a healer may look at. Expensive pieces are computed once, on demand."""

    agent: PageAgent
    key: str
    action: str
    intent: Optional[str]
    baseline: Optional[Fingerprint]
    baseline_crop: Optional[bytes]
    _candidates: Optional[List[Fingerprint]] = None
    _dom_scores: Optional[List[float]] = None
    _screenshot: Optional[bytes] = None
    _class_weight: Optional[Callable[[str], float]] = None

    @property
    def candidates(self) -> List[Fingerprint]:
        if self._candidates is None:
            self._candidates = self.agent.collect(ACTION_KINDS.get(self.action))
        return self._candidates

    def score(self, fp: Fingerprint) -> float:
        """DOM similarity of an element to the recording, weighting classes by rarity on this page."""
        if self.baseline is None:
            return 0.0
        if self._class_weight is None:
            self._class_weight = class_rarity(self.candidates)
        return similarity(self.baseline, fp, self._class_weight)[0]

    @property
    def dom_scores(self) -> List[float]:
        """DOM similarity of every candidate to the recorded element (all 0 without a baseline)."""
        if self._dom_scores is None:
            self._dom_scores = [self.score(c) for c in self.candidates]
        return self._dom_scores

    @property
    def screenshot(self) -> bytes:
        if self._screenshot is None:
            self._screenshot = self.agent.screenshot()
        return self._screenshot

    def ranked(self, scores: List[float]) -> List[int]:
        return sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)


@dataclass
class HealOutcome:
    tier: str
    accepted: bool
    index: Optional[int] = None
    score: float = 0.0
    margin: float = 0.0
    reason: str = ""
    top: List[Dict[str, Any]] = field(default_factory=list)
    elapsed_ms: float = 0.0
    cost_usd: float = 0.0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "tier": self.tier, "accepted": self.accepted, "index": self.index,
            "score": round(self.score, 3), "margin": round(self.margin, 3), "reason": self.reason,
            "top": self.top, "elapsed_ms": round(self.elapsed_ms, 1), "cost_usd": round(self.cost_usd, 5),
        }


def describe(fp: Fingerprint) -> str:
    name = fp.get("acc_name") or fp.get("text") or fp.get("label") or ""
    return f"<{fp.get('tag')}> {fp.get('role') or ''} {name!r}".strip()


def pick(tier: str, ctx: HealContext, scores: List[float], accept: float, min_margin: float,
         floor: Optional[float] = None, strong_margin: Optional[float] = None) -> HealOutcome:
    """Accept the best candidate only if it is good enough and clearly ahead of the runner-up.

    With `floor` and `strong_margin`, a lower score is also accepted when the
    runner-up is far behind (a heavily changed page where one element still
    stands out).
    """
    order = ctx.ranked(scores)
    top = [{"index": i, "score": round(scores[i], 3), "element": describe(ctx.candidates[i])} for i in order[:3]]
    if not order:
        return HealOutcome(tier, False, reason="no candidates of a suitable kind on the page", top=top)
    best = order[0]
    runner_up = scores[order[1]] if len(order) > 1 else 0.0
    margin = scores[best] - runner_up
    out = HealOutcome(tier, False, index=best, score=scores[best], margin=margin, top=top)
    standout = floor is not None and strong_margin is not None and scores[best] >= floor and margin >= strong_margin
    if scores[best] >= accept and margin >= min_margin:
        out.accepted, out.reason = True, "accepted"
    elif standout:
        out.accepted, out.reason = True, f"accepted: lower score but {margin:.2f} ahead of the runner-up"
    elif scores[best] < accept:
        out.reason = f"best score {scores[best]:.2f} is below {accept:.2f}"
    else:
        out.reason = f"ambiguous: runner-up is only {margin:.2f} behind"
    return out


def decode_png(data: bytes, gray: bool = True) -> np.ndarray:
    flag = cv2.IMREAD_GRAYSCALE if gray else cv2.IMREAD_COLOR
    img = cv2.imdecode(np.frombuffer(data, np.uint8), flag)
    if img is None:
        raise ValueError("could not decode image")
    return img


def encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("could not encode image")
    return buf.tobytes()
