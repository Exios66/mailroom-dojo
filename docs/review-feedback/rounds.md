# Review-feedback rounds

One entry per round of the self-improvement loop (`.claude/rules/review-feedback.md`), newest
last. Every count comes from `scripts/check_review_feedback.py --digest` on the named commit.

## 2026-12-04: round 1, the seed

Window: PRs #14 to #64 (bot comments and reviews read from GitHub on 2026-12-04, one scratch
script over the issue comments, inline comments and reviews of each PR, filtered to the three
bot logins). Logged: the bot silences and the findings whose verdict is recorded (the CodeAnt
footer findings on #62 and #63, which the owner kept, and the Bugbot finding fixed on #29).
Other bot findings on #16 to #63 (about 120 inline comments) are not logged yet, because
their verdicts are not recorded in one place; the next round adds them from each PR's review
log, as `unknown` where none is recorded.

Digest (`.venv/bin/python scripts/check_review_feedback.py --digest`, on this round's branch):

```
44 observations over 20 PRs
  bugbot: absent:n/a 3, finding:valid-fixed 1
  circleci: absent:n/a 3
  codeant: finding:owner-ruling 12, skip:n/a 7
  coderabbit: limit:n/a 18
5 triggers fired
```

| Trigger | Fired on | Decision |
|:--|:--|:--|
| Recurring false positive | `codeant`, topic `footer-exemption`: 12 lines on #62 and #63 | Refine after PR #63 merges: #63 already adds a "Not a finding" clause for the ADR-0021 footer line to CodeAnt's `circleci-is-the-only-ci` rule. The #62 findings fired on prose about the ruling in `.claude/project-memory.md`, which that clause does not cover, so the next round adds the same clause to `public-repository-hygiene` (and checks CodeRabbit's matching custom check), then measures the count on the following PRs. Not done here, to keep off #63's lines. |
| Bot not reviewing | `coderabbit` `limit`: 18 PRs from #14 to #64 | The free plan's review limit; CodeRabbit gave no line review on most PRs. A config change cannot fix it. For the owner: a paid plan, or accept that the pre-PR review, CodeAnt and Bugbot carry the bot review. Add a line to the project memory's gotchas once PR #62 merges. |
| Bot not reviewing | `codeant` `skip`: 7 PRs (#19, #20, #22, #23, #26, #31, #36) | CodeAnt skips a PR of more than 100 changed files; each of these carried bulk generated files (mostly wiki re-ingests). Keep a re-ingest in its own PR, apart from code, so the code PR still gets reviewed. Project memory line once PR #62 merges. |
| Bot not reviewing | `bugbot` `absent`: #32, #44, #61 | Bugbot did not start within its wait window. Nothing to change yet; watch the count. |
| Bot not reviewing | `circleci` `absent`: #62, #63, #64 | No status or check run on any head; the interim merge gate stands (`AGENTS.md`, section 12). Logged per PR only from this round on. |

Refinement made in this round: `.cursor/BUGBOT.md`, Bugbot's first rule file, which points it
at the logic that moves a number (where its one real catch, on #29, was) and keeps it off
generated files and prose about the session-link rules.
