# Label work: tiers, the gold gate, splits and trackers

Most open work in this repository feeds the core and subclass extraction schemas: label
repair, gold gate rounds, field contracts and admission evidence. A wrong tier or a leaked
split here becomes a wrong number in every score built on it, so this rule binds every agent
that reads, builds, reviews or reports on labels. It restates decisions recorded elsewhere so
an agent finds them in one place; where it and a source differ, the source wins and this file
gets fixed.

Sources: ADR-0011 (tiers), ADR-0012 (the gold gate and the labeling benchmark) and ADR-0017
(transformed labels from expert label sets) in `docs/adr/`; `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` and its plan;
`docs/plans/2026-12-03-core-extraction-schema-design.md` (amended by the gold gate design;
`docs/plans/README.md` says what still holds); the MAUD and CUAD design and plan
(`docs/plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md`, the held-out
replication bar, and its plan, the owner's answers); tracker #21 (the bars ruling);
`labels/README.md`; the wiki pages
`knowledge/synthesis/syn-core-extraction-schemas.md` and
`knowledge/synthesis/syn-work-in-progress.md`.

## Tiers: who may call a label gold

- Every label carries one tier: **gold**, **ground truth** or **silver** (ADR-0011). Report
  every count and score per tier, and say which tier a number rests on.
- **Gold comes only from a signed gold gate round** (ADR-0011, ADR-0012), with one pinned
  exception: the 8 pre-gate human desk decisions in the review snapshot the client profile
  pins under `legacy_gold_reviews` read as gold with `basis: legacy_human` (gold gate
  design, section 2; `labels/README.md`). Ground truth is the published Hub value, and the
  published value of a synthetic dataset imported as a `hub` snapshot of its own (ADR-0027,
  owner ruling 2026-12-06): synthetic labels may feed fits and evidence, but every score,
  count and fit input is reported by source corpus, never pooled into a headline. An exact
  transformed label (`transformed_exact`, derived by a versioned transform from the dataset's
  MAUD answers or CUAD annotations, ADR-0017) is ground truth too; a heuristic one
  (`transformed_heuristic`) is silver.
  Everything else is silver (ADR-0011): rc.19, interim, near-gold, model-only reviews and a
  person's review outside a gate. An owner review cell outside a round falls under that last
  item, and so (inferred, not stated in the ADR) do agreeing model labels.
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
`heldout-retired` bucket) are committed in `config/clients/mailroom-dataset/splits/runbook-v2/`
(`assignments.jsonl`, `heldout-retired.ids`, `manifest.json`).

- **Never sample, harvest, tune, admit or decide on `heldout`** unless the owner opens a
  held-out gate round or calls a milestone check, apart from the one exception below. Not
  for a gold gate packet, a field admission, a threshold fit, a prompt change or "just a
  look". The first gold gate rounds cover `dev` only; the plan schedules calibration,
  held-out and test sets for later rounds, each opened by the owner.
- The held-out split is read only when the owner calls a milestone check over a schema
  version (core extraction schema design, the admission gate), apart from the one
  exception below.
