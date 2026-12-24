---
name: scribe-garden
description: >-
  Monthly upkeep of scribe notes, shared and this project's: merges duplicates, re-checks status claims
  against the code, and proposes pruning notes that no session opened in 60 days. Use once a month, when the
  session-start list says the notes were not gardened for a month, or when the user asks to clean up, tidy or
  prune the notes. "clean up the notes", "merge the duplicate notes", "노트 정리해 줘", "겹치는 노트 합쳐 줘",
  "오래된 노트 지워 줘".
allowed-tools:
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/scribe.py" *)
  - Read(~/.claude/scribe/shared/**)
---

# /scribe-garden

You propose, the user decides: nothing is written, merged or deleted before they approve your list
(Step 3 names the one exception). A user in a hurry wants a short list, not changes made without one.

## Step 1: Get the report
```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/scribe.py" --project "${CLAUDE_PROJECT_DIR}" garden --status-words '<word>|<word>|<word>'
```
(`python` where `python3` is missing.) The report only reads. Its sections: possible duplicates,
status claims to re-check, prune candidates, project map.
By itself it spots status claims only by English words ("fixed", "works", "not yet") and versions.
Give `--status-words` the words for the same claims in every other language the notes are written in;
leave the option out only when all notes are in English.

The prune candidates come from the hits logs that the PreToolUse hook writes when a note is Read:
`.scribe/hits.jsonl` for this project's notes and `<shared folder>/.hits.jsonl` for shared notes.
A Read of a note counts as a use. Pruning is judged only once the logs are 60 days old.

## Step 2: Make the list — read before you propose
1. **Duplicates**: read both notes. Only notes that say the same thing are merged; related but different
   ones stay apart.
2. **Status claims**: check each listed line against the code or the environment now. A wrong one is
   corrected, and one you cannot check is marked "(unverified)". The report lists at most three lines of
   a note, and the new `updated:` date makes the whole note look checked: check its other claims too.
3. **Prune candidates**: read each one and propose one of: delete it (git keeps it only if it was
   committed: when `git log --oneline -- <file>` prints nothing, say that it is gone for good),
   move a shared note to `<shared folder>/archive/` (no longer listed, still greppable), or keep it
   (say why).
4. **Project map**: when missing, draft it from `${CLAUDE_PLUGIN_ROOT}/skills/scribe-review/templates/map.md`;
   otherwise add the notes that are not on it and drop lines that name a missing note. Keep it under about
   1,500 characters, since session start cuts the rest.

## Step 3: Ask once, then apply
Show the user one list with one line per change: what, which note, why. Apply what they approve —
or apply directly if the user or the project instructions say records need no approval. Even then, ask
before you delete a prune candidate that was never committed: nothing brings it back.

- Set `updated:` to today in every note you change.
- To merge, keep the clearer name and combine the facts, with every `**Source:**` line. Delete the other
  file, then grep for its name and fix the links (MAP.md, CLAUDE.md and AGENTS.md pointers, Source lines).

## Step 4: Record the run
```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/scribe.py" --project "${CLAUDE_PROJECT_DIR}" garden --done
```
This stamps today's date, so the session-start reminder stays away for a month, and drops log lines
older than a year. Report in one line: merged N, corrected N, pruned N.
