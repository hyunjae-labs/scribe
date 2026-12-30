# scribe

**Claude Code forgets what it learned when a session ends. scribe makes it write each lesson down where the next session will find it.** Free and open source (MIT); the hooks are plain Python. [한국어 README](README.ko.md) · [Changelog](CHANGELOG.md)

```
/plugin marketplace add hyunjae-labs/clauder
/plugin install scribe@clauder
/reload-plugins
```

I built it in May 2026 for my own Claude Code work and used it for five months before sharing it.

---

A Claude Code plugin that goes back over each conversation in the background and puts every lesson in the one place where it works: the project's Memory, a project note, a shared note read in every project, or one line in the project's CLAUDE.md (that one asks you first). At session start it lists this project's notes and the shared ones, one line each, so Claude knows what exists.

Coding agents forget what they learned when a session ends, so the same trap costs you twice. scribe reads what is new while you work, when a conversation is compacted and when it ends, and writes down what the next session would otherwise get wrong. When a record turns out wrong or outdated, it is corrected, not appended to. For a mistake that comes back although it was written down, ask for `/scribe-review`: it can add a failing test, because a test stops a repeat and a note does not.

Built by Hyunjae Lim ([hyunjae-labs](https://github.com/hyunjae-labs)) in May 2026 and shared on 2026-11-01.

How scribe pairs with [lore](https://github.com/hyunjae-labs/lore), and how `supersedes` and `source:` work: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## What it does

<img src="docs/architecture-en.png" width="520" alt="hooks start a detached worker; claude -p extracts candidates, Python checks the quotes, a second claude -p compares them with the records, and Python writes the files">

Hooks on four events and two skills. The two model calls get no tools and answer in JSON only; plain Python checks the answer and writes the files, because a transcript also holds text that nobody should trust, such as web pages.

**Find what is known**

1. **SessionStart hooks** — Show Claude two lists of notes, one line per note (its file name and when it matters), newest first. The first is this project's: the project map if there is one, the notes, and what waits for you. The second has the shared notes. They come from two hooks because Claude Code shows one hook's output in full only up to 10,000 characters; so a long shared list takes no room from the project's. Each stays within `SCRIBE_CATALOG_BUDGET` characters (9500). When a list does not fit, its descriptions get shorter, then only the newest notes keep one, and last the oldest titles are left out, with a line that says how many. Whole notes are not injected (until 0.1.2 that grew past 200KB); Claude opens a note when its line fits the task. What every session must know goes into CLAUDE.md as one line. The first hook also starts this session's turn count over on a new conversation (startup, `/clear`); a resume or a compaction keeps it.
2. **`/scribe-search` skill** — Searches the notes for several spellings of a topic at once (the user's language and English, with and without spaces, transliterations, abbreviations), ranks them with `scripts/scribe.py` (name, description, body, and the project map's pointers), reads the top 3, and checks their status claims ("fixed", "works", a version) against the code — those date from the note's `updated:`. A note that turned out wrong is fixed on the spot.

**Write it down**

3. **Stop hook** — Counts this session's turns. Every 10th turn, and at the first turn end after the conversation was compacted, starts the background worker, which reads what is new once that is at least 6,000 characters. Claude is not interrupted and nothing is printed. Each session keeps its own count. (With `SCRIBE_AUTO_NOTES=0` it injects a `[SCRIBE] Reflect...` prompt instead, and Claude records in the conversation.)
4. **Background worker** — The Stop hook above and the `PreCompact` and `SessionEnd` hooks (a closed session, `/clear`) start `scripts/extract_worker.py` detached and return at once, so a session is never blocked or broken by it. It works in two steps, each a headless Claude without tools, MCP servers or any of your settings:
   - **Extract.** It reads only what is new since its bookmark for this conversation (`.scribe/cursors/<session>.json`: transcript path and position) and lists candidate lessons, each with a verbatim quote. Plain code checks every quote against the transcript; for a preference it must be in what you typed yourself, not in Claude's answer, a pasted text or a program's notice. In a session that is a thread of a Claude project, your messages in the project count as typed; what the project's Claude, other threads or other members write does not.
   - **Decide.** It compares the candidates with the closest existing records, the memory index and the CLAUDE.md files, and answers for each: drop it, correct an existing record, write a new one, leave a contradiction it cannot settle, or propose a line for CLAUDE.md. Many are dropped, mostly because they are already recorded. Plain code checks the answer and does the writing (see [What it may change](#what-it-may-change)). Every decision, drops included, is logged in `.scribe/auto_notes.jsonl`. When the code refuses an answer, the next try sees why, and the record it was about. A candidate that three tries could not settle stays in `.scribe/pending/`; session start mentions it once a day until `/scribe-review` has dealt with it.

   The bookmark is set when a conversation starts and moves only after a clean run. So whatever was missed (a killed session, no network, a usage limit) is found later: when another conversation in the same project starts, or its worker runs, the transcript is longer than the bookmark says, and the worker reads on from there. The last bit of a conversation that was written to within 10 minutes waits, since it may still be running.

   Text is read once. A conversation scribe meets in the middle, such as one you had going before you installed it, is read from a day before that moment, and a forked one from where it left the original.
5. **`/scribe-review` skill** — Invoked manually, or by the reflect prompt when `SCRIBE_AUTO_NOTES=0`. Follows the project's own record rules (CLAUDE.md / AGENTS.md) when it has them, searches before writing so an existing note is updated instead of duplicated, checks status statements before bumping `updated:`, goes through the pending candidates (merge into a note, write a new one, or drop), and asks before writing unless the user or the project says records need no approval. It also merges two notes that say the same, and asks before it deletes one that was never committed.

### What it may change

| | Background worker | You are asked first |
|---|---|---|
| Memory of the project | new entries and corrections, only with your own words quoted next to them | |
| Project and shared notes | new notes and corrections | |
| A rule that forbids something, or a line that quotes you | replaced only when your own newer words say otherwise; else it stays, and you are told | |
| More than half of a longer record | stays, and you are told, unless your newer words replace a rule in it | |
| The project's CLAUDE.md / AGENTS.md | | every line |
| The global `~/.claude/CLAUDE.md` | never | never |

- Before a record changes, its original is copied to `.scribe/history/` (shared notes: `.history/` in their folder), so a wrong correction can be undone.
- Rules and quotes are recognised by their usual wordings ("never", "do not", "금지", "禁止", …; a quotation next to a date or to the word "user"), most of them in English, Korean, Japanese and Chinese. In any other wording the worker is told to leave them alone, but no code makes sure.
- A new note never overwrites a file, and text that looks like a credential is not written.
- Only conversations held on this computer count. A bookmark or a candidate that came along with a repository is ignored.
- A session that the Claude app started without a folder, such as a thread of a Claude project, has a folder that is deleted with it. What is learned there goes to the shared notes. They quote you only when nothing personal is in your words; otherwise the note says that you asked for it, and when.
- When something new contradicts a record, the worker settles it without asking: a fact by what the evidence shows, a rule or a decision by your latest words. When neither settles it, the record stays as it is, and Claude says so once, in one line. You need not answer.
- A line for CLAUDE.md is shown at the next session start, once a day for up to a week, until you say yes or no.
- `python3 scripts/scribe.py --project <dir> decide` lists both kinds; `--accept 1,2` carries a change out and `--drop 3` declines it for good.
- The worker does not check its text against your code, so what it writes in notes carries `verified: false`.

---

## Install

In Claude Code:

```
/plugin marketplace add hyunjae-labs/clauder
/plugin install scribe@clauder
/reload-plugins
```

Or add the marketplace to `~/.claude/settings.json` yourself:

```json
{
  "extraKnownMarketplaces": {
    "clauder": {
      "source": {
        "source": "git",
        "url": "https://github.com/hyunjae-labs/clauder.git"
      }
    }
  }
}
```

The hooks need Python 3.8+ (`python3`; `python` on Windows). They use the standard library only.

---

## Routing rules

If the project's CLAUDE.md or AGENTS.md says where records go, that wins; the table gives the defaults.

The background worker fills the first four and proposes lines for CLAUDE.md; the map, tests and skill files are up to `/scribe-review`.

| Destination | What goes there | Read when |
|---|---|---|
| **Memory** (personal, Claude Code's auto memory of the project) | User corrections of how Claude works, reports or asks; preferences | Built into Claude Code |
| **Knowledge** (git-tracked; the project's record folders, default `.scribe/knowledge/`) | Domain pitfalls, time-saving techniques, architectural decisions | One line at session start (`.scribe/knowledge/` only); body when opened or searched |
| **Shared notes** (`~/.claude/scribe/shared/`) | Lessons that hold in other projects too: shell and OS traps, tools, APIs, data vendors, Claude Code behavior; a short note linking to the project record when that is where the full record lives | One line at session start in every project; body when opened or searched |
| **One line in the project's CLAUDE.md** (and AGENTS.md; never the global one) | Something every session must know, or a mistake that keeps coming back and no test can catch; the line points to its note | Every session |
| **Project map** (`.scribe/knowledge/MAP.md`, optional) | Key facts, and where records outside `.scribe/knowledge/` are | First thing at session start |
| **Repo test** | A technical mistake that recurred although a note existed | Every test run |
| **Skill file** | A fix for a skill that gave a wrong result | When the skill runs |

**No duplication.** Personal corrections never go to knowledge. Domain rules never go to memory. Link instead of copying.

**Kept clean.** The same meaning in other words changes the existing entry instead of adding one. Rules with a different condition, scope or exception stay apart. A changed decision replaces the old text and leaves no history of the change. One-time task state is not recorded.

---

## Runtime artifacts

When scribe runs in any project, it creates:

```
<project-root>/
└── .scribe/
    ├── knowledge/*.md   ← git-tracked team knowledge
    ├── knowledge/MAP.md ← the project map, if there is one (git-tracked; written by /scribe-review)
    ├── hook.log         ← hook execution log
    ├── turns/*.json     ← Stop hook turn count, one file per session (removed after 14 days)
    ├── cursors/*.json   ← the worker's bookmark per session (transcript path + byte offset)
    ├── pending/*.json   ← candidate notes not yet decided on
    ├── pending_told     ← empty; its date is the day session start last mentioned the unsettled ones
    ├── decisions.json   ← lines that wait for your yes, records left as they are, and what you declined
    ├── history/         ← originals of the records the worker changed (the last 20 of each)
    ├── auto_notes.jsonl ← what the background worker wrote, changed or dropped, and why
    └── worker.lock      ← PID lock so one extraction worker runs per project
```

Shared notes live outside any project, in `~/.claude/scribe/shared/*.md` (created on first run), with their originals in `.history/`. `~/.claude/scribe/transcripts.txt` lists the conversations that candidates came from, and `project_messages.txt` next to it the messages of Claude projects that a candidate was already drawn from. Preferences go to the folder Claude Code keeps its auto memory of the project in (`~/.claude/projects/<project>/memory/`, or where `autoMemoryDirectory` points); with auto memory off, nothing is written there.

Add to project `.gitignore`:

```
**/.scribe/*
!**/.scribe/knowledge/
```

Up to 0.9.0 this page gave three lines starting with `.scribe/`; with those, git ignores the notes too. After you replace them, the notes hidden so far show up in `git status`.

---

## Configuration

`REVIEW_INTERVAL` (default `10`) — change in `hooks/stop.py` to adjust reflection frequency.

`CLAUDE_PROJECT_DIR` — if set by Claude Code, used as project root for `.scribe/`. Falls back to current working directory.

`SCRIBE_SHARED_DIR` (default `~/.claude/scribe/shared`) — folder of shared notes listed in every project.

`SCRIBE_CATALOG_BUDGET` (default `9500`, which is also the most) — most characters of each of the two texts at session start: the project's (map, notes, what waits for you) and the list of shared notes. With many notes, both are that long in every session; a lower number leaves more of the context to your work.

`SCRIBE_MAP_BUDGET` (default `1500`) — most characters of the project map (at most half of `SCRIBE_CATALOG_BUDGET`).

`SCRIBE_WORKER_MODEL` (default `sonnet`) — model that extracts the candidates. `haiku` costs about a thirteenth, but see [What it costs](#what-it-costs).

`SCRIBE_CURATOR_MODEL` (default `sonnet`) — model that decides where each candidate goes.

`SCRIBE_AUTO_NOTES` (default `1`, automatic) — the background worker records without asking, except for [a line in CLAUDE.md](#what-it-may-change). `0` stops it at the candidates: Claude then asks and records in the conversation.

`SCRIBE_WORKER_TIMEOUT` (default `120`) — seconds before the `claude -p` call that reads a conversation is abandoned; the bookmark stays in place, and the call is repeated at growing intervals, up to six times. The call that decides about the notes gets at least 300 seconds and is tried again with the next conversation.

### What it costs

The background calls count towards your own Claude usage. At API prices, reading a full slice of 12,000 characters costs about $0.04 and one decision about $0.10; most triggers need one of each, and a decision only when something was found.

Measured once, on 12 slices of real conversations; the judge did not know which model an answer came from:

| Extraction | Important lessons found | Wrong ones | Per slice |
|---|---|---|---|
| `haiku` | 21 of 26 | 7 | $0.003 |
| **`sonnet`, medium effort (default)** | **26 of 26** | **0** | **$0.04** |
| `sonnet`, high effort | 26 of 26 | 0 | $0.05 |
| `opus` | 24 of 26 | 0 | $0.07 |

---

## Plugin layout

```
scribe/
├── .claude-plugin/
│   ├── marketplace.json
│   └── plugin.json
├── hooks/
│   ├── _scribe_core.py     ← where things are, reading notes and the project map
│   ├── _scribe_catalog.py  ← the lists of notes at session start
│   ├── _scribe_paths.py    ← shared path resolver
│   ├── _scribe_turns.py    ← per-session turn count
│   ├── _scribe_worker.py   ← incremental worker: cursor, transcript extraction, verification, PID lock
│   ├── _scribe_curator.py  ← second worker step: decides where each candidate goes
│   ├── _scribe_records.py  ← what may be written, and how: notes, memory, changes that wait for you
│   ├── _scribe_launch.py   ← shared detached launcher for PreCompact / SessionEnd
│   ├── session_start.py    ← updates the turn count, shows the map and this project's notes, crash-recovery sweep
│   ├── session_start_shared.py ← lists the shared notes
│   ├── pre_compact.py      ← spawns the extraction worker detached (PreCompact)
│   ├── stop.py             ← counts turns, starts the worker every 10 and after a compaction
│   ├── session_end.py      ← spawns the extraction worker detached (SessionEnd)
│   ├── run-hook.cmd        ← cross-platform wrapper (Windows + Unix)
│   └── hooks.json          ← Claude Code hook registration
├── scripts/
│   ├── scribe.py           ← search, lint, verify, pending and decide for the skills and users
│   ├── extract_worker.py   ← detached worker entrypoint (always exits 0)
│   └── eval_search.py      ← search benchmark runner (see evals/search/README.md)
├── skills/
│   ├── scribe-review/
│   │   ├── SKILL.md
│   │   └── templates/
│   │       ├── knowledge.md
│   │       └── map.md
│   └── scribe-search/
│       └── SKILL.md
├── docs/
│   └── ARCHITECTURE.md     ← two-layer design with lore, supersedes, source: and verify
├── evals/                  ← what Claude does with the skills: one folder per situation, run.sh, results
│   └── search/             ← search benchmark: 20 labeled queries on a synthetic project and shared notes
└── tests/
    ├── test_hooks.py       ← runs the hooks through run-hook.cmd and the scripts (python3 -m unittest)
    ├── test_worker.py      ← extraction worker: cursor, verification, lock, hooks (mock runner)
    └── test_records.py     ← where the worker writes, whose words count, changes that wait (mock runner)
```

What Claude does with the skills is checked by [`evals/`](evals/README.md) (`evals/run.sh`), the ranking of the
search by a benchmark on a checked-in synthetic fixture: `python3 scripts/eval_search.py`, see
[`evals/search/`](evals/search/README.md). Neither is part of the unit tests.

Notes may add optional provenance fields to front matter when known: `source`,
`verified` (`true`/`false`/`yes`/`no` or `YYYY-MM-DD`), `confidence`
(`high`/`medium`/`low`) and `supersedes` (a note slug, or a comma-separated
list). Existing notes without them stay valid. A note named in another note's
`supersedes:` is hidden from the session-start catalog and from `search` by
default; `search --include-superseded` shows it as history.
`python3 scripts/scribe.py --project <dir> lint` checks those fields and
malformed front matter and names notes that cannot be read, and `verify` checks `source:` links — a project-relative
or absolute path with optional `:line`, `:start-end`, `:line:column` or `#anchor`
(in a shared note only an absolute one can be checked), an `http(s)://` URL (syntax only), or
`lore://<session_id>/<chunk_id>` against `~/.lore/lore.db` when it exists. Both
exit 1 when they find a problem.

---

## License

MIT
