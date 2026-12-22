# Contributing

Thanks for helping keep card terms accurate.

## Rules

1. **Official sources only:** issuer product pages, MITC or T&C PDFs, or
   issuer notices. Blogs and aggregators can point you to a change, but cite the
   issuer.
2. **Date everything:** set `verifiedOn` (and `source.retrievedOn`) to the day
   you checked.
3. **No personal data:** no card numbers, statements, screenshots with names,
   or anything about a cardholder.
4. **Prefer upstream:** if a card exists in credit_cards_india and the fix fits
   its schema, send it there as well. Use `data/in/overrides/` for what their
   schema can't express (shared caps, channels, overflow).

## Fix an existing card

Create `data/in/overrides/<card-id>.yaml`. Only include what changes:

```yaml
reward:
  tiers:
    - id: online-spend            # merged by id
      match: { _replace: true, channels: [ONLINE] }
      overflow: NONE
    - id: old-promo
      _delete: true
  capBuckets:
    - id: total
      limit: 4000
      unit: REWARD
      period: STATEMENT_CYCLE
needsReview: false
```

New tiers are inserted before `base`, so the fallback stays last.

## Enter an announced change

Add it under `changes` with its start date, in an override or a card file. Don't
edit the current terms early: spends before that day must keep their old rate.

```yaml
changes:
  - effectiveFrom: 2027-01-01
    summary: "The annual fee waiver needs ₹1.5 lakh of spend a year instead of ₹50,000."
    confidence: high
    source: { url: "https://…", retrievedOn: 2026-12-22, type: issuer-mitc }
    patch:                        # same merge rules as an override
      spendGoals:
        - { id: fee-waiver, target: 150000 }
```

Leave an entry in place after its date has passed: it is how apps price older spends.

Seen it only in the news? Put it in `data/in/leads.yaml` with the link, and move it
once the issuer's own page or PDF says so. The same goes for a new card. Once its
terms are published, add it with `status: upcoming` and a `launchDate`.

`verifiedOn` means the card's reward terms were read that day. Leave it alone when
you only checked one part, such as the fee.

## Add a card

Create `data/in/cards/<issuer>/<card-id>.yaml` following
`schema/card.schema.json` (see `data/in/cards/axis/axis-supermoney-rupay.yaml`).

## Check

```bash
python scripts/build.py && python -m pytest -q
python scripts/due.py            # what to check next
```

Commit the regenerated `dist/` with your change.
