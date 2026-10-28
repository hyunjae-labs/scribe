# scribe

**Agentic Skill Improve Loop** — Claude Code plugin that reflects on every 10th response and routes new findings to the right place: personal Memory or team Knowledge.

Inspired by ASIL (Agentic Skill Improve Loop). 1:1 fork with `.asil/` → `.scribe/` renaming.

---

## What it does

Two hooks, one skill:

1. **SessionStart hook** — Reads every `.md` file in `<project>/.scribe/knowledge/` and injects them into Claude's context. Team knowledge is shared via git; every teammate starts the session with the same baseline.
2. **Stop hook** — Counts turns. Every 10th turn, injects a `[SCRIBE] Reflect...` prompt asking Claude to decide whether anything from the last few turns belongs in personal Memory or team Knowledge. If nothing fits → Claude responds `"Nothing to record."` and moves on.
3. **`/scribe-review` skill** — Triggered by the reflect prompt (or invoked manually). Checks existing knowledge for staleness first, then routes new content with strict deduplication rules between Memory and Knowledge.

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

## Memory vs Knowledge — routing rules

| | Memory (personal, Claude Code auto-managed) | Knowledge (`.scribe/knowledge/`, git-tracked) |
|---|---|---|
| **What** | User corrections, preferences, working style, session-specific context | Domain pitfalls, time-saving techniques, architectural decisions |
| **Audience** | This user only | The whole team |
| **Lifecycle** | Auto-managed by Claude Code | Curated via `/scribe-review`, version-controlled |
| **Injected when** | Built into Claude Code | SessionStart hook |

**No duplication.** Personal corrections never go to knowledge. Domain rules never go to memory.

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
│   ├── session_start.py    ← reads .scribe/knowledge/, injects context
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
