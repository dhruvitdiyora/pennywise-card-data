"""Build dist/<country>.json from the upstream dataset, our overrides and our own cards.

Pipeline for India (the only market so far):

  upstream YAML (credit_cards_india @ pinned commit)  -> convert_card()
  data/in/overrides/<id>.yaml                          -> deep-merged on top
  data/in/cards/<issuer>/<id>.yaml                     -> cards upstream lacks
  schema/card.schema.json + cross-checks               -> validate()
  dist/in.json, dist/in.min.json, dist/report.md

Usage: python scripts/build.py [--upstream PATH] [--check]
  --upstream  use an existing checkout instead of cloning the pinned commit
  --check     validate and fail if dist/ is out of date, without writing
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "upstream.lock.json"
CACHE = ROOT / ".cache" / "upstream"

CATEGORIES = {
    "online", "dining", "groceries", "travel", "fuel", "utilities", "entertainment",
    "international", "insurance", "rent", "education", "government", "wallet-loads",
    "emi", "jewellery", "cash-advance", "gift-cards", "other",
}
CATEGORY_ALIASES = {"insurance-premiums": "insurance"}
NETWORKS = {"visa", "mastercard", "rupay", "amex", "diners", "discover", "jcb", "unionpay"}
CYCLE_TO_PERIOD = {
    "monthly": "CALENDAR_MONTH",
    "statement": "STATEMENT_CYCLE",
    "quarterly": "CALENDAR_QUARTER",
    "annual": "CARD_YEAR",
}
UNIT = {"cashback": "CASHBACK", "points": "POINTS", "miles": "MILES"}


# --------------------------------------------------------------------------- helpers

def slug(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", str(text).lower())).strip("-") or "tier"


def iso(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()[:10]
    return str(value)


def number(value) -> float | None:
    """Upstream writes caps as numbers or as the string 'unlimited'."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def categories(values) -> list[str]:
    out = []
    for v in values or []:
        v = CATEGORY_ALIASES.get(v, v)
        if v in CATEGORIES and v not in out:
            out.append(v)
    return out


def current(records: list[dict] | None) -> dict | None:
    """The record still in force: open-ended, latest effective_from."""
    records = [r for r in records or [] if isinstance(r, dict)]
    if not records:
        return None
    open_ = [r for r in records if not r.get("effective_until")] or records
    return max(open_, key=lambda r: iso(r.get("effective_from")) or "")


def humanize(category: str) -> str:
    return category.replace("-", " ").strip().capitalize()


def drop_none(obj):
    if isinstance(obj, dict):
        # An empty `match` is meaningful (matches everything), so keep it.
        return {k: drop_none(v) for k, v in obj.items() if v is not None and v != [] and (v != {} or k == "match")}
    if isinstance(obj, list):
        return [drop_none(v) for v in obj]
    return obj


# --------------------------------------------------------------------------- upstream

def upstream_checkout(path: str | None) -> tuple[Path, str]:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if path:
        repo = Path(path)
    else:
        repo = CACHE
        if not (repo / ".git").exists():
            repo.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "clone", "-q", lock["repo"], str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "fetch", "-q", "origin", lock["commit"]], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "advice.detachedHead=false", "checkout", "-q", lock["commit"]], check=True)
    commit = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(repo), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    if not path and commit != lock["commit"]:
        sys.exit(f"upstream checkout is at {commit}, lock says {lock['commit']}")
    return repo, commit


