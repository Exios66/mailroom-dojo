# Review feedback

The data behind the self-improvement loop (`.claude/rules/review-feedback.md`, ADR-0023):
what each review bot, the pre-PR reviewer, CI and the owner flagged on our pull requests, what
was done about it, and the agent mistakes that got through. A regular round reads it and
refines the bot rules, the reviewer's lessons and the project memory.

| File | What it holds | Written by |
|:--|:--|:--|
| `observations.jsonl` | One line per signal, append-only, oldest first | The agent handling the PR, or the round that catches up the log |
| `rounds.md` | One entry per review round: digest counts, triggers, decisions, the PR that carries the changes | The agent running the round |

Check the log with `make review-feedback` (or
`.venv/bin/python scripts/check_review_feedback.py --digest` for counts and triggers);
`tests/test_review_feedback.py` checks it on every `make test`; `--since` and `--until` narrow
the digest to a window of dates. `.gitattributes` gives the log the union merge driver, so a
local merge of two branches that each append lines keeps both sides' lines.

## A line of `observations.jsonl`

```json
{"date": "2026-12-04", "pr": 29, "head": "", "source": "bugbot", "kind": "finding", "rule": "", "topic": "calibration-double-count", "verdict": "valid-fixed", "fix": "7039821", "note": "Resample counted cells twice; fixed by resampling from counted tiers only"}
```

| Field | Values |
|:--|:--|
| `date` | `YYYY-MM-DD`: when the signal appeared (the PR's creation date when only that is known) |
| `pr` | The pull request number |
| `head` | The PR head the signal was about, a 7 to 12 character lowercase sha, or empty when not known |
| `source` | `coderabbit`, `codeant`, `bugbot`, `circleci`, `pre-pr-reviewer`, `adversarial-reviewer`, `first-pass-reviewer` (the Sonnet first pass, once PR #72's design is built), `owner` or `agent` |
| `kind` | `finding`; `limit` (the bot hit a usage limit), `skip` (the bot skipped the PR), `absent` (it never ran or posted no status), these three only for a bot or `circleci`; `mistake` (an agent mistake; only with `source: agent`) |
| `rule` | The bot's rule id where it names one (a CodeAnt rule id, a CodeRabbit custom check in kebab case), or the repository rule an agent mistake broke (`pr-flow`; required on a `mistake` line); empty otherwise |
| `topic` | A short kebab-case name for what the signal is about, reused across lines so they group (`footer-exemption`, `large-pr-skip`) |
| `verdict` | `valid-fixed` (needs `fix`), `valid-deferred`, `invalid`, `duplicate`, `owner-ruling` (contradicts an owner ruling or accepted ADR), `unknown` (not recorded; never guessed), `n/a` (for `limit`, `skip` and `absent`) |
| `fix` | The short sha of the commit that fixed it, or empty |
| `occurrence` | Optional: 2 or more, only on a valid separate instance of a finding whose other fields equal an earlier line's; leave it out on the first |
| `note` | At most 200 characters, in our own words: no bot or model text, document text, names, handles, secrets, paths or links (the checker refuses URLs, bare hosts with a path, session ids and email addresses) |

One line per finding the bot posted (each inline comment), and one line per bot per PR for a
limit, skip or absence. A repeat of a line, in any key order or spacing, is an error, unless it is a valid separate
instance: give the second and later instances `"occurrence": 2`, 3 and so on (owner ruling,
2026-12-05). A second wording of a finding
already logged is appended with the verdict `duplicate`, so it is not counted twice; an existing
line is never edited.
