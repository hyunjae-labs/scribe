---
name: scribe-review
description: Review the current session and route new findings to Claude Code Memory (personal corrections/preferences) or team Knowledge (.scribe/knowledge/, shared via git). Triggered by the [SCRIBE] reflection prompt injected every 10 turns by the Stop hook, or invoked manually when something worth recording surfaces mid-conversation.
---

# /scribe-review

## Step 0: Note today's date
Today's date is already in the [SCRIBE] prompt that triggered this review.
Use it for `updated:` fields and staleness judgment. Do NOT run `date` — it's already provided.

---

## Step 1: Review existing knowledge for staleness
The knowledge files were already injected at session start — they're in your context.
Before writing anything new, scan what's already there:
- Does any entry reference code, paths, or APIs that may have changed?
- Does any entry contradict what you observed in this session?

If stale → update or remove the outdated content first. Set `updated:` to today.
A memory that was true last month may be wrong now. Trust what you observe now over what's written.

---

## Step 2: Route new content
Two separate destinations — do NOT duplicate between them:

→ Claude Code Memory (personal)
  - User corrected your approach or behavior
  - User has a preference or working style worth remembering
  - Project context that is specific to this user's session

→ Team Knowledge (shared via git, injected at session start)
  - A pitfall the team will likely hit (not obvious from reading code/docs)
  - A technique that saves significant time
  - An architectural decision future team members should understand

  Do NOT write here:
  - Personal corrections (those go to memory)
  - Things derivable from reading code or docs
  - One-time task details

---

## Knowledge file format
Use the template at `skills/scribe-review/templates/knowledge.md` — fill in `{{placeholders}}`.
Replace `{{today}}` with the date from the [SCRIBE] prompt.

If the topic already exists in your context → edit that file, update the `updated:` date.
Only create a new file for topics not in your current context.

Write new files to `.scribe/knowledge/<slug>.md` at the project root.