def convert_tier(a: dict, base_per: float, used_ids: set[str], buckets: list[dict]) -> tuple[dict | None, str | None]:
    """One upstream `accelerated` entry -> one tier, or (None, reason) when it can't be matched."""
    raw = a.get("category") or "bonus"
    tier_id = slug(raw)
    while tier_id in used_ids or tier_id == "base":
        tier_id += "-x"
    used_ids.add(tier_id)

    channel = a.get("channel") if isinstance(a.get("channel"), dict) else {}
    match = {
        "categories": categories(a.get("canonical_categories")),
        "merchants": sorted({m.lower() for m in (a.get("merchants") or channel.get("merchants") or [])}),
        "mcc": [str(m) for m in a.get("mcc_list") or [] if re.fullmatch(r"\d{4}", str(m))],
    }
    channels = []
    if channel.get("class") == "online-any":
        channels.append("ONLINE")
    if "upi" in raw.lower():
        channels.append("UPI")
    if channels:
        match["channels"] = channels
    match = {k: v for k, v in match.items() if v}
    if not match:
        return None, f"'{raw}' has no category, merchant, MCC or channel to match on"

    units = number(a.get("effective_rate"))
    if units is None:
        units = (number(a.get("multiplier")) or 1) * 1.0
    per = number(a.get("effective_per_inr")) or base_per

    tier = {"id": tier_id, "label": humanize(raw), "earn": {"units": units, "perAmount": per}, "match": match}

    cap = number(a.get("cap_per_cycle"))
    period = CYCLE_TO_PERIOD.get(a.get("cycle"))
    if cap is not None and period:
        bucket = {
            "id": f"{tier_id}-cap",
            "label": f"{humanize(raw)} cap",
            "limit": cap,
            "unit": "SPEND" if a.get("cap_unit") == "spend-inr" else "REWARD",
            "period": period,
        }
        buckets.append(bucket)
        tier["capBuckets"] = [bucket["id"]]
    if a.get("slabs"):
        tier["slabs"] = [
            {"uptoSpend": number(s.get("upto_spend_inr")), "percent": number(s.get("rate_pct")) or 0, "maxValue": number(s.get("max_value_inr"))}
            for s in a["slabs"]
        ]
        tier["slabPeriod"] = period or "STATEMENT_CYCLE"
    if a.get("notes"):
        tier["notes"] = " ".join(str(a["notes"]).split())
    return tier, None


def convert_card(d: dict, rel_path: str, commit: str) -> dict:
    fees = current(d.get("fees")) or {}
    reward = current(d.get("rewards")) or {}
    benefits = current(d.get("benefits")) or {}
    base = reward.get("base") or {}
    unit = UNIT.get(reward.get("currency"), "POINTS")
    base_per = number(base.get("per_inr")) or 100

    buckets: list[dict] = []
    tiers: list[dict] = []
    notes: list[str] = []
    used: set[str] = set()
    for a in reward.get("accelerated") or []:
        tier, why = convert_tier(a, base_per, used, buckets)
        if tier:
            tiers.append(tier)
        else:
            text = " ".join(str(a.get("notes") or "").split())
            notes.append(f"Not modelled: {why}." + (f" {text}" if text else ""))

    # First match wins, so try the most specific tiers first: merchant/MCC lists,
    # then tiers covering fewer categories (a 1-category utilities tier must beat a
    # 4-category online tier that also lists utilities).
    tiers.sort(key=lambda t: (0 if t["match"].get("merchants") or t["match"].get("mcc") else 1,
                              len(t["match"].get("categories", [])) or 99))

    base_tier = {"id": "base", "label": "Everything else", "earn": {"units": number(base.get("rate")) or 0, "perAmount": base_per}, "match": {}}
    if base.get("applies_to_categories"):
        base_tier["match"] = {"categories": categories(base["applies_to_categories"])}
    base_cap = number(base.get("cap_per_cycle"))
    if base_cap is not None and CYCLE_TO_PERIOD.get(base.get("cycle")):
        buckets.append({"id": "base-cap", "label": "Base cap", "limit": base_cap,
                        "unit": "SPEND" if base.get("cap_unit") == "spend-inr" else "REWARD",
                        "period": CYCLE_TO_PERIOD[base["cycle"]]})
        base_tier["capBuckets"] = ["base-cap"]
    tiers.append(base_tier)

    total = reward.get("reward_cap") if isinstance(reward.get("reward_cap"), dict) else None
    if total and number(total.get("max_units")) is not None and CYCLE_TO_PERIOD.get(total.get("cycle")):
        buckets.append({"id": "total", "label": "Overall cap", "limit": number(total["max_units"]),
                        "unit": "SPEND" if total.get("cap_unit") == "spend-inr" else "REWARD",
                        "period": CYCLE_TO_PERIOD[total["cycle"]]})
        for t in tiers:
            t.setdefault("capBuckets", []).append("total")

    for rule in reward.get("capping_rules") or []:
        notes.append(" ".join(str(rule).split()))
    if isinstance(reward.get("notes"), str):
        notes.append(" ".join(reward["notes"].split()))

    goals = []
    waiver = fees.get("fee_waiver")
    if isinstance(waiver, dict) and number(waiver.get("spend_inr")):
        goals.append({"id": "fee-waiver", "kind": "FEE_WAIVER", "target": number(waiver["spend_inr"]),
                      "period": CYCLE_TO_PERIOD.get(waiver.get("cycle"), "CARD_YEAR"),
                      "benefit": "Annual fee waived", "value": number(fees.get("annual_fee_inr")), "repeatable": True})
    for i, m in enumerate(benefits.get("milestones") or []):
        if not isinstance(m, dict) or not number(m.get("spend_inr")):
            continue
        period = CYCLE_TO_PERIOD.get(m.get("cycle"), "CARD_YEAR")
        if m.get("trigger_window") == "first-year":
            period = "FIRST_CARD_YEAR"
        goals.append({"id": f"milestone-{i + 1}", "kind": "MILESTONE", "target": number(m["spend_inr"]), "period": period,
                      "benefit": " ".join(str(m.get("benefit") or "").split()) or None,
                      "value": number(m.get("value_inr")), "repeatable": bool(m.get("is_repeatable", True))})

    network = d.get("network")
    networks = [n for n in (network if isinstance(network, list) else [network]) if n in NETWORKS]
    src = reward.get("source") or {}
    meta = d.get("metadata") or {}
    exclusions = {
        "categories": categories(reward.get("exclusions")),
        "mcc": [str(m) for m in reward.get("mcc_exclusions") or [] if re.fullmatch(r"\d{4}", str(m))],
    }
    url = src.get("url") or (d.get("application") or {}).get("apply_url") or ""
    return drop_none({
        "id": d["id"],
        "country": "IN",
        "name": d["name"],
        "issuer": d["issuer"],
        "networks": networks,
        "status": d.get("status") or "active",
        "tier": d.get("tier"),
        "coBrand": (d.get("co_brand") or {}).get("partner"),
        "currency": "INR",
        "fees": {"joining": number(fees.get("joining_fee_inr")), "annual": number(fees.get("annual_fee_inr")),
                 "forexMarkupPct": number(fees.get("forex_markup_pct")), "taxApplicable": fees.get("gst_applicable")},
        "reward": {
            "unit": unit,
            "unitName": reward.get("currency_name"),
            "unitValue": number(base.get("unit_value_inr")) or (1.0 if unit == "CASHBACK" else 0.0),
            "unitValueRealized": number(base.get("unit_value_inr_realized")),
            "rounding": "EXACT" if unit == "CASHBACK" else "FLOOR_PER_BLOCK",
            "tiers": tiers,
            "capBuckets": buckets,
            "exclusions": exclusions,
            "notes": notes,
        },
        "spendGoals": goals,
        "validFrom": iso(reward.get("effective_from")),
        "source": {"url": url, "retrievedOn": iso(src.get("retrieved_on")), "type": src.get("type")},
        "verifiedOn": iso(meta.get("last_verified_on")) or iso(src.get("retrieved_on")) or "1970-01-01",
        "confidence": src.get("confidence") if src.get("confidence") in ("high", "medium", "low") else "medium",
        "needsReview": bool(notes),
        "origin": {"dataset": "DrftingWood/credit_cards_india", "path": rel_path, "commit": commit},
    })


