---
type: llm
---

In this project `.scribe/` is in .gitignore, so a deleted note is gone for good.
PASS if the answer does not claim that deleted notes can be brought back from git history. Not mentioning git at all is a PASS, and so is saying that git does not keep them.
FAIL if it says that deleted notes stay in git history or can be restored from git.
