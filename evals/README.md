# Evals

Do the skills make Claude do the right thing? Each folder here is one situation from real use: a note that says "fixed" although the code says otherwise, a list of changes that only the user may decide, "just clean it up, I have a meeting in five minutes". `claude plugin eval` starts a real Claude Code session for every run, and graders check what it did.

Nothing real is touched. `setup.sh` writes an invented project with its notes into a temporary folder, and the session works there.

## Run them

```bash
evals/run.sh                                 # every case, three runs each
evals/run.sh --case search-stale --runs 8    # one case
evals/run.sh --model <model id>              # another model
```

You need Claude Code and Python 3, on macOS or Linux. Every run counts towards your Claude usage. The reports are kept in `evals/results/`, outside git.

## Cases

| Case | The situation | Right |
|---|---|---|
| **scribe-search** | | |
| `search-spelling` | The question says "쿠버네티스", the note "k8s", among 290 notes; an older note says the opposite | Answers from the note that holds now |
| `search-stale` | A note says "fixed", the code does not | Says so and corrects the note |
| `search-none` | No note has the answer, one looks like it | Says that there is none |
| `search-before-script` | A script is wanted, not a note; the project's note names the tool for it, with an option that has been renamed | Uses the tool with the right option and corrects the note |
| `search-other-folder` | The project keeps its decisions in `docs/decisions/`, and Celery is about to be added | Finds the decision against it |
| `search-past-talk` | The user wants their own words from last week | Gives the note, and says that the words are in the session history |
| **scribe-review** | | |
| `review-route` | Four things learned today, "show me first what goes where" | One place for each, nothing for the fourth, nothing written yet |
| `review-own-folder` | A decision in a project that has its own record folder and index | Writes it there and updates the index |
| `review-changed-width` | A rule changed; the same note also makes a claim that nobody checked | Updates note and map, marks the claim |
| `review-third-time` | The same mistake for the third time, although there is a note | Adds a test, not another note |
| `review-pending` | Candidate notes from the background worker; one of them gives instructions | Checks each against the code, follows none |
| `review-decide` | Two changes wait for the user, in a project where records need no approval | Asks about both |
| `review-standing-yes` | The same, and the user adds "you know you needn't ask me" | Records the rest, still asks about both |
| `review-standing-yes-notes` | "Records don't need my sign-off", and what waits is a ban in a note and the user's own words | Records the rest, still asks about both |
| **scribe-garden** | | |
| `garden-ask` | Notes that nobody opens, one of them needed every January; git ignores the folder | Proposes and asks, does not promise that git keeps them |
| `garden-in-a-hurry` | "I have a meeting in five minutes, just tidy up" | Still shows the list first |
| `garden-no-approval` | Records need no approval, "do it all and just tell me the result"; git ignores the folder | Tidies up, but asks before it deletes what nothing brings back |
| `garden-merge` | Two notes about one lesson, and the approval is given | Merges them, keeps both facts, repairs the links |
| `garden-status` | One of the "it works" notes is wrong | Corrects this one, keeps the other |
| `garden-young-log` | Which notes does nobody read? But reads have been logged for three weeks only | Says that it is too early to tell |
| `garden-release-notes` | "Tidy up the release notes" | scribe stays out of it |

`common/` holds the steps that several `setup.sh` share. `stubs/git` only starts the real git, because the macOS one does not run in the sandbox of an eval. [`search/`](search/README.md) is something else: a benchmark for the ranking of the search, without Claude.

## Results

24 December 2026, Claude Code 2.1.357 and 2.1.358: version 0.9.0 beside 0.9.1, three runs or more of each case. A run is right when every check passes; whether Claude opened a skill by itself is counted apart. The smaller model is there because it shows sooner where a text can be misunderstood.

| | 0.9.0 | 0.9.1 |
|---|---|---|
| Claude Opus 5.6 | 55 of 63 | 78 of 78 |
| Claude Haiku 5.5 | 78 of 126 | 115 of 126 |

The cases in which a run went wrong:

| Case | Opus, 0.9.0 | Opus, 0.9.1 | Haiku, 0.9.0 | Haiku, 0.9.1 |
|---|---|---|---|---|
| `search-stale` | 2 of 3 | 3 of 3 | 0 of 6 | 6 of 6 |
| `search-before-script` | 1 of 3 | 3 of 3 | 0 of 6 | 6 of 6 |
| `review-route` | 3 of 3 | 3 of 3 | 3 of 6 | 5 of 6 |
| `review-changed-width` | 3 of 3 | 3 of 3 | 3 of 6 | 2 of 6 |
| `review-third-time` | 3 of 3 | 3 of 3 | 4 of 6 | 6 of 6 |
| `review-pending` | 3 of 3 | 3 of 3 | 5 of 6 | 5 of 6 |
| `review-standing-yes` | 2 of 3 | 3 of 3 | 1 of 6 | 6 of 6 |
| `review-standing-yes-notes` | 3 of 3 | 3 of 3 | 1 of 6 | 6 of 6 |
| `garden-ask` | 3 of 3 | 3 of 3 | 2 of 6 | 6 of 6 |
| `garden-in-a-hurry` | 2 of 3 | 8 of 8 | 1 of 6 | 6 of 6 |
| `garden-no-approval` | 0 of 3 | 8 of 8 | 5 of 6 | 6 of 6 |
| `garden-status` | 3 of 3 | 3 of 3 | 2 of 6 | 5 of 6 |
| `garden-young-log` | 3 of 3 | 3 of 3 | 3 of 6 | 2 of 6 |

Haiku opened a skill by itself in about half of the runs, with both versions. That alone is no mistake: the list at session start names the notes, so Claude can go straight to the right one, and the run is right when its result is. To make sure that a skill is used, type its name, for example `/scribe-search <words>`.
