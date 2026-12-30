# Changelog

[한국어](CHANGELOG.ko.md) (from 0.9.1)

## [0.11.2] - 2026-12-31

**When the notes do not have the answer, Claude now looks in your past conversations instead of only offering to.** This needs [lore](https://github.com/hyunjae-labs/lore). Without it nothing changes.

### What was wrong

- When no note had the answer, or a note gave a decision without its reason, a smaller model often answered that nothing was found, or that it could search with lore, and stopped there. Only the scribe-search skill said to go on with lore, and a session that did not open the skill never read that.

### How it is fixed

- On a computer with lore, the text that every session starts with now says it in one sentence. In a test with made-up projects, Claude Haiku 5.5 searched the conversations in 12 of 12 runs that needed it, up from 5, and in none of the 12 that did not.

### How to update

In a terminal, run `claude plugin marketplace update` and then `claude plugin update scribe@scribe`. In a session that is open, `/reload-plugins` loads it.

## [0.11.1] - 2026-12-31

**scribe also learns from what you write in a Claude project, and what it learns in a session without a folder is found by later sessions.**

### What was wrong

- In a session that is a thread of a Claude project, your messages arrive through the project, and scribe took them for a program's notice. What you asked for or corrected there was not recorded.
- The Claude app gives a session without a folder one of its own and deletes it with the session. Notes and preferences written there reached no other session.

### How it is fixed

- Your messages in a project count as your words. What the project's Claude, other threads or other members write still does not, nor does text that only looks like a project message.
- A message that reaches several threads leads to one record, not to one in each.
- A session without a folder records in the shared notes. They quote you only when nothing personal is in your words; otherwise the note says that you asked for it, and when.

### How to update

In a terminal, run `claude plugin marketplace update` and then `claude plugin update scribe@scribe`. In a session that is open, `/reload-plugins` loads it. Notes that earlier versions wrote in such folders stay there. On a Mac they are in `~/Library/Application Support/Claude/scratch-workspaces/`, under `.scribe/knowledge/` of each session: move those you want to keep to `~/.claude/scribe/shared/` before you delete the session.

## [0.11.0] - 2026-12-29

**When something new contradicts an old record, scribe settles it instead of asking you.**

### What was wrong

- When a new lesson contradicted a record, scribe asked you, even if you had just said what holds now. The question came at the end of an unrelated answer and did not say who was asking or why.

### How it is fixed

- The background worker decides: a fact by what the evidence shows, a rule or a decision by your latest words. The original is kept in `.scribe/history/` (shared notes: `.history/` in their folder), as with every change.
- A rule that forbids something, or a line that quotes you, is replaced only when you yourself said something else later. Claude's own words are not enough.
- When nothing settles it, the record stays as it is, and Claude tells you once, in one line. You need not answer.
- Only a line for the project's CLAUDE.md still needs your yes. Claude now says that scribe is asking, what happened and what the line would say, and you can answer "yes, but …".

### Also fixed

- An exception goes right after its rule, not to the end of the record.

### Changed

- `/scribe-review` settles such contradictions too, by the code or your later words. If records need no approval in your project, it no longer asks about them.

### How to update

In a terminal, run `claude plugin marketplace update` and then `claude plugin update scribe@scribe`. In a session that is open, `/reload-plugins` loads it.

## [0.10.1] - 2026-12-29

**Passwords and tokens are kept out of notes in more forms, and what you type while Claude is working is learned from too.**

### What was wrong

- The check for credentials missed some forms: a value in JSON such as `"password": "…"`, and one inside your own words that scribe quotes under a memory. Up to 0.10.0 such a value could end up in a note or a memory file. If you gave Claude a password in a chat, search `.scribe/knowledge/`, `~/.claude/scribe/shared/` and the project's memory folder for it.
- Claude Code stores what you type during a long turn in another way, and scribe did not read it.

### How it is fixed

- Both forms are recognised now, and a note that only talks about passwords or tokens is still accepted.
- Messages typed while Claude is working count as your words, like any other.

### Also fixed

- A new fact is not put under a heading such as "Never do this" without asking you.
- Candidates stay on the list after Claude Code has deleted their conversation, and a very short quote no longer counts as evidence.
- A note can no longer be named `map`, `index` or `log`, which hid it, and one that replaces another no longer hides a note of the same name elsewhere.
- Changes that wait for you count as shown only when they were. A problem with `MEMORY.md` no longer adds the same text twice.
- Notes saved with a byte order mark are read, and a `source:` with a line range or an anchor is no longer called broken.
- A link that a repository brings along in place of scribe's log is replaced by a real file.

### Changed

- `pending --drop FILE --items` takes the ids that `pending --review` shows, not numbers, so the background worker cannot shift them.

### How to update

In a terminal, run `claude plugin marketplace update` and then `claude plugin update scribe@scribe`. In a session that is open, `/reload-plugins` loads it.

## [0.10.0] - 2026-12-25

**Session start lists this project's notes, however many shared notes there are.**

### What was wrong

- With many shared notes, a session saw only how many notes its own project had, not their titles. Claude hardly ever opens a note whose title it does not see.
- A lesson close to something in the project's Memory could be refused three times for the same reason. It then stayed in `.scribe/pending/`, and nothing said so.

### How it is fixed

- This project's notes and the shared ones are two lists now, each with up to 9,500 characters of its own. Titles come first, and descriptions get the room that is left. If even the titles are too many, the oldest are left out and a line says how many.
- When a decision in the background is refused, the next try sees the reason and the record it was about. Session start mentions what no try could settle once a day, and `/scribe-review` settles it.

### Changed

- `/scribe-garden` and the log of opened notes are gone. Duplicates are already caught when a note is written, and the log counted only the Read tool, so it could offer a note in use for deletion. To merge two notes, just ask: `/scribe-review` does it, and asks before it deletes one that was never committed. The old files can be deleted: `hits.jsonl` and `garden_last` in `.scribe/`, `.hits.jsonl` and `.garden_last` in `~/.claude/scribe/shared/`.
- `SCRIBE_CATALOG_BUDGET` is now the limit of each list; 9,500 is the default and the most. With many notes a session starts with more text than before, and a lower number makes it shorter.
- The project map (`MAP.md`) is optional: key facts, and where records outside `.scribe/knowledge/` are. Notes need no line on it. A map you have keeps working.

### How to update

In a terminal, run `claude plugin marketplace update` and then `claude plugin update scribe@scribe`. In a session that is open, `/reload-plugins` loads it.

## [0.9.1] - 2026-12-24

**The setup for sharing notes through git is corrected, and Claude handles your notes more carefully.**

### What was wrong

- With the three lines that the README gave for `.gitignore`, git left the notes out too, so notes meant for the team were not committed.
- The short descriptions of the skills did not say clearly when to open them, so Claude sometimes worked with the notes without a skill. It could then read an outdated note and leave it as it was.

### How it is fixed

- The README gives two lines that work, also for several projects inside one repository. If you use the old ones, change them as described under "How to update".
- The descriptions now say when: before Claude searches the notes, and when you ask it to record something. That holds for a project with its own record folders too, and for requests in Korean. When a note no longer fits the code, Claude corrects it on the spot.

### Also fixed

- `/scribe-review` looks for an existing note with the search of `/scribe-search`, so it finds other spellings of the topic too. That search also looks into the subfolders of `.scribe/knowledge/`.
- A change to a rule that forbids something or to your quoted words always waits for your own yes, even if you have said that records need no approval. So does a line for CLAUDE.md that was proposed in the background.
- `/scribe-garden` shows its list first. If you have said that records need no approval, it tidies up at once, but it still asks before it deletes a note that was never committed and could not be brought back.
- `/scribe-garden` finds status claims such as "fixed" in notes in other languages too, not only in English ones.
- When Claude corrects one line of a note, it marks other claims such as "works" that it did not check as "(unverified)", because the new date makes the whole note look checked.

### Changed

- New: [`evals/`](evals/README.md) checks what Claude does with the skills, on invented projects. The search benchmark is now in [`evals/search/`](evals/search/README.md).
- This changelog. It used to be a part of the README.

### How to update

1. In a terminal, run `claude plugin marketplace update` and then `claude plugin update scribe@scribe` (without the first one it says that the old version is the latest). In a session that is open, `/reload-plugins` loads it.
2. If the `.gitignore` of a project has the three old lines (`.scribe/`, `!.scribe/knowledge/`, `!.scribe/knowledge/**`), put these two in their place:

   ```
   **/.scribe/*
   !**/.scribe/knowledge/
   ```

   The notes that git left out so far then show up in `git status`. Look through them before you commit them.

## [0.9.0] - 2026-12-23

Every lesson goes where it works, and wrong records are corrected.

- Why: since 0.8.0 the background worker could only write notes. How you want Claude to work was lost or became a note, a wrong note got a paragraph added instead of being corrected, and half of the extraction calls found nothing, because the model answered the conversation instead of the task.
- The worker picks one place for each lesson: the project's auto memory (only with your own words quoted next to it), a project note, a shared note, or a line in the project's CLAUDE.md, which it only proposes. It corrects records in place and keeps the original in `.scribe/history/`.
- A line for CLAUDE.md, and any change to a rule that forbids something or to your quoted words, waits for your yes: session start shows it, `scribe.py decide` settles it.
- What you typed is told apart from notices, scheduled prompts, pasted text and Claude's own words.
- A conversation is bookmarked from its start, so one that is killed before its tenth turn is found too.
- Text is not read twice (an old conversation that is resumed, a fork), and a running conversation is read once enough is new.
- A call to the same model costs about a third less: nothing is written to the prompt cache, and the long default system prompt is left out. Extraction uses `sonnet` instead of `haiku`, which costs more per slice and finds what `haiku` missed: see [What it costs](README.md#what-it-costs).
- Fixed: one odd answer, one broken transcript or a failing call no longer holds up everything else that waits, and a project folder that cannot be written shows no error at every turn.

## [0.8.1] - 2026-12-22

Automatic notes stay the default; the README now says that the background calls count towards your Claude usage. No code changes.


## [0.8.0]

Notes are written in the background.

- The worker now also decides on its candidates and writes the notes. The conversation is no longer interrupted by a reflect prompt or a pending line; the Stop hook starts the worker every 10 turns instead. See `.scribe/auto_notes.jsonl` for what it did.
- `SCRIBE_AUTO_NOTES=0` brings back the in-session prompt and the approval before writing.
- No longer automatic: adding repo tests, fixing skill files and CLAUDE.md pointers. Run `/scribe-review` for those.

## [0.7.0]

`/scribe-review` works through the pending candidates.

- Each candidate from `.scribe/pending/` is merged into an existing note, rewritten as a new one, or dropped, then taken off the list. `scribe.py pending --review [--limit N]` prints them in full with the closest existing notes; `--drop FILE --items 1,3` removes single candidates.
- The session-start line points to `/scribe-review`, and the reflect prompt mentions waiting candidates.

## [0.6.0]

Incremental background extraction worker, `lint` and `verify`, superseded notes hidden.

- New `PreCompact` and `SessionEnd` hooks spawn `scripts/extract_worker.py` detached (exit 0 at once). A per-session cursor under `.scribe/cursors/` means each run reads only new transcript text turns; tool dumps are skipped. `SCRIBE_WORKER_MODEL` defaults to `haiku`; the child `claude -p` runs with `SCRIBE_WORKER=1`, and every scribe hook exits immediately when that variable is set (no recursion).
- Candidates are verified deterministically before landing in `.scribe/pending/`: `evidence_quote` must be a literal substring of the transcript slice (normalised whitespace only; fabricated quotes are rejected) and `source:` reuses `scribe.py verify` rules. Active notes are never touched; the cursor advances only after a clean run, so a missing `claude` CLI, timeout, runner error or bad JSON retries next trigger (bad JSON three times for one slice skips it). A stale PID lock is recovered.
- The child `claude -p` gets no tools, no MCP servers and no user or project settings, since the transcript it reads can hold untrusted text. A login that depends on `settings.json` (`apiKeyHelper`, `env`) therefore does not reach it; set those variables in the shell.
- `SessionStart` sweeps cursors still behind an existing transcript (crash recovery) and prints one line when pending candidates wait. New `scribe.py pending [--drop FILE | --clear]` lists and clears them. The `Stop` hook is unchanged as the in-session fallback.
- `scribe.py lint` checks note front matter and `scribe.py verify` checks `source:` links; both exit 1 when they find a problem. Search leaves out notes that another note supersedes (`--include-superseded` shows them) and falls back to a conservative fuzzy match.

## [0.5.2]

Moved to github.com/hyunjae-labs/scribe; install with `/plugin marketplace add hyunjae-labs/scribe`. No code changes.


## [0.5.1]

The reflect prompt reaches long sessions.

- Why: every SessionStart reset one turn counter shared by all sessions of a project, and Claude Code runs SessionStart again when it compacts or resumes a conversation. A two-day session whose turns were an hour or two long compacted six times, never counted past 11, and was reviewed once. In a project with several sessions open, a new session reset the others' count, and the prompt came in whichever session ended the tenth turn.
- Each session now has its own count in `.scribe/turns/`. A new conversation (startup, `/clear`) starts it over, a resume keeps it, and a compaction keeps it and brings the reflect prompt at the next turn end, with a line to read the summary's list of user messages. The old `.scribe/turn_count` is removed at session start.

## [0.5.0]

Note triggers removed.

- Why: in three days of real use they matched about a dozen tool calls and caught one real mistake, an unquoted `echo` of equals signs in zsh that would only have cost a retry. The rest matched text inside scripts, notes and records rather than real commands, and the blocks interrupted work. scribe keeps a feature only if it is useful.
- The PreToolUse hook now runs on Read only, to log a Read of a note as a use. Session start lists notes newest first again, the reflect prompt no longer lists this session's hits, and `/scribe-garden` no longer proposes promotions.
- Old `triggers:`, `enforce:` and `fix:` lines in notes are ignored, and an old `.scribe/triggers.json` can be deleted.

## [0.4.0]

Three layers on top of the reflect loop.

- Find: the project map (`.scribe/knowledge/MAP.md`) comes first at session start; `/scribe-search` searches spelling variants together and re-checks status claims.
- Stop: notes can carry `triggers:`; a PreToolUse hook warns on a matching tool call, or blocks it with the fix (`enforce: block`), and suggests the block when a warning repeats.
- Measure and tidy: hits logs; notes hit in the last 30 days rise to the top of the session-start list; the reflect prompt lists this session's hits; monthly `/scribe-garden` merges duplicates, re-checks status claims, and proposes notes to prune or promote.

## [0.3.0]

First public release: reflect every 10 turns, route findings, list note titles at session start.

