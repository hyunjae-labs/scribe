---
name: korean-filename-nfd-nfc
description: macOS hands out Korean and accented file names in NFD; normalize to NFC before comparing
type: pitfall
domain: filesystem
updated: 2026-11-08
---

A file created on macOS can arrive with its name in Unicode NFD (decomposed) while the same text typed on Linux is NFC, so string comparison or a dict lookup misses it.

**Why:** HFS+/APFS store names decomposed; Korean syllables are split into jamo sequences.
**How to apply:** Call `unicodedata.normalize("NFC", name)` on both sides before comparing, hashing, or indexing file names.
