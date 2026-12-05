# Review-feedback rounds

One entry per round of the self-improvement loop (`.claude/rules/review-feedback.md`), newest
last. Every count comes from `scripts/check_review_feedback.py --digest` on the named commit.

## 2026-12-04: round 1, the seed

Window: PRs #14 to #64 (bot comments and reviews read from GitHub on 2026-12-04, one scratch
script over the issue comments, inline comments and reviews of each PR, filtered to the three
bot logins). Logged: every bot silence (CodeRabbit's "review limit reached" notice, CodeAnt's
"skipping" notice for more than 100 files, Bugbot not starting), CircleCI's missing status on
the three newest PR heads, the CodeAnt footer findings on #62 and #63 (the owner kept the
lines), CodeRabbit's failing footer check, and the Bugbot finding fixed on #29. Other bot
findings on #16 to #63 (about 120 inline comments) are not logged yet, because their verdicts
are not recorded in one place; the next round adds them from each PR's review log, as
`unknown` where none is recorded.

Digest (`.venv/bin/python scripts/check_review_feedback.py --digest`, commit `7a37618`):

```
review-feedback: 52 lines OK
52 observations over 26 PRs (all dates)
  bugbot: absent:n/a 3, finding:valid-fixed 1
  circleci: absent:n/a 3
  codeant: finding:owner-ruling 12, skip:n/a 7
  coderabbit: finding:unknown 12, limit:n/a 14
5 triggers fired
  recurring-false-positive: codeant/topic:footer-exemption (12 lines; #62, #63)
  bot-not-reviewing: bugbot (3 lines; #32, #44, #61)
  bot-not-reviewing: circleci (3 lines; #62, #63, #64)
  bot-not-reviewing: codeant (7 lines; #19, #20, #22, #23, #26, #31, #36)
  bot-not-reviewing: coderabbit (14 lines; #14, #15, #22, #23, #24, #28, #29, #31, #32, #35, #36, #61, #62, #64)
```

| Trigger or pattern | Fired on | Decision |
|:--|:--|:--|
| Recurring false positive | `codeant`, topic `footer-exemption`: 12 lines on #62 and #63 | Refine after PR #63 merges: #63 already adds a "Not a finding" clause for the ADR-0021 footer line to CodeAnt's `circleci-is-the-only-ci` rule. The #62 findings fired on prose about the ruling in `.claude/project-memory.md`, which that clause does not cover, so the next round adds the same clause to `public-repository-hygiene`, then measures the count on the PRs after it (`--since`). Not done here, to keep off #63's lines. |
| Same pattern, not a trigger | `coderabbit` check `no-session-links-or-tool-footers` failed on 12 PRs (#18 to #61) | Logged `unknown`: the check was right under the rules of the time, and the owner accepted the footer only on 2026-12-04. #63 rewrites this check for the ADR-0021 footer line; the next round compares it before #63's merge day (`--until 2026-12-05`) and after it (`--since 2026-12-06`). |
| Bot not reviewing | `coderabbit` `limit`: 14 PRs from #14 to #64 | The free plan's review limit. A config change cannot fix it. For the owner: a paid plan, or accept that the pre-PR review, CodeAnt and Bugbot carry the line review. Add a gotcha to the project memory once PR #62 merges. |
| Bot not reviewing | `codeant` `skip`: 7 PRs (#19, #20, #22, #23, #26, #31, #36) | CodeAnt skips a PR of more than 100 changed files; each of these carried bulk generated files (mostly wiki re-ingests). Keep a re-ingest in its own PR, apart from code, so the code PR still gets reviewed. Project memory line once PR #62 merges. |
| Bot not reviewing | `bugbot` `absent`: #32, #44, #61 | Bugbot did not start within its wait window. Nothing to change yet; watch the count. |
| Bot not reviewing | `circleci` `absent`: #62, #63, #64 | No status or check run on any head; the interim merge gate stands (`AGENTS.md`, section 12). Logged per PR only from this round on. |

Refinement made in this round: `.cursor/BUGBOT.md`, Bugbot's first rule file. It points
Bugbot at the logic that moves a number, where its one real catch (#29) was. Its "Not
findings here" list is precautionary: the log holds no Bugbot false positives yet.

Next round: from 2026-12-05 (`--since 2026-12-05`). #62 and #63 merged on 2026-12-05, so its project memory lines and the CodeAnt clause are now unblocked.
