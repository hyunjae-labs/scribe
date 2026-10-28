# scribe

**Agentic Skill Improve Loop** — Claude Code plugin that reflects on every 10th response and routes new findings to the right place: personal Memory, project Knowledge, a one-line CLAUDE.md pointer, a repo test, or a skill fix.

Inspired by ASIL (Agentic Skill Improve Loop). 1:1 fork with `.asil/` → `.scribe/` renaming.

---

## What it does

Two hooks, one skill:

1. **SessionStart hook** — Resets the turn counter. Knowledge injection is disabled since 0.1.2: injecting every note grew past 200KB and front-loaded every session, so notes are found on demand (search, or the project's own index). What every session must know goes into CLAUDE.md as one line.
2. **Stop hook** — Counts turns. Every 10th turn, injects a `[SCRIBE] Reflect...` prompt asking Claude whether anything from the last turns should be recorded, and where. If nothing fits → Claude responds `"Nothing to record."` and moves on.
3. **`/scribe-review` skill** — Triggered by the reflect prompt (or invoked manually). Follows the project's own record rules (CLAUDE.md / AGENTS.md) when it has them, searches before writing so an existing note is updated instead of duplicated, checks status statements before bumping `updated:`, and asks before writing unless the user or the project says records need no approval.

---

## Install

Add the marketplace to `~/.claude/settings.json`:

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

Then in Claude Code:

```
/plugin install scribe@scribe
/reload-plugins
```

---

## Routing rules

If the project's CLAUDE.md or AGENTS.md says where records go, that wins; the table gives the defaults.

| Destination | What goes there | Read when |
|---|---|---|
| **Memory** (personal, Claude Code auto-managed) | User corrections of how Claude works, reports or asks; preferences; context not derivable from code | Built into Claude Code |
| **Knowledge** (git-tracked; the project's record folders, default `.scribe/knowledge/`) | Domain pitfalls, time-saving techniques, architectural decisions | Only when searched |
| **One line in CLAUDE.md** (and AGENTS.md) | Something every session must know, pointing to its note | Every session |
| **Repo test** | A technical mistake that recurred although a note existed | Every test run |
| **Skill file** | A fix for a skill that gave a wrong result | When the skill runs |

**No duplication.** Personal corrections never go to knowledge. Domain rules never go to memory. Link instead of copying.

---

## Runtime artifacts (per-project)

When scribe runs in any project, it creates:

```
<project-root>/
└── .scribe/
    ├── knowledge/*.md   ← git-tracked team knowledge
    ├── hook.log         ← hook execution log
    └── turn_count       ← Stop hook counter
```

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

---

## Plugin layout

```
scribe/
├── .claude-plugin/
│   ├── marketplace.json
│   └── plugin.json
├── hooks/
│   ├── _scribe_paths.py    ← shared path resolver
│   ├── session_start.py    ← resets the turn counter (injection disabled since 0.1.2)
│   ├── stop.py             ← counts turns, injects reflect prompt every 10
│   ├── run-hook.cmd        ← cross-platform wrapper (Windows + Unix)
│   └── hooks.json          ← Claude Code hook registration
└── skills/
    └── scribe-review/
        ├── SKILL.md
        └── templates/
            └── knowledge.md
```

---

## License

MIT
