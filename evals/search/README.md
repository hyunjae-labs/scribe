# Search evaluation

A small, reproducible benchmark for `scripts/scribe.py search` — the ranking
command behind `/scribe-search`. It runs the real command against a
checked-in synthetic fixture of notes and a labeled query set, and reports
R@1, R@3, MRR and the negative (no-match) false-positive rate.

Everything is standard library and plain files: no extra dependencies, no
real project notes, no network.

## Run

```bash
python3 scripts/eval_search.py
```

Optional machine-readable report:

```bash
python3 scripts/eval_search.py --out report.json
```

It is not run by `python3 -m unittest discover -s tests` (the hook test suite);
run it on demand when changing `search()` / `score()` or the note format.

## Files

| Path | What it is |
|------|------------|
| `evals/search/fixture/project/.scribe/knowledge/` | Project notes (9) + `MAP.md`. |
| `evals/search/fixture/shared/` | Shared notes (4), searched as `SCRIBE_SHARED_DIR`. |
| `evals/search/queries.json` | 20 labeled queries in 5 categories. |
| `scripts/eval_search.py` | Runner: calls `scribe.py --project ... search --top 3 TERM...` per query (never writes; the fixture is read in place). |

All notes, names and incidents in the fixture are fictional. Notes follow the
`scribe-review` template (front matter `name`, `description`, `type`, `domain`,
`updated`, plus body lines) and `MAP.md` uses the
`situation → search words → note` lines the project map template defines.

## Query categories

Each query is the list of search words a caller would send — the
`/scribe-search` skill turns one topic into 3–8 spelling variants (user's
language + English, spacing, hyphen/underscore/casing, abbreviations). Terms
are passed to the command as separate arguments, exactly as the skill does.

| Category | What it tests |
|----------|---------------|
| `exact` | Terms that appear verbatim in a note's name, description or body (English, Korean, shared notes). |
| `map` | Terms that appear **only** on a `MAP.md` pointer line, never in the note itself. The note is found because the map line names it (+5 score). |
| `variation` | Hyphen / underscore / casing variants of a term the note already contains (`squash()` should treat them as equal). |
| `edge` | Typo, synonym or transliteration cases where the substring matcher is expected to miss or rank the wrong note first. Reported separately as the **honest baseline limit**, not as a regression. |
| `negative` | Topics no note covers. The correct output is `No note matches ...`; any note returned is a false positive. |

## Measured baseline (before hardening)

Measured against the fixture as committed (9 project notes + 4 shared notes +
`MAP.md`; 20 queries, `--top 3`), before the schema-and-search changes.

| category | queries | R@1 | R@3 | MRR |
|----------|--------:|-----:|-----:|-----:|
| exact | 6 | 100.0% | 100.0% | 1.000 |
| map | 3 | 100.0% | 100.0% | 1.000 |
| variation | 4 | 100.0% | 100.0% | 1.000 |
| edge | 4 | 0.0% | 25.0% | 0.125 |
| **core (no edge)** | **13** | **100.0%** | **100.0%** | **1.000** |
| **all positive** | **17** | **76.5%** | **82.4%** | **0.794** |

- Negative false positives: **0/3 (0.0%)** — `kubernetes k8s`, `terraform` and
  `graphql` all return `No note matches any of: ...`.
- Edge cases: 0/4 at rank 1, 1/4 in top 3.

### What the baseline shows (honest limits)

- **Exact words, MAP pointers and spelling variants work.** All 13 core
  queries hit rank 1, including the three `map` queries whose only signal is the
  `MAP.md` line and the Korean note found by Korean terms.
- **Substring matching misses typos and synonyms.** `idempotancy` (typo),
  `forex price` (synonym for "exchange rate") and `프리즈마` (Korean
  transliteration of an English note) return no note at all. The skill makes up
  for this by sending 3–8 variants per topic and falling back to `grep`; the
  search command itself has no fuzzy or cross-script matching.
- **Overlapping vocabulary can push the right note to rank 2.** `webhook
  signing` finds `webhook-signature-hmac` at rank 2 behind the Stripe webhook
  note, because "webhook" is in the other note's name and "signing" does not
  match "signature". Reading the top 3 (what `/scribe-search` does) still finds
  it; reading only rank 1 would not.
- **This is a 13-note synthetic fixture.** It is a fixed-input regression
  baseline for ranking changes, not a measurement of a real knowledge base.

## Hardening results — Before vs After

Measured against the same committed fixture (13 notes + `MAP.md`, 20 queries,
`--top 3`), before and after the search-hardening change (conservative fuzzy
fallback in `search()`). Nothing in `evals/search/fixture/` or
`evals/search/queries.json` changed between the runs.

| category | queries | Before R@1 | After R@1 | Before R@3 | After R@3 | Before MRR | After MRR |
|----------|--------:|-----------:|----------:|-----------:|----------:|-----------:|----------:|
| exact | 6 | 100.0% | 100.0% | 100.0% | 100.0% | 1.000 | 1.000 |
| map | 3 | 100.0% | 100.0% | 100.0% | 100.0% | 1.000 | 1.000 |
| variation | 4 | 100.0% | 100.0% | 100.0% | 100.0% | 1.000 | 1.000 |
| edge | 4 | 0.0% | 0.0% | 25.0% | 25.0% | 0.125 | 0.125 |
| **core (no edge)** | **13** | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **1.000** | **1.000** |
| **all positive** | **17** | **76.5%** | **76.5%** | **82.4%** | **82.4%** | **0.794** | **0.794** |

- Negative false positives: **0/3 (0.0%)** before and after.
- Per-query verdicts are identical before and after (no regression and no metric
  change on this fixture).

### Why the fixture numbers do not move

The fuzzy fallback only runs for a query term that has **no exact/substring
match anywhere**, and accepts a word only when `difflib.SequenceMatcher`
ratio ≥ 0.8, with Latin terms/words of 6+ letters (2+ in other scripts).
That fixes misspellings of words that actually appear in a note, which is
covered by unit tests in `tests/test_hooks.py` (for example `idempotancy` →
`idempotency` and `dedlock` → `deadlock`, with the match labelled
`fuzzy ≈ <word>`), and keeps negative queries at 0 false positives.

The benchmark's four `edge` queries are not typo-of-a-present-word cases:

- `edge-01` (`idempotancy`) expects `stripe-webhook-duplicate-events`, whose text
  never contains "idempotent" or "idempotency" (even the correct spelling
  misses), so no spelling-similarity fallback can reach it.
- `edge-02` (`forex price`) is a synonym for "exchange rate" and `edge-03`
  (`프리즈마`) is a transliteration of "prisma"; synonyms and cross-script
  transliteration remain unaddressed, as in the baseline.
- `edge-04` (`webhook signing`) needs "signing" to rank "signature" above
  "webhook"; at 0.8 similarity "signing"/"signature" is below threshold and
  short/unrelated matches are rejected.

A first draft with a 4-letter minimum accepted `forex` → `force` (ratio 0.889)
and returned the unrelated `git-force-with-lease` note; raising the Latin
minimum to 6 letters removed that false positive and restored the baseline
output for `edge-02`, while the unit-tested typo cases still pass.
