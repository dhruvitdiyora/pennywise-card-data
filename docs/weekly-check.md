# Weekly check

Keeps card terms current: devaluations, changed criteria, and new cards, entered
before they start where the issuer has announced them. One run should stay small.

Run Python as `uv run --no-project --with-requirements requirements.txt python -X utf8 …`.

1. **See what is due:** `scripts/due.py` lists open leads, dated changes near today,
   and the 15 cards checked longest ago. If upstream has new commits, read what
   changed, update the pin in `upstream.lock.json`, and rebuild.
2. **Search the news** for the past two weeks: card devaluations and term changes in
   India, new card launches, announced cards. Trackers that list dated changes are
   good pointers, for example travelwith.cc/news/devaluations and ccguru.in/new-credit-cards.
3. **Confirm on the issuer's own site** (product page, MITC, T&C or notice). For a
   PDF, `scripts/pdftext.py` prints its text. Never enter a figure from a blog or a
   search summary as confirmed. If a bank's site refuses automated reading, don't
   work around it: leave the lead and say so.
4. **Enter what is confirmed**, following CONTRIBUTING.md:
   - already in force: an override, or a dated change when the start date is known,
     so older spends keep their old rate;
   - announced: a dated change with its start date;
   - a new card: a card file, with `status: upcoming` and `launchDate` before launch;
   - everything else: `data/in/leads.yaml`. Remove leads that are settled.
5. **Re-check the due cards.** Read each one's page against its entry: rates,
   minimum spend, caps and what they reset on, rounding, exclusions, fee waiver,
   milestones. Turn terms that sit only in `reward.notes` into rules where the
   schema can hold them, and clear `needsReview` when nothing is left. Set
   `verifiedOn` only for cards whose reward terms were really read.
6. **Build and test:** `scripts/build.py`, then `-m pytest -q`, then
   `scripts/build.py --check`.
7. **Report:** cards changed (old term → new term, date, link), new cards, what
   starts in the next 60 days, leads still open and why, test results.
