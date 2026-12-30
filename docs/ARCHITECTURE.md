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

- **Hidden by default.** Session start leaves superseded notes out of its lists
  (one line still says how many were omitted) and `scribe.py search`
  skips them, so an old decision never competes with the note that replaced it.
- **History is one flag away.**
  `python3 scripts/scribe.py --project <dir> search --include-superseded <terms>`
  searches every note and marks the superseded ones.
- **Safe on bad input.** A chain (`a supersedes b`, `b supersedes c`) hides `b`
  and `c`. A cycle (`a` ↔ `b`), a self-reference or an unknown target hides
  nothing, so malformed front matter never silently removes a note.
- **`lint` still validates targets.** `python3 scripts/scribe.py --project <dir>
  lint` checks every `supersedes:` target across shared and project notes and
  reports unknown or self-referencing ones.

## What a session starts with

A session sees one line per note, its file name and description, and opens the
notes it needs. A note whose line is not there is hardly ever opened.

- **Two outputs.** Claude Code shows the output of a hook in full up to 10,000
  characters, counted in UTF-16 units, and counts every hook by itself; of a
  longer one Claude sees the first 2,000. So `session_start.py` shows what belongs
  to the project (map, notes, what waits for the user) and
  `session_start_shared.py` the shared notes. Neither list can take the other's
  room. Both stop at 9,500, whatever `SCRIBE_CATALOG_BUDGET` says.
- **Titles before descriptions.** Descriptions are cut to 150, 100 or 60
  characters, whichever fits for all. If none does, every title is shown and the
  newest notes get a description until the room is used up. If the titles alone
  are too many, the oldest are left out, and a line says how many and that
  `/scribe-search` finds them.
- **No order between the two.** They run at the same time. Both read both folders,
  since a note may supersede one of the other list, and the same files tell each
  of them which one has the instructions: the project's when it has notes or a
  map, else the shared one.
- **The map is optional.** `.scribe/knowledge/MAP.md` stands before the project's
  notes, for what the list cannot say: key facts, and where records outside that
  folder are. `scribe.py search` ranks a note higher when a line of the map names
  it for the words searched.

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

- **file** — exists; with `:line`, `:start-end` or `:line:column`, the lines are within
  the file. A `#anchor` is not looked up. A relative path in a shared note is
  skipped: the note does not say which project it means.
- **`http(s)://`** — URL syntax only.
- **`lore://<session_id>/<chunk_id>`** — URI shape, then when `~/.lore/lore.db`
  (or `$LORE_DB`) exists it is opened read-only with `sqlite3` to confirm the
  chunk belongs to that session. Without the DB the check reports
  `skipped (local lore db not present)`.
- **anything else** — skipped.

It prints one line per note with a source and exits `1` only when a checkable
source is broken or missing.

## When to search lore

Default to **scribe** (the lists at session start, `scribe.py search`, the project
map): it holds the distilled current truth. Escalate to **lore** only when:

- **scribe has no answer**, or its matches are ambiguous;
- **provenance or rationale is needed** — e.g. following a note's
  `source: lore://<session_id>/<chunk_id>` back to the conversation it came from;
