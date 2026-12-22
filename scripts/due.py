"""What to check next: open leads, dated changes near today, and the cards checked longest ago.

Usage: python scripts/due.py [--cards N] [--today yyyy-mm-dd]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess

from build import LOCK, ROOT, load_yaml


def due(cards: list[dict], today: dt.date, count: int) -> tuple[list[tuple[str, str, str]], list[dict]]:
    """Changes from 30 days back to 90 ahead, and the [count] cards to re-check first."""
    near = [(ch["effectiveFrom"], c["id"], ch["summary"]) for c in cards for ch in c.get("changes", [])
            if -30 <= (dt.date.fromisoformat(ch["effectiveFrom"]) - today).days <= 90]
    # Oldest check first; on the same day, cards with unmodelled terms, then the less certain ones.
    order = {"low": 0, "medium": 1, "high": 2}
    oldest = sorted((c for c in cards if c["status"] != "discontinued"),
                    key=lambda c: (c["verifiedOn"], not c.get("needsReview"), order[c["confidence"]], c["id"]))
    return sorted(near), oldest[:count]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", type=int, default=15)
    ap.add_argument("--today", type=dt.date.fromisoformat, default=dt.date.today())
    args = ap.parse_args()
    cards = json.loads((ROOT / "dist" / "in.json").read_text(encoding="utf-8"))["cards"]
    near, oldest = due(cards, args.today, args.cards)

    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    head = subprocess.run(["git", "ls-remote", lock["repo"], "HEAD"], capture_output=True, text=True, timeout=60)
    latest = head.stdout.split()[0] if head.returncode == 0 and head.stdout else None
    print("upstream:", "could not be reached" if not latest else "up to date" if latest == lock["commit"]
          else f"new commits, pinned {lock['commit'][:8]}, latest {latest[:8]}")

    leads = load_yaml(ROOT / "data" / "in" / "leads.yaml") or []
    print(f"\nopen leads ({len(leads)}):")
    for lead in sorted(leads, key=lambda x: x.get("effectiveFrom") or "9999"):
        print(f"- {lead.get('effectiveFrom') or 'no date'} {lead['card']}: {lead['report']} <{lead['seenAt']}>")
    print("\ndated changes near today:")
    for date, cid, summary in near:
        print(f"- {date} {cid}: {summary}")
    print("\ncheck these cards next:")
    for c in oldest:
        flag = ", needs review" if c.get("needsReview") else ""
        print(f"- {c['id']} (checked {c['verifiedOn']}, {c['confidence']}{flag}) {c['source']['url']}")


if __name__ == "__main__":
    main()
