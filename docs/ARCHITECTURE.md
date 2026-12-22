# Architecture

scribe is one half of a two-layer memory for coding agents. The other half is
[lore](https://github.com/hyunjae-labs/lore).

## Two layers, two jobs

| Layer     | Keeps                                                        | Answers                                       | Changes                    |
| --------- | ------------------------------------------------------------ | --------------------------------------------- | -------------------------- |
| **scribe** | distilled active truth: short notes, the project map, shared rules | "What is the rule or decision *right now*?"   | edited, superseded, pruned |
| **lore**   | immutable episodic log: raw session transcripts, chunked     | "What happened, when, and why?"               | appended, never rewritten  |

Merging them hurts. One store that is both searched verbatim and kept current
lets stale statements compete with the latest decision — a search hit cannot
tell which one is still true. It also ties every lesson to a transcript that may
never have been indexed, and turns pruning into data loss. The two lifetimes
stay apart; a one-way `source:` link connects them without coupling them.

## Active truth lifecycle

A note is a Markdown file with front matter (`name`, `description`, `updated`,
and optional provenance fields). A newer note can name the note it replaces:

```yaml
supersedes: old-slug          # or: supersedes: old-a, old-b
```

- **Hidden by default.** Session start leaves superseded notes out of the title
  catalog (one line still says how many were omitted) and `scribe.py search`
  skips them, so an old decision never competes with the note that replaced it.
- **History is one flag away.**
  `python3 scripts/scribe.py --project <dir> search --include-superseded <terms>`
  searches every note and marks the superseded ones.
- **Safe on bad input.** A chain (`a supersedes b`, `b supersedes c`) hides `b`
  and `c`. A cycle (`a` ↔ `b`), a self-reference or an unknown target hides
  nothing, so malformed front matter never silently removes a note.
- **`lint` still validates targets.** `python3 scripts/scribe.py --project <dir>
  lint` checks every `supersedes:` target across shared and project notes and
  reports unknown or self-referencing ones. The project map and garden report
  keep reading all notes, superseded included.

## Cross-layer contract: `source:`

A note records where its claim came from in front matter:

```yaml
source: lore://<session_id>/<chunk_id>
```

`<session_id>` and `<chunk_id>` are the `session_id` and `chunk_id` fields that
lore's `search` tool returns for a result. A project-relative or absolute file
path (optionally with `:line`, e.g. `docs/adr/001.md:12`) and an `http(s)://`
URL work the same way. Free text such as `PR #12` is allowed; it is simply not
checkable.

`python3 scripts/scribe.py --project <dir> verify` checks every `source:` with
plain Python, no LLM and no network:

- **file** — exists; with `:line`, the line is within the file.
- **`http(s)://`** — URL syntax only.
- **`lore://<session_id>/<chunk_id>`** — URI shape, then when `~/.lore/lore.db`
  (or `$LORE_DB`) exists it is opened read-only with `sqlite3` to confirm the
  chunk belongs to that session. Without the DB the check reports
  `skipped (local lore db not present)`.
- **anything else** — skipped.

It prints one line per note with a source and exits `1` only when a checkable
source is broken or missing.

## When to search lore

Default to **scribe** (the session-start catalog, `scribe.py search`, the project
map): it holds the distilled current truth. Escalate to **lore** only when:

- **scribe has no answer**, or its matches are ambiguous;
- **provenance or rationale is needed** — e.g. following a note's
  `source: lore://<session_id>/<chunk_id>` back to the conversation it came from;
- **the user asks about a past conversation or event** ("what did we decide or
  try last time?").

When a `lore` lookup surfaces a durable rule or a changed decision, promote it
back into `scribe` as a note, with `supersedes:` when it replaces an older one.
The link stays one-way: scribe cites lore by `source:`; lore never depends on
scribe.

## Scope: why scribe is a local plugin today

scribe is a Claude Code plugin: three hooks, no daemon, no database, no API
calls. Its whole state is files — notes in the repository
(`.scribe/knowledge/`), shared notes in `~/.claude/scribe/shared/`, and a
per-project hits log.

That is the right shape while extraction is driven by the session itself: every
tenth turn the Stop hook asks the agent to reflect and route what it learned.
The natural upgrade path for a multi-user service keeps the same contract and
changes only the trigger and the gate:

1. **Event-driven extraction** — run on session end or an idle timeout, in the
   background, instead of inside the live conversation.
2. **Deterministic evidence check** — accept a candidate note only when its
   `source:` verifies (file and line exist, `lore://` chunk exists) or a test
   or command proves it.
3. **Confidence gate** — write automatically above the gate, ask a human below
   it.

The two-layer split, `supersedes`, `source:` and `verify` are exactly the pieces
that step reuses.
