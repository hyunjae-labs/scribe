# scribe

**Claude Code forgets what it learned when a session ends. scribe makes it write each lesson down where the next session will find it.** Free and open source (MIT); the hooks are plain Python.

```
/plugin marketplace add hyunjae-labs/scribe
/plugin install scribe@scribe
/reload-plugins
```

I built it in May 2026 for my own Claude Code work and used it for five months before sharing it (216 notes across my projects so far). If scribe saves you one repeated mistake, a star says it was worth sharing.

---

**Agentic Skill Improve Loop** — Claude Code plugin that reflects on every 10th response and routes new findings to the right place: personal Memory, project Knowledge, Shared notes read in every project, a one-line CLAUDE.md pointer, a repo test, or a skill fix. At session start it shows the project map and lists the notes' titles, so Claude knows what exists.

Coding agents forget what they learned when a session ends, so the same trap costs you twice. scribe makes Claude stop every 10 turns, ask what it just learned, and write it where the next session will find it. A mistake that comes back after it was written down gets a failing test, because a test stops a repeat and a note does not; when no test can catch it, it gets a line in CLAUDE.md.

Built by Hyunjae Lim ([hyunjae-labs](https://github.com/hyunjae-labs)) in May 2026 and shared on 2026-11-01.

Version **0.8.1** — see [Changes](#changes). How scribe pairs with [lore](https://github.com/hyunjae-labs/lore), and how `supersedes` and `source:` work: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## What it does

Five hooks and three skills, in three layers.

**Find what is known**

1. **SessionStart hook** — Starts this session's turn count over on a new conversation (startup, `/clear`); a resume or a compaction keeps it. Puts the project map first: `.scribe/knowledge/MAP.md`, a short page of key facts and "situation → search words → note" lines, cut to `SCRIBE_MAP_BUDGET` characters (default 1500). Then lists one line per note (title — description): shared notes first, then this project's, newest first, everything within `SCRIBE_CATALOG_BUDGET` characters (default 6000). Whole notes are not injected (until 0.1.2 that grew past 200KB); Claude opens a note when its title fits the task. When the list does not fit, descriptions get shorter, then the project's titles give way to one pointer line (count, where to search, the project's index if it has one). What every session must know goes into CLAUDE.md as one line.
2. **`/scribe-search` skill** — Searches the notes for several spellings of a topic at once (the user's language and English, with and without spaces, transliterations, abbreviations), ranks them with `scripts/scribe.py` (name, description, body, and the project map's pointers), reads the top 3, and checks their status claims ("fixed", "works", a version) against the code — those date from the note's `updated:`. A note that turned out wrong is fixed on the spot.

**Write it down**

3. **Stop hook** — Counts this session's turns. Every 10th turn, and at the first turn end after the conversation was compacted, starts the background worker on what is new. Claude is not interrupted and nothing is printed. Each session keeps its own count. (With `SCRIBE_AUTO_NOTES=0` it injects a `[SCRIBE] Reflect...` prompt instead, and Claude records in the conversation.)
4. **Background worker, step 1: extract** — The Stop hook above and the `PreCompact` and `SessionEnd` hooks spawn `scripts/extract_worker.py` detached and return immediately; the detached worker never blocks or breaks a session. It reads only the transcript lines after this session's cursor (`.scribe/cursors/<session>.json`), slice by slice until the end (at most 20 model calls per worker; the rest waits for the next trigger), asks a headless Claude (`claude -p --model $SCRIBE_WORKER_MODEL`, default `haiku`, with no tools, no MCP servers and none of your settings, and `SCRIBE_WORKER=1` in the child env so scribe's own hooks exit at once) for a strict JSON list of candidate notes, and gates them with plain code, no LLM: a non-empty `evidence_quote` must be a literal substring of the extracted transcript slice (whitespace-normalised), and `source:` is checked with the same rules as `scribe.py verify` (file/line, `http(s)` syntax, `lore://` URI). Accepted candidates go to `.scribe/pending/<session>-<timestamp>.json` atomically; active notes are never touched. A `.scribe/worker.lock` PID lock keeps one worker per project (a stale lock from a dead PID is recovered), and the cursor advances only after a clean run: a missing `claude` CLI, a runner error/timeout or unparseable JSON leaves it in place so the next trigger retries (a slice that gets unparseable JSON three times is skipped). At `SessionStart`, one detached worker goes through every session whose cursor is still behind its transcript (crash recovery), `python3 scripts/scribe.py --project <dir> pending` lists them (`--review` prints them in full with the closest existing notes; `--drop <file> [--items 1,3]` or `--clear` removes them).
   **Step 2: write** — The same worker then shows the candidates, each with the closest existing notes in full, to a stronger model (`SCRIBE_CURATOR_MODEL`, default `sonnet`, again without tools), which answers drop, merge or new. Plain code checks the answer and does the writing: a new note never overwrites a file, a merge only appends one dated paragraph to a note the model was shown, and a candidate without a verified quote or text that looks like a credential is not written. The text is not checked against your code, so new notes carry `verified: false` and their session as `source:`. Every decision, drops included, is logged with its candidate in `.scribe/auto_notes.jsonl`. A candidate left undecided three times stays in `.scribe/pending/`.
5. **`/scribe-review` skill** — Invoked manually, or by the reflect prompt when `SCRIBE_AUTO_NOTES=0`. Follows the project's own record rules (CLAUDE.md / AGENTS.md) when it has them, searches before writing so an existing note is updated instead of duplicated, checks status statements before bumping `updated:`, keeps the project map in step, goes through the pending candidates (merge into a note, write a new one, or drop), and asks before writing unless the user or the project says records need no approval.

**Measure and tidy**

6. **PreToolUse hook** — Runs on Read only. A Read of a shared or project note is logged as a use: `.scribe/hits.jsonl` for this project's notes, `.hits.jsonl` in the shared folder for shared notes. The tool call itself goes on unchanged. Nothing in the logs leaves your machine, and they hold note names and times — not the tool input.
7. **`/scribe-garden` skill** — Once a month: merges duplicate notes, re-checks old status claims, and proposes pruning notes that no session opened in 60 days. Session start reminds you when a month has passed.

---

## Install

In Claude Code:

```
/plugin marketplace add hyunjae-labs/scribe
/plugin install scribe@scribe
/reload-plugins
```

Or add the marketplace to `~/.claude/settings.json` yourself:

```json
{
  "extraKnownMarketplaces": {
    "scribe": {
      "source": {
        "source": "git",
        "url": "https://github.com/hyunjae-labs/scribe.git"
      }
    }
  }
}
```

The hooks need Python 3.8+ (`python3`; `python` on Windows). They use the standard library only.

---

## Routing rules

If the project's CLAUDE.md or AGENTS.md says where records go, that wins; the table gives the defaults.

| Destination | What goes there | Read when |
|---|---|---|
| **Memory** (personal, Claude Code auto-managed) | User corrections of how Claude works, reports or asks; preferences; context not derivable from code | Built into Claude Code |
| **Knowledge** (git-tracked; the project's record folders, default `.scribe/knowledge/`) | Domain pitfalls, time-saving techniques, architectural decisions | Title at session start (`.scribe/knowledge/` only); body when opened or searched |
| **Project map** (`.scribe/knowledge/MAP.md`) | Key facts and "situation → search words → note" lines, kept in step by `/scribe-review` | First thing at session start |
| **Shared notes** (`~/.claude/scribe/shared/`) | Lessons that hold in other projects too: shell and OS traps, tools, APIs, data vendors, Claude Code behavior; a short note linking to the project record when that is where the full record lives | Title at session start in every project; body when opened or searched |
| **One line in CLAUDE.md** (and AGENTS.md) | Something every session must know, or a mistake that keeps coming back and no test can catch; the line points to its note | Every session |
| **Repo test** | A technical mistake that recurred although a note existed | Every test run |
| **Skill file** | A fix for a skill that gave a wrong result | When the skill runs |

**No duplication.** Personal corrections never go to knowledge. Domain rules never go to memory. Link instead of copying.

---

## Runtime artifacts

When scribe runs in any project, it creates:

```
<project-root>/
└── .scribe/
    ├── knowledge/*.md   ← git-tracked team knowledge
    ├── knowledge/MAP.md ← the project map (git-tracked; written by /scribe-review)
    ├── hits.jsonl       ← Reads of this project's notes, for /scribe-garden
    ├── garden_last      ← date of the last /scribe-garden
    ├── hook.log         ← hook execution log
    ├── turns/*.json     ← Stop hook turn count, one file per session (removed after 14 days)
    ├── cursors/*.json   ← extraction worker cursor per session (transcript path + byte offset)
    ├── pending/*.json   ← candidate notes not yet decided on
    ├── auto_notes.jsonl ← what the background worker wrote, merged or dropped, and why
    └── worker.lock      ← PID lock so one extraction worker runs per project
```

Shared notes live outside any project, in `~/.claude/scribe/shared/*.md` (created on first run), with their own `.hits.jsonl` and `.garden_last`.

Add to project `.gitignore`:

```
.scribe/
!.scribe/knowledge/
!.scribe/knowledge/**
```

---

## Configuration

`REVIEW_INTERVAL` (default `10`) — change in `hooks/stop.py` to adjust reflection frequency.

`CLAUDE_PROJECT_DIR` — if set by Claude Code, used as project root for `.scribe/`. Falls back to current working directory.

`SCRIBE_SHARED_DIR` (default `~/.claude/scribe/shared`) — folder of shared notes listed in every project.

`SCRIBE_CATALOG_BUDGET` (default `6000`) — most characters session start may add: the project map and the title list together.

`SCRIBE_MAP_BUDGET` (default `1500`) — most characters of the project map (at most half of the catalog budget).

`SCRIBE_WORKER_MODEL` (default `haiku`) — model passed to `claude -p --model` by the background extraction worker.

`SCRIBE_AUTO_NOTES` (default `1`, automatic) — notes are written in the background without asking. The worker's `haiku` and `sonnet` calls count towards your own Claude usage. `0` stops the background worker at the candidates: Claude then asks and records in the conversation, as before 0.8.0.

`SCRIBE_CURATOR_MODEL` (default `sonnet`) — model that decides which candidates become notes.

`SCRIBE_WORKER_TIMEOUT` (default `120`) — seconds before one `claude -p` call is abandoned; the cursor stays in place so the next trigger retries.

---

## Plugin layout

```
scribe/
├── .claude-plugin/
│   ├── marketplace.json
│   └── plugin.json
├── hooks/
│   ├── _scribe_core.py     ← notes, the project map, hits logs (import-light)
│   ├── _scribe_paths.py    ← shared path resolver
│   ├── _scribe_turns.py    ← per-session turn count
│   ├── _scribe_worker.py   ← incremental worker: cursor, transcript extraction, verification, PID lock
│   ├── _scribe_curator.py  ← second worker step: candidates into notes
│   ├── _scribe_launch.py   ← shared detached launcher for PreCompact / SessionEnd
│   ├── session_start.py    ← updates the turn count, shows the map, lists note titles, crash-recovery sweep
│   ├── pre_tool_use.py     ← logs a Read of a note as a use (runs on Read only)
│   ├── pre_compact.py      ← spawns the extraction worker detached (PreCompact)
│   ├── stop.py             ← counts turns, starts the worker every 10 and after a compaction
│   ├── session_end.py      ← spawns the extraction worker detached (SessionEnd)
│   ├── run-hook.cmd        ← cross-platform wrapper (Windows + Unix)
│   └── hooks.json          ← Claude Code hook registration
├── scripts/
│   ├── scribe.py           ← search, garden, lint, verify and pending for the skills and users
│   ├── extract_worker.py   ← detached worker entrypoint (always exits 0)
│   └── eval_search.py      ← search benchmark runner (see evals/README.md)
├── skills/
│   ├── scribe-review/
│   │   ├── SKILL.md
│   │   └── templates/
│   │       ├── knowledge.md
│   │       └── map.md
│   ├── scribe-search/
│   │   └── SKILL.md
│   └── scribe-garden/
│       └── SKILL.md
├── docs/
│   └── ARCHITECTURE.md     ← two-layer design with lore, supersedes, source: and verify
├── evals/
│   ├── README.md           ← search benchmark: how to run and measured baseline
│   ├── search_queries.json ← 20 labeled queries for the search benchmark
│   └── fixture/            ← synthetic project + shared notes used by the benchmark
└── tests/
    ├── test_hooks.py       ← runs the hooks through run-hook.cmd and the scripts (python3 -m unittest)
    └── test_worker.py      ← extraction worker: cursor, verification, lock, hooks (mock runner)
```

Search benchmark on a checked-in synthetic fixture (not part of the unit tests):
`python3 scripts/eval_search.py` — see [`evals/README.md`](evals/README.md).

Notes may add optional provenance fields to front matter when known: `source`,
`verified` (`true`/`false`/`yes`/`no` or `YYYY-MM-DD`), `confidence`
(`high`/`medium`/`low`) and `supersedes` (a note slug, or a comma-separated
list). Existing notes without them stay valid. A note named in another note's
`supersedes:` is hidden from the session-start catalog and from `search` by
default; `search --include-superseded` shows it as history.
`python3 scripts/scribe.py --project <dir> lint` checks those fields and
malformed front matter, and `verify` checks `source:` links — a project-relative
or absolute path with optional `:line`, an `http(s)://` URL (syntax only), or
`lore://<session_id>/<chunk_id>` against `~/.lore/lore.db` when it exists. Both
exit 1 when they find a problem.

---

## Changes

**0.8.1** — Automatic notes stay the default; the README now says that the background calls count towards your Claude usage. No code changes.

**0.8.0** — Notes are written in the background.
- The worker now also decides on its candidates and writes the notes. The conversation is no longer interrupted by a reflect prompt or a pending line; the Stop hook starts the worker every 10 turns instead. See `.scribe/auto_notes.jsonl` for what it did.
- `SCRIBE_AUTO_NOTES=0` brings back the in-session prompt and the approval before writing.
- No longer automatic: adding repo tests, fixing skill files and CLAUDE.md pointers. Run `/scribe-review` for those.

**0.7.0** — `/scribe-review` works through the pending candidates.
- Each candidate from `.scribe/pending/` is merged into an existing note, rewritten as a new one, or dropped, then taken off the list. `scribe.py pending --review [--limit N]` prints them in full with the closest existing notes; `--drop FILE --items 1,3` removes single candidates.
- The session-start line points to `/scribe-review`, and the reflect prompt mentions waiting candidates.

**0.6.0** — Incremental background extraction worker, `lint` and `verify`, superseded notes hidden.
- New `PreCompact` and `SessionEnd` hooks spawn `scripts/extract_worker.py` detached (exit 0 at once). A per-session cursor under `.scribe/cursors/` means each run reads only new transcript text turns; tool dumps are skipped. `SCRIBE_WORKER_MODEL` defaults to `haiku`; the child `claude -p` runs with `SCRIBE_WORKER=1`, and every scribe hook exits immediately when that variable is set (no recursion).
- Candidates are verified deterministically before landing in `.scribe/pending/`: `evidence_quote` must be a literal substring of the transcript slice (normalised whitespace only; fabricated quotes are rejected) and `source:` reuses `scribe.py verify` rules. Active notes are never touched; the cursor advances only after a clean run, so a missing `claude` CLI, timeout, runner error or bad JSON retries next trigger (bad JSON three times for one slice skips it). A stale PID lock is recovered.
- The child `claude -p` gets no tools, no MCP servers and no user or project settings, since the transcript it reads can hold untrusted text. A login that depends on `settings.json` (`apiKeyHelper`, `env`) therefore does not reach it; set those variables in the shell.
- `SessionStart` sweeps cursors still behind an existing transcript (crash recovery) and prints one line when pending candidates wait. New `scribe.py pending [--drop FILE | --clear]` lists and clears them. The `Stop` hook is unchanged as the in-session fallback.
- `scribe.py lint` checks note front matter and `scribe.py verify` checks `source:` links; both exit 1 when they find a problem. Search leaves out notes that another note supersedes (`--include-superseded` shows them) and falls back to a conservative fuzzy match.

**0.5.2** — Moved to github.com/hyunjae-labs/scribe; install with `/plugin marketplace add hyunjae-labs/scribe`. No code changes.

**0.5.1** — The reflect prompt reaches long sessions.
- Why: every SessionStart reset one turn counter shared by all sessions of a project, and Claude Code runs SessionStart again when it compacts or resumes a conversation. A two-day session whose turns were an hour or two long compacted six times, never counted past 11, and was reviewed once. In a project with several sessions open, a new session reset the others' count, and the prompt came in whichever session ended the tenth turn.
- Each session now has its own count in `.scribe/turns/`. A new conversation (startup, `/clear`) starts it over, a resume keeps it, and a compaction keeps it and brings the reflect prompt at the next turn end, with a line to read the summary's list of user messages. The old `.scribe/turn_count` is removed at session start.

**0.5.0** — Note triggers removed.
- Why: in three days of real use they matched about a dozen tool calls and caught one real mistake, an unquoted `echo` of equals signs in zsh that would only have cost a retry. The rest matched text inside scripts, notes and records rather than real commands, and the blocks interrupted work. scribe keeps a feature only if it is useful.
- The PreToolUse hook now runs on Read only, to log a Read of a note as a use. Session start lists notes newest first again, the reflect prompt no longer lists this session's hits, and `/scribe-garden` no longer proposes promotions.
- Old `triggers:`, `enforce:` and `fix:` lines in notes are ignored, and an old `.scribe/triggers.json` can be deleted.

**0.4.0** — Three layers on top of the reflect loop.
- Find: the project map (`.scribe/knowledge/MAP.md`) comes first at session start; `/scribe-search` searches spelling variants together and re-checks status claims.
- Stop: notes can carry `triggers:`; a PreToolUse hook warns on a matching tool call, or blocks it with the fix (`enforce: block`), and suggests the block when a warning repeats.
- Measure and tidy: hits logs; notes hit in the last 30 days rise to the top of the session-start list; the reflect prompt lists this session's hits; monthly `/scribe-garden` merges duplicates, re-checks status claims, and proposes notes to prune or promote.

**0.3.0** — First public release: reflect every 10 turns, route findings, list note titles at session start.

---

## License

MIT
