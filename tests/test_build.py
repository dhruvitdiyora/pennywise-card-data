import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build  # noqa: E402

UPSTREAM_CARD = {
    "id": "demo-cashback",
    "name": "Demo Cashback Card",
    "issuer": "demo",
    "network": "visa",
    "status": "active",
    "tier": "entry",
    "co_brand": None,
    "fees": [{"effective_from": "2024-01-01", "effective_until": None, "joining_fee_inr": 500, "annual_fee_inr": 500,
              "fee_waiver": {"spend_inr": 200000, "cycle": "annual"}, "forex_markup_pct": 3.5, "gst_applicable": True}],
    "rewards": [
        {"effective_from": "2020-01-01", "effective_until": "2023-12-31", "currency": "cashback",
         "base": {"rate": 9, "per_inr": 100, "unit_value_inr": 1}},
        {"effective_from": "2024-01-01", "effective_until": None, "currency": "cashback", "currency_name": "Cashback",
         "base": {"rate": 1, "per_inr": 100, "unit_value_inr": 1.0},
         "accelerated": [
             {"category": "online-spends", "canonical_categories": ["online", "utilities"], "effective_rate": 5,
              "cap_per_cycle": 1500, "cap_unit": "cashback-inr", "cycle": "statement"},
             {"category": "utility-bills", "canonical_categories": ["utilities"], "effective_rate": 2,
              "cap_per_cycle": "unlimited", "cap_unit": "cashback-inr", "cycle": "monthly"},
             {"category": "birthday-boost", "effective_rate": 10},
         ],
         "reward_cap": {"max_units": 3000, "cap_unit": "cashback-inr", "cycle": "monthly"},
         "exclusions": ["fuel", "insurance-premiums", "not-a-category"],
         "mcc_exclusions": ["6513"],
         "source": {"url": "https://example.com/card", "retrieved_on": "2026-01-01", "confidence": "high"}},
    ],
    "benefits": [{"effective_from": "2024-01-01", "effective_until": None,
                  "milestones": [{"spend_inr": 100000, "cycle": "annual", "trigger_window": "first-year",
                                  "benefit": "Voucher", "value_inr": 500, "is_repeatable": False}]}],
    "metadata": {"last_verified_on": "2026-01-02"},
}


def card():
    return build.convert_card(UPSTREAM_CARD, "data/cards/demo/demo.yaml", "abc123")


def test_uses_record_in_force():
    assert card()["reward"]["tiers"][-1]["earn"] == {"units": 1, "perAmount": 100}


def test_specific_tiers_first_and_base_last():
    ids = [t["id"] for t in card()["reward"]["tiers"]]
    assert ids == ["utility-bills", "online-spends", "base"]


def test_unmatchable_tier_becomes_note_and_flags_review():
    c = card()
    assert any("birthday-boost" in n for n in c["reward"]["notes"])
    assert c["needsReview"] is True


def test_caps_become_buckets_and_unlimited_is_dropped():
    buckets = {b["id"]: b for b in card()["reward"]["capBuckets"]}
    assert buckets["online-spends-cap"] == {"id": "online-spends-cap", "label": "Online spends cap", "limit": 1500,
                                            "unit": "REWARD", "period": "STATEMENT_CYCLE"}
    assert "utility-bills-cap" not in buckets
    assert buckets["total"]["period"] == "CALENDAR_MONTH"
    assert all("total" in t["capBuckets"] for t in card()["reward"]["tiers"])


def test_exclusions_map_aliases_and_drop_unknown():
    assert card()["reward"]["exclusions"] == {"categories": ["fuel", "insurance"], "mcc": ["6513"]}


def test_spend_goals():
    goals = card()["spendGoals"]
    assert goals[0] == {"id": "fee-waiver", "kind": "FEE_WAIVER", "target": 200000, "period": "CARD_YEAR",
                        "benefit": "Annual fee waived", "value": 500, "repeatable": True}
    assert goals[1]["period"] == "FIRST_CARD_YEAR" and goals[1]["repeatable"] is False


def test_converted_card_validates():
    c = card()
    errors = [e for e in build.validate([c]) if "unknown issuer" not in e]
    assert errors == []


def test_merge_by_id_replace_delete_and_insert_before_base():
    base = {"tiers": [{"id": "a", "match": {"categories": ["online"]}}, {"id": "base", "match": {}}]}
    patch = {"tiers": [
        {"id": "a", "match": {"_replace": True, "channels": ["ONLINE"]}},
        {"id": "new", "match": {"categories": ["travel"]}},
    ]}
    out = build.merge(base, patch)
    assert [t["id"] for t in out["tiers"]] == ["a", "new", "base"]
    assert out["tiers"][0]["match"] == {"channels": ["ONLINE"]}
    assert build.merge(out, {"tiers": [{"id": "new", "_delete": True}]})["tiers"][1]["id"] == "base"


def test_validate_catches_unknown_bucket():
    c = card()
    c["reward"]["tiers"][0]["capBuckets"] = ["nope"]
    assert any("unknown cap bucket nope" in e for e in build.validate([c]))
