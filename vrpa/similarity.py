"""Fingerprint similarity: how alike two element snapshots are, from 0 to 1.

Only features the recorded (old) element had count toward the score, so a
button that never had a test id is not penalised for still not having one.
"""
from __future__ import annotations

import difflib
import math
import re
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

Fingerprint = Mapping[str, Any]

_TOKEN = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*")


def tokens(s: str) -> List[str]:
    return _TOKEN.findall((s or "").lower())


def text_sim(a: str, b: str) -> float:
    a = (a or "").strip().lower()
    b = (b or "").strip().lower()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ta, tb = set(tokens(a)), set(tokens(b))
    jac = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    return max(jac, 0.9 * difflib.SequenceMatcher(None, a, b).ratio())


def _token_weight(tok: str) -> float:
    # Identifier-like tokens ("tck-1042", "3f") say far more than "open" or "view".
    return 3.0 if any(c.isdigit() for c in tok) else 1.0


def context_sim(a: str, b: str) -> float:
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta or not tb:
        return 0.0
    inter = sum(_token_weight(t) for t in ta & tb)
    union = sum(_token_weight(t) for t in ta | tb)
    return inter / union


def set_sim(a, b, weight: Optional[Callable[[str], float]] = None) -> float:
    """Jaccard similarity; with `weight`, rare classes count more than ones every element has."""
    sa, sb = set(a or []), set(b or [])
    if not sa or not sb:
        return 0.0
    w = weight or (lambda _: 1.0)
    return sum(w(c) for c in sa & sb) / sum(w(c) for c in sa | sb)


def class_rarity(candidates) -> Callable[[str], float]:
    """IDF-style class weights from the elements on the current page."""
    n = len(candidates)
    df: Dict[str, int] = {}
    for fp in candidates:
        for c in set(fp.get("classes") or []):
            df[c] = df.get(c, 0) + 1
    return lambda c: math.log(1 + n / (1 + df.get(c, 0)))


def seq_sim(a, b) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, list(a), list(b)).ratio()


def exact(a, b) -> float:
    return 1.0 if a and a == b else 0.0


def position_sim(a: Fingerprint, b: Fingerprint) -> float:
    ba, bb = a.get("bbox"), b.get("bbox")
    if not ba or not bb:
        return 0.0
    ax, ay = ba["x"] + ba["w"] / 2, ba["y"] + ba["h"] / 2
    bx, by = bb["x"] + bb["w"] / 2, bb["y"] + bb["h"] / 2
    return math.exp(-math.hypot(ax - bx, ay - by) / 250.0)


def size_sim(a: Fingerprint, b: Fingerprint) -> float:
    ba, bb = a.get("bbox"), b.get("bbox")
    if not ba or not bb:
        return 0.0
    aa, ab = max(ba["w"] * ba["h"], 1.0), max(bb["w"] * bb["h"], 1.0)
    return math.sqrt(min(aa, ab) / max(aa, ab))


# (feature, weight, comparator). Comparators get the field values, except the
# geometric ones, which get whole fingerprints.
FEATURES: List[Tuple[str, float, Callable[[Any, Any], float]]] = [
    ("testid", 3.0, exact),
    ("id", 1.5, exact),
    ("name", 2.0, exact),
    ("tag", 1.0, exact),
    ("role", 1.5, exact),
    ("type", 0.75, exact),
    ("acc_name", 2.0, text_sim),
    ("text", 1.5, text_sim),
    ("label", 1.5, text_sim),
    ("aria_label", 1.0, text_sim),
    ("placeholder", 1.0, text_sim),
    ("title", 0.5, text_sim),
    ("href", 2.0, text_sim),  # a link's destination is as telling as a field's name
    ("classes", 1.0, set_sim),
    ("context", 2.0, context_sim),
    ("ancestry", 0.5, seq_sim),
]
GEOMETRY: List[Tuple[str, float, Callable[[Fingerprint, Fingerprint], float]]] = [
    ("position", 1.0, position_sim),
    ("size", 0.5, size_sim),
]
KIND_MISMATCH_FACTOR = 0.25


def score(old: Fingerprint, new: Fingerprint,
          class_weight: Optional[Callable[[str], float]] = None) -> Tuple[float, Dict[str, float]]:
    """Weighted similarity of `new` to the recorded `old` element, plus a per-feature breakdown.

    `class_weight` (see class_rarity) makes rare classes count more than common ones.
    """
    total = 0.0
    got = 0.0
    parts: Dict[str, float] = {}
    for name, w, fn in FEATURES:
        if not old.get(name):
            continue
        if name == "classes":
            s = set_sim(old.get(name), new.get(name), class_weight)
        else:
            s = fn(old.get(name), new.get(name))
        parts[name] = round(s, 3)
        total += w
        got += w * s
    for name, w, fn in GEOMETRY:
        if old.get("bbox") and new.get("bbox"):
            s = fn(old, new)
            parts[name] = round(s, 3)
            total += w
            got += w * s
    result = got / total if total else 0.0
    if old.get("kind") and new.get("kind") and old["kind"] != new["kind"]:
        result *= KIND_MISMATCH_FACTOR
        parts["kind_mismatch"] = KIND_MISMATCH_FACTOR
    return result, parts