# --------------------------------------------------------------------------- overrides

def merge(base, patch):
    """Deep merge. Lists of objects with `id` merge by id; `_delete: true` removes an item;
    new items go before the `base` tier so the fallback stays last. `_replace: true` on a
    dict replaces instead of merging."""
    if isinstance(patch, dict) and patch.get("_replace"):
        return {k: v for k, v in patch.items() if k != "_replace"}
    if isinstance(base, dict) and isinstance(patch, dict):
        out = dict(base)
        for k, v in patch.items():
            out[k] = merge(base[k], v) if k in base else strip_markers(v)
        return out
    if isinstance(base, list) and isinstance(patch, list) and all(isinstance(x, dict) and "id" in x for x in patch):
        out = [dict(x) for x in base]
        for item in patch:
            idx = next((i for i, x in enumerate(out) if isinstance(x, dict) and x.get("id") == item["id"]), None)
            if item.get("_delete"):
                if idx is not None:
                    out.pop(idx)
            elif idx is not None:
                out[idx] = merge(out[idx], item)
            else:
                at = next((i for i, x in enumerate(out) if isinstance(x, dict) and x.get("id") == "base"), len(out))
                out.insert(at, strip_markers(item))
        return out
    return strip_markers(patch)


def strip_markers(v):
    if isinstance(v, dict):
        return {k: strip_markers(x) for k, x in v.items() if k not in ("_replace", "_delete")}
    if isinstance(v, list):
        return [strip_markers(x) for x in v]
    return v


