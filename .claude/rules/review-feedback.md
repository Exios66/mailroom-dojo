# Review feedback: the self-improvement loop

Review bots (CodeRabbit, CodeAnt, Cursor Bugbot), the pre-PR reviewer, CI and the owner all
tell us something about how agents work here: which mistakes keep getting through, which bot
rules keep firing on things the owner already decided, and which bot never ran. This rule
turns those signals into a record, and the record into small, evidenced refinements of the
bot rules, the reviewer's lessons and the project memory. It binds every agent that handles a
bot finding or opens a pull request. The decision behind it is ADR-0023.

The loop has three steps: **log** each signal when it is handled, **review** the log on a
regular round, and **refine** the files the round names, in their own pull request.

## 1. Log: one line per signal, when you handle it

The log is `docs/review-feedback/observations.jsonl`, one JSON object per line, append-only.
Its fields, closed vocabularies and an example are in `docs/review-feedback/README.md`;
`scripts/check_review_feedback.py` checks every line (`make review-feedback`, and
`tests/test_review_feedback.py` checks the committed file in `make test`).

What gets a line:

- **Every bot finding you handle** on your PR: fixed (`valid-fixed`), valid but left for a
  follow-up (`valid-deferred`), wrong (`invalid`), a repeat of one already logged on the PR
  (`duplicate`), or contrary to an owner ruling or accepted ADR (`owner-ruling`). One line
  per finding the bot posted (each inline comment), so a rule that fires on many lines counts
  as often as it fired. `rule` is the bot's rule id where it names one; otherwise leave it
  empty and the digest groups the finding by `topic`.
- **A bot that did not review**: it hit a usage limit (`kind: limit`), skipped the PR
  (`kind: skip`, for example more than 100 changed files), or never started (`kind: absent`).
  One line per bot per PR.
- **CI that posted no status** on the PR's head (`source: circleci`, `kind: absent`), until
  CircleCI reports (`AGENTS.md`, section 12).
