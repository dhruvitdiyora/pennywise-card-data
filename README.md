# pennywise-card-data

An open dataset of credit cards, shaped so an app can **evaluate every
transaction**: which reward tier it hits, what it earns, how much of each cap
is left, and how close the card is to its fee waiver and milestones.

It was built for card tracking in Kharcha Paani, an on-device expense tracker,
but any app can use it. It holds only public product terms, never anyone's
personal or card data.

| Market | Cards | Issuers | File |
|---|---|---|---|
| India | 322 | 25 | [`dist/in.json`](dist/in.json) (min: `dist/in.min.json`) |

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
| Announced changes with their start date | – | ✓ `changes` |
| Cards it lacks (e.g. Axis SuperMoney, Eternal SBI) | – | ✓ |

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
- **`limitFromTiers`** on a cap bucket: the cap is what those tiers earned in
  the same window, or `limit` when that is higher (Axis SuperMoney's 3%).
- **`exclusions` on a spend goal** are spends that don't count towards that goal,
  on top of the reward exclusions.
- **`slabs`** replace a tier's `earn`: `percent` is reward units per 100 of the
  period's spend inside the slab (12 points per ₹200 is `6`).
- **`needsReview`** marks cards with terms that exist only as text in
  `reward.notes`. Show those notes, and treat estimates as approximate.
- Full schema: [`schema/card.schema.json`](schema/card.schema.json).

## Using it in your app

Take `dist/in.min.json`. It is one self-contained file, needs no merging, and is
free to use under the MIT licence (keep the [NOTICE](NOTICE)).

**Always work out the terms for a day.** The top-level terms apply before the
first entry in `changes`. Each entry up to that day replaces the blocks it holds
(`fees`, `reward`, `spendGoals`):

```js
function termsOn(card, day /* "2027-01-15" */) {
  const terms = { fees: card.fees, reward: card.reward, spendGoals: card.spendGoals ?? [] };
  for (const c of card.changes ?? []) {
    if (c.effectiveFrom > day) break;            // oldest first
    for (const k of ["fees", "reward", "spendGoals"]) if (c[k]) terms[k] = c[k];
  }
  return terms;
}
```

Use the day of the transaction, so a December spend keeps December's rate. Entries
after today are announced changes: show their `summary` to warn the cardholder.

To score a spend:

1. Earns nothing if its category, MCC or a keyword is in `reward.exclusions`.
2. Take the first tier whose `match` conditions all hold.
3. Earn `units` per `perAmount`, rounded as `rounding` says (or by `slabs`).
4. Cut that to what is left in each of the tier's cap buckets. The spend past the
   cap goes to the next matching tier, or earns nothing with `overflow: "NONE"`.
5. Multiply by `unitValue` for a money value.

`status: "upcoming"` cards have published terms but open on `launchDate`. New
optional keys and enum values can appear at any time, so ignore what you don't
know; `schemaVersion` goes up only when an existing key changes meaning.
`verifiedOn`, `confidence` and `source` say how far to trust a card.

## Layout

```text
upstream.lock.json            pinned credit_cards_india commit
data/in/overrides/<id>.yaml   patches on upstream cards (merged by id)
data/in/cards/<issuer>/*.yaml cards upstream doesn't have
data/in/leads.yaml            reported, not confirmed; never in dist/
schema/card.schema.json       JSON Schema for one card
scripts/build.py              import + merge + validate -> dist/
scripts/due.py                what to check next
scripts/pdftext.py            prints the text of an issuer PDF
docs/weekly-check.md          how the terms are kept current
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