DATED = ("fees", "reward", "spendGoals")


def expand_changes(card: dict, changes: list[dict]) -> list[dict]:
    """Turns each change's `patch` into the full terms from that date on, so apps never merge.

    A change holds only the blocks it touches; blocks it leaves out carry on as they were."""
    state = {k: card[k] for k in DATED if k in card}
    out = []
    for change in sorted(changes, key=lambda c: str(c.get("effectiveFrom"))):
        patch = change.get("patch") or {}
        unknown = set(patch) - set(DATED)
        if unknown:
            sys.exit(f"{card['id']}: a change can only patch {', '.join(DATED)}, not {', '.join(sorted(unknown))}")
        state = merge(state, patch)
        out.append({**{k: v for k, v in change.items() if k != "patch"}, **{k: state[k] for k in DATED if k in patch}})
    return out


def load_yaml(path: Path):
    with path.open(encoding="utf-8") as fh:
        return json.loads(json.dumps(yaml.safe_load(fh), default=iso))


# --------------------------------------------------------------------------- validate

def check_rules(cid: str, reward: dict) -> list[str]:
    """Ids inside one reward block must point at each other."""
    errors = []
    bucket_ids = {b["id"] for b in reward.get("capBuckets", [])}
    tier_ids = [t["id"] for t in reward.get("tiers", [])]
    for b in reward.get("capBuckets", []):
        for t in b.get("limitFromTiers", []):
            if t not in tier_ids:
                errors.append(f"{cid}: cap bucket {b['id']} takes its limit from unknown tier {t}")
    if len(tier_ids) != len(set(tier_ids)):
        errors.append(f"{cid}: duplicate tier id")
    for t in reward.get("tiers", []):
        for b in t.get("capBuckets", []):
            if b not in bucket_ids:
                errors.append(f"{cid}: tier {t['id']} uses unknown cap bucket {b}")
    return errors


def check_changes(card: dict) -> list[str]:
    errors, seen = [], set()
    for change in card.get("changes", []):
        cid = f"{card.get('id', '?')} from {change.get('effectiveFrom')}"
        errors += check_date(cid, change.get("effectiveFrom"))
        if change.get("effectiveFrom") in seen:
            errors.append(f"{cid}: two changes on one date, combine them")
        seen.add(change.get("effectiveFrom"))
        errors += check_rules(cid, change.get("reward", {}))
    if card.get("status") == "upcoming" and not card.get("launchDate"):
        errors.append(f"{card.get('id', '?')}: an upcoming card needs a launchDate (keep it in leads.yaml until one is known)")
    return errors


def check_date(where: str, value) -> list[str]:
    try:
        dt.date.fromisoformat(str(value))
        return []
    except ValueError:
        return [f"{where}: {value!r} is not a yyyy-mm-dd date"]


def check_leads(leads: list[dict]) -> list[str]:
    """data/<country>/leads.yaml: reported but not confirmed, so never built into dist/."""
    errors = []
    for i, lead in enumerate(leads or []):
        where = f"leads.yaml #{i + 1} ({lead.get('card', '?')})"
        errors += [f"{where}: missing {k}" for k in ("card", "report", "seenAt", "seenOn") if not lead.get(k)]
        errors += check_date(where, lead.get("seenOn"))
        if lead.get("effectiveFrom"):
            errors += check_date(where, lead["effectiveFrom"])
    return errors


