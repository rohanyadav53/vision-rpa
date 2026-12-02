"""`python -m vrpa review ...`: inspect and approve heals like a code diff."""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from typing import List, Optional

from .store import HealRecord, LocatorStore


def _fmt(h: HealRecord) -> str:
    when = dt.datetime.fromtimestamp(h.created_at).strftime("%Y-%m-%d %H:%M")
    verified = {True: "passed", False: "FAILED", None: "not checked"}[h.verified]
    lines = [
        f"#{h.id}  {h.key}  [{h.status}]  tier={h.tier}  score={h.score:.2f}  margin={h.margin:.2f}  "
        f"outcome check {verified}  ({when})",
        f"  - {h.old_selector}",
        f"  + {h.new_selector or '(no unique selector found)'}",
    ]
    reason = h.evidence.get("broken_reason")
    if reason:
        lines.append(f"    why: {reason}")
    for a in h.evidence.get("attempts", []):
        verdict = "accepted" if a["accepted"] else "declined"
        detail = "" if a["reason"] == "accepted" else f" ({a['reason']})"
        lines.append(f"    {a['tier']:>6}: {verdict}{detail}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="vrpa", description="Review healed locators.")
    parser.add_argument("--db", default=".vrpa/locators.db", help="locator store (default: .vrpa/locators.db)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    review = sub.add_parser("review", help="list, approve or reject heals")
    review.add_argument("action", nargs="?", default="list", choices=["list", "all", "approve", "reject"])
    review.add_argument("ids", nargs="*", type=int)
    sub.add_parser("locators", help="show recorded locators")
    args = parser.parse_args(argv)

    store = LocatorStore(args.db)
    if args.cmd == "locators":
        for key in store.keys():
            rec = store.get(key)
            changed = "" if rec.active_selector == rec.original_selector else f"  (was {rec.original_selector})"
            print(f"{key:<22} {rec.active_selector}{changed}")
        return 0

    if args.action in ("list", "all"):
        heals = store.heals(status=None if args.action == "all" else "pending")
        if not heals:
            print("No heals waiting for review." if args.action == "list" else "No heals recorded.")
        for h in heals:
            print(_fmt(h))
            print()
        return 0

    if not args.ids:
        print(f"usage: vrpa review {args.action} ID [ID ...]", file=sys.stderr)
        return 2
    for heal_id in args.ids:
        try:
            if args.action == "approve":
                store.approve(heal_id)
            else:
                store.reject(heal_id)
        except (KeyError, ValueError) as e:
            print(f"#{heal_id}: {e}", file=sys.stderr)
            return 1
        print(f"#{heal_id} {args.action}d")
    return 0