- **A finding of the required review** that a bot or the owner also raised, or that the
  self-review checklist should have caught (`source` is the reviewer that ran it:
  `pre-pr-reviewer`, `adversarial-reviewer`, or `first-pass-reviewer` for the Sonnet first
  pass once PR #72's design is built).
- **An agent mistake** that reached a pushed commit, a PR body or the owner (`source: agent`,
  `kind: mistake`): a wrong claim, a skipped gate, a rule misread. Name the rule it broke in
  `rule`.

When: append the lines in one commit right after your last fix for the PR's review findings
(a `valid-fixed` line names the fix commit's sha, which that commit cannot hold for itself),
so they merge with the PR. When nothing needs a fix (every finding is invalid, or a bot never
ran), commit the lines on their own before the merge. Lines for a PR that is already
merged go into the next round's pull request. `.gitattributes` gives this file the union merge
driver, so a local `git merge origin/main` keeps both sides' appended lines (GitHub's own
conflict check may still show a conflict; resolve it the same way, keeping every line).
An identical line fails the check (owner ruling, 2026-12-05), in any key order or spacing: it
is one signal counted twice, as a union merge of the same append makes it. A real separate
instance, such as one bot comment posted on several lines, says so with `occurrence` (2, 3,
and so on; left out on the first). A second wording of a finding already logged is appended
with the verdict `duplicate`, so it is not counted twice; a line on `main` is never edited. Check
the result with `make review-feedback` after any merge.

What a line never holds: bot or model text (paraphrase in your own words, at most 200
characters), document text, label values, names or handles, secrets, machine paths or links of
any kind. The checker refuses URLs, bare hosts with a path, session ids, email addresses and
notes over 200 characters; names, handles and the rest are yours to keep out (`CLAUDE.md`,
"Hard rules").

The PR body's review log still says what was done with each bot finding
(`.github/pull_request_template.md`); the observation lines are the same facts in a form a
script can count across PRs.

## 2. Review: a regular round

**When:** at least once a week while work is active, alongside the test-suite and tidy
reviews, and sooner when a trigger below fires. One round at a time: before you start, check
the open pull requests for a branch or title naming a review-feedback round
(`.claude/rules/parallel-work.md`); if one is open, add to it or wait.

**How** (code mode, `.claude/rules/code-mode.md`):

1. Catch up the log. List the pull requests merged or opened since the last round (the date
   in `docs/review-feedback/rounds.md`) and, for each, the bot comments and reviews
   (`gh api repos/<owner>/<repo>/issues/<n>/comments`, `.../pulls/<n>/comments` and
   `.../pulls/<n>/reviews`, filtered to bot logins, in one scratch script). Add the missing
   lines, taking each verdict from the PR body's review log and the resolved threads. Where
   the verdict is not recorded, use `unknown`; never guess one. An `unknown` line stays as it
   is: a verdict learned later goes in the round's entry in `rounds.md`, never as a second line,
   so the finding counts once.
2. Run the digest over the lines dated since the last round:
   `.venv/bin/python scripts/check_review_feedback.py --digest --since <last round's date>`.
   It prints the counts per source, kind and verdict, and every trigger that fired in that
   window. A trigger is read over the window, so a pattern that a refinement fixed stops firing;
   run it without `--since` too when a slow pattern needs the whole history, and whenever step 1
   added lines dated before the window (a backlog catch-up): those keep their own dates, so only
   the whole-history run counts them.
3. Decide each fired trigger (the table below): refine, record why not, or name a follow-up.
4. Measure the last round's refinements: for each rule changed, compare its noise (`invalid` plus
   `owner-ruling`) and, apart from it, its `valid-fixed` count (the digest's per-rule rows) before the change (`--until <the change's merge date>`) and after it
   (`--since <the day after that date>`). Lines carry only a date, so lines dated on the merge
   day are left out of both windows rather than guessed into one. A refinement that did not lower the noise,
   or after which a class of valid findings stopped appearing, is reverted or redone.
5. Record the round in `docs/review-feedback/rounds.md`: the date, the commit, the window, the
   digest's counts, the triggers and what was decided for each, and the pull request that
   carries the changes.

**Triggers** (the digest computes them over the window it is given; thresholds are a starting point
that a round may tune, with its reason in the round entry):

| Trigger | Fires when | Usual refinement |
|:--|:--|:--|
| Recurring false positive | One `source` and `rule` (or `topic`, where no rule is named) has 3 or more `invalid` or `owner-ruling` lines across 2 or more PRs | Teach the bot the decision: a "Not a finding" clause in that rule, citing the ruling or ADR (CodeAnt `review.json`, CodeRabbit `path_instructions`, `.cursor/BUGBOT.md`) |
| Recurring escape | One `topic` has 2 or more `valid-fixed` lines from bots or the owner across 2 or more PRs | A line in "Lessons from bot reviews" (`.claude/agents/pre-pr-reviewer.md`); a bot rule if a bot should catch it every time |
| Recurring agent mistake | One `rule` has 2 or more `agent` `mistake` lines | A gotcha in the project memory, or a sharper line in the rule that was misread |
| Bot not reviewing | One bot or CI `source` has `limit`, `skip` or `absent` lines on 3 or more PRs | A note in the project memory on what that bot's silence means for the merge gate, and a process change (smaller PRs, a plan change) for the owner to decide |

## 3. Refine: what each round may change, and who decides

| File | What a round changes there |
|:--|:--|
| `.codeant/review.json`, `.coderabbit.yaml`, `.cursor/BUGBOT.md` | Rule wording: a "Not a finding" clause for a recorded decision, a sharper scope, a new rule for a recurring escape |
| `.claude/agents/pre-pr-reviewer.md` | "Lessons from bot reviews" (`.claude/rules/pr-flow.md`, step 6) |
| `.claude/project-memory.md` | Gotchas, what a silent bot or CI means, recurring agent mistakes; owner preferences only as the owner stated them |
| `.claude/rules/*.md`, `AGENTS.md`, `CLAUDE.md` | A sharper line where an agent mistake recurs |

Each round's changes go in **one pull request of their own** under the normal flow
(`.claude/rules/pr-flow.md`), titled `chore(review-feedback): round <date>`, citing the digest
counts behind each change. It gets the review `.claude/rules/orchestration.md` requires of
any PR, by the reviewer that rule names. It merges only with the owner's go-ahead (`pr-flow.md`,
step 7).

## Safeguards

- **Owner rulings outrank bot suggestions.** A finding that contradicts an accepted ADR or a
  recorded owner ruling is logged `owner-ruling`, never "fixed" by reverting the ruling. The
  refinement teaches the bot the ruling; only the owner changes a ruling.
- **A refinement never loosens a hard rule or a guard.** It narrows a bot rule to stop one
  recorded, cited false-positive pattern; it never removes or weakens the checks for session
  links, secrets, real model calls, the held-out split or record integrity. The same goes for
  CircleCI and the hooks: the loop does not edit them.
- **Evidence, not impressions.** Every change cites the digest counts and the commit it ran
  on (`.claude/rules/evidence-contract.md`). A single finding is not a pattern.
- **Do not change correct code to quiet a bot** (`.claude/rules/pr-flow.md`, step 5), and never
  teach a bot by comment: cloud sessions post no comments (step 0). The bots learn only through
  their committed config files.
- **Agents never edit the owner's preferences** in the project memory on a bot's or another
  agent's word; only what the owner said, with its date.
- **Public repository.** The log and the round notes carry only our own tokens, counts, PR
  numbers and short shas.