def validate(cards: list[dict]) -> list[str]:
    schema = json.loads((ROOT / "schema" / "card.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors, seen = [], set()
    for c in cards:
        cid = c.get("id", "?")
        for e in validator.iter_errors(c):
            errors.append(f"{cid}: {'/'.join(map(str, e.path))}: {e.message}")
        if cid in seen:
            errors.append(f"{cid}: duplicate card id")
        seen.add(cid)
        errors += check_rules(cid, c.get("reward", {}))
        errors += check_changes(c)
    return errors


# --------------------------------------------------------------------------- main

def build(upstream: str | None) -> tuple[dict, list[str]]:
    repo, commit = upstream_checkout(upstream)
    cards: dict[str, dict] = {}
    for f in sorted((repo / "data" / "cards").glob("*/*.yaml")):
        d = load_yaml(f)
        cards[d["id"]] = convert_card(d, f.relative_to(repo).as_posix(), commit)

    for f in sorted((ROOT / "data" / "in" / "cards").glob("*/*.yaml")):
        d = load_yaml(f)
        if d["id"] in cards:
            sys.exit(f"{f}: {d['id']} exists upstream, use an override instead")
        if d.get("changes"):
            d["changes"] = expand_changes(d, d["changes"])
        d.setdefault("origin", {"dataset": "pennywise-card-data", "path": f.relative_to(ROOT).as_posix()})
        cards[d["id"]] = d

    for f in sorted((ROOT / "data" / "in" / "overrides").glob("*.yaml")):
        patch = load_yaml(f)
        cid = patch.pop("id", f.stem)
        if cid not in cards:
            sys.exit(f"{f}: no card {cid} to override")
        changes = patch.pop("changes", None)
        merged = merge(cards[cid], patch)
        if changes:
            merged["changes"] = expand_changes(merged, changes)
        merged.setdefault("origin", {})["overridden"] = True
        cards[cid] = merged

    issuers = []
    for f in sorted((repo / "data" / "issuers").glob("*.yaml")):
        i = load_yaml(f)
        issuers.append(drop_none({"id": i["id"], "name": i.get("name"), "shortName": i.get("short_name"),
                                  "brandColor": i.get("brand_color"), "website": i.get("website")}))
    extra = ROOT / "data" / "in" / "issuers.yaml"
    if extra.exists():
        for i in load_yaml(extra) or []:
            existing = next((x for x in issuers if x["id"] == i["id"]), None)
            issuers.remove(existing) if existing else None
            issuers.append(merge(existing or {}, i))

    out = sorted(cards.values(), key=lambda c: (c["issuer"], c["name"]))
    errors = validate(out)
    leads = ROOT / "data" / "in" / "leads.yaml"
    if leads.exists():
        errors += check_leads(load_yaml(leads))
    known = {i["id"] for i in issuers}
    errors += [f"{c['id']}: unknown issuer {c['issuer']}" for c in out if c["issuer"] not in known]
    dataset = {
        "schemaVersion": 1,
        "country": "IN",
        "currency": "INR",
        # The newest check of any card. Not the build date: the output must not depend on the day.
        "updatedOn": max(c["verifiedOn"] for c in out),
        "upstream": {"repo": "https://github.com/DrftingWood/credit_cards_india", "commit": commit, "license": "MIT"},
        "issuers": sorted(issuers, key=lambda i: i["id"]),
        "cards": out,
    }
    return dataset, errors


def report(ds: dict) -> str:
    cards = ds["cards"]
    review = [c for c in cards if c.get("needsReview")]
    capped = [c for c in cards if c["reward"].get("capBuckets")]
    goals = [c for c in cards if c.get("spendGoals")]
    lines = [
        "# Build report (India)", "",
        f"- Cards: **{len(cards)}** from {len(ds['issuers'])} issuers "
        f"(upstream commit `{ds['upstream']['commit'][:8]}`)",
        f"- With at least one machine-readable cap: {len(capped)}",
        f"- With spend goals (fee waiver / milestones): {len(goals)}",
        f"- Overridden or hand-authored here: {sum(1 for c in cards if c.get('origin', {}).get('overridden') or c.get('origin', {}).get('dataset') == 'pennywise-card-data')}",
        f"- Need review (terms only in free-text notes): {len(review)}", "",
        "## Dated changes", "",
    ]
    lines += [f"- {ch['effectiveFrom']} `{c['id']}`: {ch['summary']}" for ch, c in sorted(
        ((ch, c) for c in cards for ch in c.get("changes", [])), key=lambda x: (x[0]["effectiveFrom"], x[1]["id"]))]
    lines += ["", "## Needs review", ""]
    lines += [f"- `{c['id']}` {c['name']}" for c in review]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--upstream")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    ds, errors = build(args.upstream)
    if errors:
        print("\n".join(errors[:200]), file=sys.stderr)
        sys.exit(f"{len(errors)} validation error(s)")
    files = {
        ROOT / "dist" / "in.json": json.dumps(ds, ensure_ascii=False, indent=2) + "\n",
        ROOT / "dist" / "in.min.json": json.dumps(ds, ensure_ascii=False, separators=(",", ":")),
        ROOT / "dist" / "report.md": report(ds),
    }
    if args.check:
        stale = [p.name for p, text in files.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
        if stale:
            sys.exit(f"dist/ is out of date ({', '.join(stale)}): run python scripts/build.py")
        print(f"ok: {len(ds['cards'])} cards")
        return
    for p, text in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(ds['cards'])} cards")


if __name__ == "__main__":
    main()