- **Schema evidence and derivation read held-out counts.** The field evidence report
  (`packages/labels/scripts/field_evidence_report.py`), schema derivation
  (`packages/labels/scripts/derive_schemas.py`) and its `--calibrate` sweep read held-out
  per-set label and valued counts (no document text). Only the first part below is a
  sanctioned exception:
  - **The one exception, owner-ruled (2026-12-04):** a subclass `add` must also replicate
    on the set that `heldout_set` names in
    `config/clients/mailroom-dataset/extraction-schema/derivation-rules.yaml` (blockers
    `heldout_share_gap`, `heldout_lift` and `heldout_too_few`; the bar is written in the
    MAUD and CUAD design, "What each level must show", item 2, and the code applies it to
    every class). Within a derivation, replication only adds blockers, never an add. The
    `--calibrate` sweep runs the same check when it counts the adds each setting would
    make, so replication can shape the chosen family thresholds. The ruling names the
    check, not that sweep effect: treat the effect as not separately ruled, and never
    widen it.
  - **Not an exception, owner-ruled (2026-12-04, MAUD and CUAD plan, "Owner answers",
    item 1):** the pooled evidence counts behind core, family and subclass decisions leave
    out `heldout` and `heldout-retired` (`pooled_exclude_sets` in
    `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml`, on `main`
    since #78, `463aea1`); those documents stay only in their own per-set columns, which
    the replication check reads.
  - **Not an exception, owner-ruled (2026-12-05, tracker #21):** the evidence bars
    (`scope_measures`, `scope_failing`) and the family `member_min_docs` are sized on
    `pool`, `calibration` and `dev` only (on `main` since #93, evidence rules
    `2026-12-05.2`). Add no new reader of held-out document counts.

  Reporting held-out in its own per-set columns, where it decides nothing, is allowed
  (Q9 of the design integration notes); loading the split list to drop or refuse held-out
  documents is not a read. Nothing else may read `heldout`: no sampling, packet, threshold
  fit, prompt change or admission, and inside these scripts nothing beyond what this
  bullet and its three parts name; a change to how they use it is the owner's call.
- `heldout-retired` documents are counted in their own bucket, never folded into `heldout`
  or into any other split.
- A sampling or packet script states the split it draws from in its README and refuses any
  other, with a test that a held-out document is refused.

## Snapshots and dated working folders

- A committed label snapshot under `labels/<snapshot>/` is never edited in place. A change
  is a new snapshot with its own manifest.
- Gate round files live where the gold gate plan puts them:
  `config/clients/mailroom-dataset/gate-rounds/<round_id>/` (written by
  `packages/dojo/scripts/gate_round.py` once it is built).
- A one-off build (a gap catalog, a working packet) lives in a dated folder such as
  `docs/label-roadmap/<date>/`, with a README that names its pinned
  inputs (commit shas, snapshot ids) and the command that ran it
  (`.claude/rules/file-organization.md`).
- Inputs from another repository are pinned by commit sha and repository name. If an input
  is outside this project's GitHub access, say so in the README and in the PR; never guess
  its contents.

## What stays out of this public repository

The gold gate plan's rule: snapshots and reports carry tokens, hashes and values the
public dataset already publishes, and no new document text, names or local paths. So label
snapshots (the planned `staged` import and gold snapshots included) are committed as the
plans say. What stays out of git:

- new document text: excerpts beyond what a committed snapshot already carries;
- a review packet with values filled in, a reviewer's answers, and cell-level queues of
  values the dataset does not publish. These go to the project's shared files; the
  repository keeps counts, ids, hashes, the scripts and a README that says where the
  private part lives. **One exception, owner-ruled (2026-12-05):** the rc.19 silver
  promotion queue is committed with its values, held-out rows left out
  (`docs/label-roadmap/2026-12-04/silver_promotion_queue_without_heldout.csv`), so the label
  repair campaign can judge each candidate from the repository. The ruling names that file;
  a later queue or packet with values still goes to the shared files unless the owner rules
  again;
- example values in a reviewer prompt or contract taken from documents rather than from the
  public dataset.

## Trackers: where progress goes

- **#21** tracks the core extraction schemas (versions, rounds, where each version lives).
  A finished schema version, contract or rollout step updates its round log and pinned link
  (`.claude/rules/wiki-upkeep.md`).
- **#25** tracks label repair and gold gate rounds. It carries a "live work" table naming
  which work thread owns which branch and step, and a list of pending owner rulings.
- Update the tracker when a PR for its work opens, changes scope or merges, and when a round
  finishes, with the evidence of what shipped. How, and what an entry carries:
  `.claude/rules/roadmap-trackers.md`. Edit the issue body (its tables are the source of
  truth); do not post comments from a cloud session (`.claude/rules/pr-flow.md`, step 0).
  Every body write in a cloud session gets the tool footer appended: write only at the
  points `.claude/rules/roadmap-trackers.md` names (the claim before you start, the first
  push or PR opening, a scope change, the merge), and follow step 0's fallback.
- A pending owner ruling blocks the work that depends on it. Ask once, keep working on the
  recommended option where it can be undone, and label results that depend on it.

## Before you start label work

1. Read #25's live-work table and the newest commit on each branch it names; if your step is
   owned, continue with its owner or wait (`.claude/rules/parallel-work.md`).
2. Read the field contracts for the fields you touch (on `main` since #24).
3. Name the tiers and the split your work reads, and the snapshot ids and shas it pins.
