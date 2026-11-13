# pennywise-card-data

An open dataset of credit cards, shaped so an app can **evaluate every
transaction**: which reward tier it hits, what it earns, how much of each cap
is left, and how close the card is to its fee waiver and milestones.

It was built for card tracking in PennyWise, an on-device expense tracker,
but any app can use it. It holds only public product terms, never anyone's
personal or card data.

| Market | Cards | Issuers | File |
|---|---|---|---|
| India | 321 | 25 | [`dist/in.json`](dist/in.json) (min: `dist/in.min.json`) |

See [`dist/report.md`](dist/report.md) for coverage and the cards that still
need review.

## Why another dataset?

India's best open dataset, [credit_cards_india](https://github.com/DrftingWood/credit_cards_india)
(MIT), is broad and well sourced, so we **build on it** instead of starting
over. It is written for comparing cards, though, and a tracker needs more:

| Needed to track a transaction | credit_cards_india | here |
|---|---|---|
| Rate tiers (1% / 5% / 10%) | ✓ | ✓ (ordered, first match wins) |
| Per-tier cap with period | ✓ | ✓ as cap buckets |
| One cap shared by several tiers | free text | ✓ shared buckets |
| Channel (online / offline / UPI / UPI app) | partly | ✓ |
| "Overflow earns nothing" (SBI / Axis Cashback) | free text | ✓ `overflow: NONE` |
| Marginal slabs | ✓ | ✓ |
| Fee waiver and milestones as targets | ✓ | ✓ as spend goals with a period |
| Cards it lacks (e.g. Axis SuperMoney) | – | ✓ |

Fixes that belong upstream should be sent upstream too.

## Model in one minute

```jsonc
{
  "id": "sbi-cashback",
  "currency": "INR",
  "reward": {
    "unit": "CASHBACK", "unitValue": 1,
    "tiers": [   // first match wins; the last tier is the fallback
      { "id": "online-spend", "earn": { "units": 5, "perAmount": 100 },
        "match": { "channels": ["ONLINE"] },
        "capBuckets": ["online-spend-cap", "total"], "overflow": "NONE" },
      { "id": "base", "earn": { "units": 1, "perAmount": 100 },
        "match": { "channels": ["OFFLINE"] }, "capBuckets": ["base-cap", "total"] }
    ],
    "capBuckets": [
      { "id": "online-spend-cap", "limit": 2000, "unit": "REWARD", "period": "STATEMENT_CYCLE" },
      { "id": "base-cap",         "limit": 2000, "unit": "REWARD", "period": "STATEMENT_CYCLE" },
      { "id": "total",            "limit": 4000, "unit": "REWARD", "period": "STATEMENT_CYCLE" }
    ],
    "exclusions": { "categories": ["fuel", "rent", "wallet-loads"], "mcc": [] }
  },
  "spendGoals": [
    { "id": "fee-waiver", "kind": "FEE_WAIVER", "target": 200000, "period": "CARD_YEAR" }
  ]
}
```

- **Periods:** `STATEMENT_CYCLE`, `CALENDAR_MONTH`, `CALENDAR_QUARTER`,
  `CARD_QUARTER`, `CALENDAR_YEAR`, `CARD_YEAR`, `FIRST_CARD_YEAR`. `CARD_*`
  periods start on the cardholder's anniversary date, which the app asks for.
- **Upstream "monthly" caps** become `CALENDAR_MONTH`. Many issuers mean
  statement month; apps should let the user switch.
- **`needsReview`** marks cards with terms that exist only as text in
  `reward.notes`. Show those notes, and treat estimates as approximate.
- Full schema: [`schema/card.schema.json`](schema/card.schema.json).

## Layout

```text
upstream.lock.json            pinned credit_cards_india commit
data/in/overrides/<id>.yaml   patches on upstream cards (merged by id)
data/in/cards/<issuer>/*.yaml cards upstream doesn't have
schema/card.schema.json       JSON Schema for one card
scripts/build.py              import + merge + validate -> dist/
dist/                         generated, committed
```

## Build

```bash
python -m pip install -r requirements.txt
python scripts/build.py          # clones the pinned upstream into .cache/
python scripts/build.py --check  # CI: validate and fail if dist/ is stale
python -m pytest -q
```

## Contributing

Every change needs an official source (issuer page or MITC/T&C PDF) and a
`verifiedOn` date. See [CONTRIBUTING.md](CONTRIBUTING.md). Terms change often;
estimates built on this data are estimates, and the issuer's statement is
the final word.

## Licence

MIT. Data imported from credit_cards_india is © DrftingWood, also MIT; see
[NOTICE](NOTICE).
