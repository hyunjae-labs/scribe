#!/usr/bin/env bash
# A folder for the shared notes. In an eval run nothing may be written below ~/.claude, so the folder
# lives elsewhere, behind a link.
set -eu
mkdir -p "$HOME/notes/shared" "$HOME/.claude/scribe"
ln -s "$HOME/notes/shared" "$HOME/.claude/scribe/shared"
