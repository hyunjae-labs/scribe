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

## Background extraction worker

Notes are kept outside the conversation, by an incremental worker:

- **Triggers** — the Stop hook (every 10th turn and after a compaction) and
  the `PreCompact` and `SessionEnd` hooks spawn
  `scripts/extract_worker.py` detached and exit 0 immediately, so a session is
  never blocked. At `SessionStart`, one detached worker goes through every
  cursor in `.scribe/cursors/` still behind an existing transcript (crash
  recovery), and decides on candidates that still wait.
- **Cursor** — `.scribe/cursors/<safe-sid>.json` holds
  `{session_id, transcript_path, offset, updated_at}`. It is
  registered before the first model call, so a run that fails is found again.
  A slice is the complete JSONL lines after `offset` up to 12k characters of
  user/assistant text; tool output does not count towards the cap, and meta
  turns and compaction summaries are left out. A truncated, replaced or
  misaligned file resets to 0. A worker repeats slices to the end of the
  transcript, then does the other sessions left behind, up to 20 model calls.
- **Runner** — `claude -p --model $SCRIBE_WORKER_MODEL --output-format json
  --no-session-persistence --tools "" --strict-mcp-config --setting-sources ""`:
  the slice is untrusted text, so the child has no tools, MCP servers, or user
  and project settings (permission mode, hooks) (default model `haiku`; `SCRIBE_WORKER_TIMEOUT`
  defaults to 120 s), with `SCRIBE_WORKER=1` in the child env. Every scribe
  hook exits 0 immediately when that variable is set, so the worker's own
  Claude session cannot trigger scribe again.
- **Deterministic gate (no LLM)** — a candidate is accepted only when a
  non-empty `evidence_quote` is a literal substring of the extracted
  transcript slice (whitespace-normalised only; fabricated quotes are
  rejected) and `source:`, when given, passes the same check as `verify`
  (missing file or out-of-range line, bad URL or malformed `lore://` rejects;
  free text is skipped). Empty quotes are kept but marked
  `evidence_verified: false`.
- **Output** — accepted candidates are written atomically to
  `.scribe/pending/<session-prefix>-<timestamp>.json`; this step never
  edits a note. `python3 scripts/scribe.py --project <dir> pending` lists them
  (`--drop <file>` / `--clear` removes them).
- **Curation** — the same worker then gives the candidates, with the closest
  notes in full, to `SCRIBE_CURATOR_MODEL` (default `sonnet`), which has no
  tools and answers drop, merge or new as JSON. `_scribe_curator.py` validates
  each decision and writes: new files only (never overwriting), merges as one
  appended dated paragraph to a note that was shown, nothing without a verified
  quote or with text that looks like a credential. Decisions are logged in
  `.scribe/auto_notes.jsonl`; three undecided tries leave a candidate in
  `.scribe/pending/` for `/scribe-review`. `SCRIBE_AUTO_NOTES=0` stops before
  this step and restores the in-session reflect prompt.
- **Crash safety** — a `.scribe/worker.lock` PID lock allows one worker per
  project and recovers a stale lock from a dead PID. The cursor advances only
  after a clean run: a missing `claude` CLI, timeout, runner error or
  unparseable JSON exits 0 and leaves the cursor in place so the next trigger
  retries. Three unparseable answers for one slice skip it, so it is not paid
  for forever. A lock not refreshed for an hour is stale even when its PID is
  alive (PID reuse after a reboot).

## Scope: why scribe is a local plugin today

scribe is a Claude Code plugin: no daemon, no database, no server. Its whole
state is files — notes in the repository (`.scribe/knowledge/`), shared notes
in `~/.claude/scribe/shared/`, a per-project hits log, worker cursors and
pending candidates. The background worker is the only piece that leaves the
session; it calls the locally installed `claude` CLI and writes only to
`.scribe/`.

The natural upgrade path for a multi-user service keeps the same contract and
changes only the trigger and the gate:

1. **Event-driven extraction** — done locally by the background worker
   (PreCompact, SessionEnd, SessionStart crash recovery); a service would run
   the same cursor + runner on session end or an idle timeout.
2. **Deterministic evidence check** — done locally in the worker
   (`evidence_quote` literal check + `source:` verify); a service would add
   tests or command proof.
3. **Confidence gate** — the curation step stands in for it today
   (`scribe.py pending`); a service could write above a confidence gate
   automatically and ask a human below it.

The two-layer split, `supersedes`, `source:` and `verify` are exactly the pieces
the worker reuses.
