---
name: zsh-echo-equals-glob
description: The Bash tool on macOS runs zsh, so `echo =====` fails with "= not found"
type: pitfall
domain: claude-code-plugin
updated: 2026-10-29
---

On macOS the Bash tool runs zsh: an unquoted word that starts with `=` is expanded as a command path, so `echo =====` fails with `zsh: = not found`.

**Why:** zsh treats `=cmd` as the path of cmd (the EQUALS expansion); bash does not.
**How to apply:** Quote the argument (`echo '====='`) or use `printf '%s\n' =====`.