- **the user asks about a past conversation or event** ("what did we decide or
  try last time?").

The text at session start says the first two in one sentence, only on a computer
where lore's database exists.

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
- **Enough to read** — a model call on a few lines costs nearly as much for the
  decision as one on a full slice, and sees less. So a conversation that goes on
  (the Stop trigger, or any other session written to within 10 minutes) is read
  once it has 6,000 characters of new text. `PreCompact` and `SessionEnd` read
  everything, and wait up to 15 minutes for a worker that is already running.
- **Cursor** — `.scribe/cursors/<safe-sid>.json` holds
  `{session_id, transcript_path, offset, updated_at}`. It is set at 0 when a
  conversation starts (`bookmark: true` until a worker has been started for
  it), so one that is killed before any trigger, or whose run fails, is found
  by the sweep at a later session start. The first worker decides where reading
  starts: at the beginning, but not more than a day before the bookmark was set
  (a conversation resumed after months is not paid for from its beginning), and
  after the lines a fork copied, which keep the `sessionId` they came with.
  A slice is the complete JSONL lines after `offset` up to 12k characters of
  user/assistant text; tool output does not count towards the cap, and meta
  turns, subagent turns and compaction summaries are left out. Of a turn over
  4,000 characters the first and the last 2,000 are kept: what the person typed
  stands before or after a long paste. In a truncated or replaced file, reading
  starts where it would for a conversation met in the middle. A worker repeats
  slices to the end of the transcript, then does the other sessions left behind,
  up to 20 model calls.
- **Only this computer's conversations** — a cursor counts only when its
  transcript is a file under `<config>/projects/`, and a pending candidate only
  when it names one or one that was seen there before Claude Code deleted it
  (`<config>/scribe/transcripts.txt`). A repository can bring a `.scribe/` folder along; without
  this, a stranger's text could be recorded as the user's words.
  A note or an instruction file there that is a link out of the project is not
  changed either.
- **Runner** — `claude -p --model $SCRIBE_WORKER_MODEL --output-format json
  --no-session-persistence --tools "" --strict-mcp-config --setting-sources ""
  --system-prompt "…"`: the slice is untrusted text, so the child has no tools,
  MCP servers, or user and project settings (permission mode, hooks).
  `SCRIBE_WORKER=1` is in the child env, and every scribe hook exits 0
  immediately when it is set, so the worker's own Claude session cannot trigger
  scribe again. A prompt is sent once, so it is not written to the prompt cache
  (`DISABLE_PROMPT_CACHING=1`; a write costs more than plain input), and the
  effort is fixed at medium: more finds nothing more, and a
  `CLAUDE_CODE_EFFORT_LEVEL=max` of the user's would cost four times as much.
- **Prompt** — the task stands after the conversation, which is marked as data.
  With the task only before it, a model often answered the last turn instead of
  extracting anything (9% of the calls of 0.8.1 gave no JSON, and half of the
  others nothing).
- **Who said it** — a turn is `user:` only when the person typed it. Notices,
  scheduled prompts, SDK calls, other sessions' messages and pasted text are
  `automatic:`, by the marks Claude Code writes in the transcript (transcripts
  of older versions have none; their user turns count as the user's). What the
  person typed while Claude was at work stands there as an attachment and is
  read as `user:` too. Blocks
  inside a typed turn that the person did not type (reminders, command output,
  an IDE selection, a paste) do not count as their words either.
- **Claude projects** — a session that is a thread of a Claude project gets its
  messages through the project, in a wrapper that says who wrote what. Claude Code
  marks such a turn as not typed, so the wrapper is read only when these marks of
  its own are there (`origin`, `promptSource`, `hostSaysNotTyped`, `textNotTyped`);
  the same text in a typed message, an SDK call, a schedule or a message from
  another session is not. Inside, only the messages of the person become `user:`
  turns: a message that is passed on (`cited`) when its author is a user without a
  name, since a project of several people names them, and a direct one (`message`)
  when its author id is that of the account signed in here (`oauthAccount` in
  `.claude.json`; the id is the account's UUID in base 58). The rest of the wrapper
  stays `automatic:`. The text inside is escaped, so no message can pose as another.
- **One message, one record** — a project shows a message to several threads, and
  to the same one again as context. Each has an id. Within a slice it is read once,
  and a candidate that quotes a message something was already drawn from is dropped
  (`<config>/scribe/project_messages.txt`: message id, session and offset, so that
  a slice that is read again after a failure keeps its candidates).
- **Deterministic gate (no LLM)** — a candidate is accepted only when a
  non-empty `evidence_quote` is a literal substring of the extracted
  transcript slice (whitespace-normalised only; fabricated quotes are
  rejected). A `preference` needs a quote from the user's own typing. Empty
  quotes of other types, and ones of less than 8 characters, are kept but marked `evidence_verified: false`. A
  `source:` that `verify` would call broken is left out of the candidate.
- **Output** — accepted candidates are written atomically to
  `.scribe/pending/<session-prefix>-<timestamp>.json`; this step never
  edits a note. `python3 scripts/scribe.py --project <dir> pending` lists them
  (`--drop <file>` / `--clear` removes them).
- **Decision** — the same worker then gives the candidates to
  `SCRIBE_CURATOR_MODEL` (default `sonnet`), again without tools, together with
  the closest notes and memory files (superseded ones left out), the memory
  index, the CLAUDE.md files sessions already read, and the changes the user was
  already heard of. It
  answers drop, edit, new, claude_md or leave as JSON; `_scribe_curator.py`
  checks each decision and `_scribe_records.py` does the writing:
  - **new** never overwrites a file. Memory is refused, for a new entry and for a
    change, without a verified `preference`; the user's words and their date are
    added by code. Under every other candidate the prompt lists the memories close
    to it as "only to compare with".
  - **edit** replaces text that occurs exactly once in a record the model was
    shown, or adds to its end. The original is copied to a history folder
    first. A passage that forbids something (also by its heading, or by the
    "Never:" its list stands under) or quotes the user must come out unchanged
    and in its place, and a change of more than 200 characters may not take more
    than half of the text. The exception is a contradiction that the user settled:
    the answer names each passage that goes, whole, under `overrides`, with the
    candidate that lifts it; that candidate has a quote the user typed
    (`evidence_by_user`, set by code), and the quote is no older than the one in the
    passage, or else than the oldest kept version of the record that has the passage. A passage that is not named
    is refused, so that no rule goes by accident; the same holds for a description
    that is a rule. Without newer words of the user the record stays, as with **leave**. New text that would come to stand under a heading
    that forbids something is refused: it belongs elsewhere. The check knows the
    usual wordings, most of them in English, Korean, Japanese and Chinese; the
    prompt asks for the same in any language.
  - **claude_md** and **leave** only put a change on the list in
    `.scribe/decisions.json`. Session start asks about a line for CLAUDE.md once
    a day for up to seven days, and tells of a record that was left as it is until
    one session with it has got to an answer (`Stop`), without a question (neither
    in headless runs). A left change goes off the list when a later edit of the
    record makes it moot; `scribe.py decide` carries a
    change out or declines it for good. The global CLAUDE.md is read, never written.
  - Nothing is written without a verified quote or with text that looks like a
    credential.
  - **A refused decision** (a name that is taken, a record that was not shown, …)
    is kept with its candidate as `refused`. The next try sees what was refused and
    why, and the record it was about, even one that is not among the closest.
  Decisions are logged in `.scribe/auto_notes.jsonl`. Three undecided tries
  leave a candidate in `.scribe/pending/` for `/scribe-review`; session start asks
  Claude to tell the user, once a day.
  `SCRIBE_AUTO_NOTES=0` stops before this step and restores the in-session
  reflect prompt.
- **No project folder** — the Claude app gives a session that is started without a
  folder one of its own (`Claude/scratch-workspaces/…`) and deletes it with the
  session. There the prompt offers only the shared notes, and the code refuses
  project notes, memory and lines for CLAUDE.md. A wish of the user stands in a
  shared note with its date, `(user, <date>: asked for this)`, which keeps it from
  giving way to anything but newer words of the user. The quote takes its place only
  when the answer says that nothing personal is in it and the code finds no address
  or long number.
- **Memory folder** — Claude Code's auto memory of the project:
  `<config>/projects/<name>/memory/`, where `<name>` is the path of the main
  checkout (its worktrees and subfolders share it) with every character that is
  not a letter or digit as `-`. `autoMemoryDirectory`, `autoMemoryEnabled`,
  `CLAUDE_CONFIG_DIR` and `CLAUDE_CODE_DISABLE_AUTO_MEMORY` are respected; when
  the folder does not exist, nothing is written there.
- **Crash safety** — a `.scribe/worker.lock` PID lock allows one worker per
  project and recovers a stale lock from a dead PID. The cursor advances only
  after a clean run: a missing `claude` CLI, timeout, runner error or
  unusable answer exits 0 and leaves the cursor in place so a later trigger
  retries. What fails for free (no network, a usage limit) is retried without
  end. A timeout or an unusable answer may have been paid for: sweeps wait 10
  minutes before the next try, then four times as long after each failure, and
  the slice is skipped after six timeouts or three unusable answers (one of
  these counts as two timeouts). A
  transcript that breaks the worker does not keep the others from being read.
  A lock not refreshed for an hour is stale even when its PID is alive (PID
  reuse after a reboot, a computer that slept); a worker that finds its lock
  taken over drops its answer and stops.

## Scope: why scribe is a local plugin today

scribe is a Claude Code plugin: no daemon, no database, no server. Its whole
state is files — notes in the repository (`.scribe/knowledge/`), shared notes
in `~/.claude/scribe/shared/`, worker cursors and pending candidates. The
background worker is the only piece that leaves the session; it calls the
locally installed `claude` CLI and writes only to `.scribe/`, the shared folder
and the project's auto memory.

The natural upgrade path for a multi-user service keeps the same contract and
changes only the trigger and the gate:

1. **Event-driven extraction** — done locally by the background worker
   (Stop every 10 turns, PreCompact, SessionEnd, SessionStart crash recovery); a service would run
   the same cursor + runner on session end or an idle timeout.
2. **Deterministic evidence check** — done locally in the worker
   (`evidence_quote` literal check + `source:` verify); a service would add
   tests or command proof.
3. **Confidence gate** — the curation step stands in for it today
   (`scribe.py pending`); a service could write above a confidence gate
   automatically and ask a human below it.

The two-layer split, `supersedes`, `source:` and `verify` are exactly the pieces
the worker reuses.
