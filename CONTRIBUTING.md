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

## Add a card

Create `data/in/cards/<issuer>/<card-id>.yaml` following
`schema/card.schema.json` (see `data/in/cards/axis/axis-supermoney-rupay.yaml`).

## Check

```bash
python scripts/build.py && python -m pytest -q
```

Commit the regenerated `dist/` with your change.
