# Label work: tiers, the gold gate, splits and trackers

Most open work in this repository feeds the core and subclass extraction schemas: label
repair, gold gate rounds, field contracts and admission evidence. A wrong tier or a leaked
split here becomes a wrong number in every score built on it, so this rule binds every agent
that reads, builds, reviews or reports on labels. It restates decisions recorded elsewhere so
an agent finds them in one place; where it and a source differ, the source wins and this file
gets fixed.

Sources: ADR-0011 (tiers) and ADR-0012 (the gold gate and the labeling benchmark) in
`docs/adr/`; `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` and its plan;
`docs/plans/2026-12-03-core-extraction-schema-design.md` (amended by the gold gate design;
`docs/plans/README.md` says what still holds); `labels/README.md`; the wiki pages
`knowledge/synthesis/syn-core-extraction-schemas.md` and
`knowledge/synthesis/syn-work-in-progress.md`.

## Tiers: who may call a label gold

- Every label carries one tier: **gold**, **ground truth** or **silver** (ADR-0011). Report
  every count and score per tier, and say which tier a number rests on.
- **Gold comes only from a signed gold gate round** (ADR-0011, ADR-0012). Ground truth is
  the published Hub value. Everything else is silver: rc.19, interim, near-gold, model-only
  reviews, a person's review outside a gate (an owner review cell included), two agreeing
  models, or a desk decision made outside a round. Count them as silver until a round signs
  them.
- Headline scores, fitted thresholds and calibration read gold and ground truth only. Silver
  is reported in its own rows, never pooled into a headline. A field admission uses silver
  only through a recorded consensus or bypass with a person's initials (ADR-0011).
- An agent never signs a round, never fills in a reviewer's initials and never marks its own
  output as reviewed. It prepares packets; a person reviews and signs.
- Promotion rules (which silver values are candidates for a round) are owner decisions.
  Use the rule the tracker issue lists as confirmed; a rule still listed as pending is a
  guess and is labelled as one wherever it is used.

## Splits: never look at the held-out set

The runbook-v2 split assignments (`pool`, `calibration`, `dev`, `heldout`, plus the
`heldout-retired` bucket) are committed with the labels.

- **Never sample, harvest, tune, admit or decide on `heldout`.** Not for a gold gate packet,
  a field admission, a threshold fit, a prompt change or "just a look". The first gold gate
  rounds cover `dev` only; calibration and held-out come in later rounds the plan names.
- The held-out split is read only when the owner calls a milestone check over a schema
  version (core extraction schema design, the admission gate).
- `heldout-retired` documents are counted in their own bucket, never folded into `heldout`
  or into any other split.
- A sampling or packet script states the split it draws from in its README and refuses any
  other, with a test that a held-out document is refused.

## Snapshots and dated working folders

- A committed label snapshot under `labels/<snapshot>/` is never edited in place. A change
  is a new snapshot with its own manifest.
- A one-off build (a gap catalog, a review packet) lives in a dated folder such as
  `docs/label-roadmap/<date>/` or `docs/gold-gate/<date>-round-<n>/`, with a README that
  names its pinned inputs (commit shas, snapshot ids) and the command that ran it
  (`.claude/rules/file-organization.md`).
- Inputs from another repository are pinned by commit sha and repository name. If an input
  is outside this project's GitHub access, say so in the README and in the PR; never guess
  its contents.

## What stays out of this public repository

- **Label values and document text are not committed.** A cell-level queue, a review packet
  with values filled in, a reviewer's answers or any excerpt of a document goes to the
  project's shared files, not to git. The repository keeps counts, ids, hashes, the scripts
  and the README that says where the private part lives.
- A reviewer prompt or contract quotes field definitions, never example values taken from
  real documents.

## Trackers: where progress goes

- **#21** tracks the core extraction schemas (versions, rounds, where each version lives).
  A finished schema version, contract or rollout step updates its round log and pinned link
  (`.claude/rules/wiki-upkeep.md`).
- **#25** tracks label repair and gold gate rounds. It carries a "live work" table naming
  which work thread owns which branch and step, and a list of pending owner rulings.
- Update the tracker when a PR for its work opens, changes scope or merges, and when a round
  finishes. Edit the issue body (its tables are the source of truth); do not post comments
  from a cloud session (`.claude/rules/pr-flow.md`, step 0). Every body write in a cloud
  session gets the tool footer appended: follow step 0's fallback.
- A pending owner ruling blocks the work that depends on it. Ask once, keep working on the
  recommended option where it can be undone, and label results that depend on it.

## Before you start label work

1. Read #25's live-work table and the newest commit on each branch it names; if your step is
   owned, continue with its owner or wait (`.claude/rules/parallel-work.md`).
2. Read the field contracts for the fields you touch (on `main` since #24).
3. Name the tiers and the split your work reads, and the snapshot ids and shas it pins.
