# Bugbot rules for mailroom-dojo

Cursor Bugbot reads this file on every review. Its findings are claims the author verifies,
not orders (`.claude/rules/pr-flow.md`, step 5). Each finding handled on a PR is logged in
`docs/review-feedback/observations.jsonl`, and this file is refined from that log on the
regular review-feedback round (`.claude/rules/review-feedback.md`, ADR-0023). Change it only
through such a round, or with a cited reason in the PR.

## Where to look hardest

Bugbot's one real catch so far (PR #29) was a counting bug: a resample that counted the same
cells twice. Spend the review on logic that moves a number:

- **Scores and counts** (`packages/dojo/`, `packages/labels/`): double counting, a partition
  that does not partition, an off-by-one in a cutoff, a rate without its sample size, ties
  broken the wrong way, a held-out or test row feeding a fit or a threshold.
- **Label tiers**: anything that lets a value read as gold outside a signed gold gate round
  (ADR-0011, ADR-0012), or pools silver into a headline number.
- **The run record** (`packages/record/`): a path that rewrites, reorders or deletes events,
  seals or blobs; a hashing input that is not deterministic (dict order, floats, time).
- **Tests**: a test that cannot fail, writes outside `tmp_path`, depends on test order or
  wall-clock time, or calls a real model or the network.

## Not findings here

Precautionary: the log holds no Bugbot false positives yet, so these come from the other
bots' noise and the repository's rules. A round removes or sharpens them on the evidence.

- Style that ruff, mypy `--strict` (on the packages it covers) or codespell already enforce.
- Generated files: wiki pages under `knowledge/sources/`, `knowledge/entities/`,
  `knowledge/concepts/`, `knowledge/_meta/index.md`, `knowledge/_meta/graph/`, and reports
  under `docs/reports/`. Flag a hand edit to them, not their content, except a secret, a real
  token, real document text, a person's name, a local machine path or a session link in them,
  which is always a finding.
- Prose that describes the session-link rules or an owner ruling about them. A real link to
  the Claude site, a session trailer or a tool footer in a tracked file is still a finding.

## How to report

Name the file, the line and a concrete failing input. One finding per defect.
