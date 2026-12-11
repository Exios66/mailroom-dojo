---
title: The Dojo, where every run is scored
type: synthesis
created: '2026-12-03'
updated: '2026-12-06'
status: draft
author: llm
summary: The Dojo's role (read-only scoring of records against labels), what is ported so far, and how parity is proved.
tags:
- dojo
- scoring
sources:
- "[[src-specs-2026-11-18-lean-rewrite-design]]"
- "[[src-packages-dojo-readme]]"
- "[[src-plans-2026-11-18-dojo-scoring-core-plan]]"
- "[[src-plans-2026-11-18-dojo-d2-measures-plan]]"
- "[[src-packages-dojo-docs-golden-parity]]"
---

# The Dojo, where every run is scored

Drafted by an agent from the committed docs at `bbe0d05`; not reviewed by a person.

**Role.** The design defines the [[term-dojo]] as a set of pure functions from a record plus
labels to scores, statistics, projections and reports. It never runs a model and reads
nothing but records and label files ([[src-specs-2026-11-18-lean-rewrite-design]], "The
Dojo"). The design's scoring layers run from labels and fields up to run metrics,
confidence calibration, stability, cost truth and log health; the backend is a column,
never a branch in the code. Every number carries its sample size, cost basis and label
status.

**What is built** ([[pkg-dojo]], [[src-packages-dojo-readme]]). The pure scoring layers,
driven by a per-client scoring profile: what "correct" means for one extracted field
([[term-field-type]]), one label or one document class. No global state, no environment
variable, no clock, no network. The profile for the sample client is part of
[[cfg-clients-mailroom-dataset]] (`scoring.yaml`).

**Chunks so far.**

- Scoring core ([[src-plans-2026-11-18-dojo-scoring-core-plan]]): field-type scorers and
  classification metrics ported from the older scoring repository, with what is ported,
  rewritten or dropped in [[src-plans-2026-11-18-dojo-scoring-port-inventory]]. It states it
  serves [[req-r2]], [[req-r3]], [[req-r4]], [[req-r6]], [[req-r8]] and [[req-r9]].
- D2 ([[src-plans-2026-11-18-dojo-d2-measures-plan]]): the `Measure` type (one number with
  its sample size, cost basis, label status and provenance) and the flat metric table.
- G3 of the gold gate plan (#53, `abc20b2`): the Dojo scores only the fields of a
  document's effective subclass schema (`field_scoring/applicability.py`), and each measure
  reports the label tiers it rests on (`label_tiers`), so headline values need gold or
  ground truth ([[syn-core-extraction-schemas]]).
- The threshold fit ([[src-plans-2026-12-03-threshold-method-plan]]; summarised from
  `CHANGELOG.md` and the pull request titles, not re-read in the code):
  `mailroom-dojo fit` fits per-class cost-minimising routing cutoffs on the `calibration`
  split, with a signal check and a review ceiling (#67, `fcb8a0e`), over the threshold
  registry `config/thresholds.yaml` (#61, `b325bb7`); a judge band per class and subclass,
  kept only where the judge meets its 10% miss-rate bar (#68, `bb8414b`); and, beside every
  signal check, the routing score's AURC with a perfect ranking's AURC for scale, fitted
  file `mailroom.thresholds_fitted/v3` (#92, `13ae222`, L6 Part A of
  [[src-plans-2026-12-05-field-risk-routing-design]]).

**Proof it scores right.** Parity with the old scorers is proved on recorded outputs
([[src-packages-dojo-docs-golden-parity]]); every intended difference, and every old
behaviour kept on purpose, is listed in [[src-packages-dojo-docs-score-changelog]]. The
test matrix is [[src-test-strategy-dojo-core]].

**Inputs.** By the design, the Dojo scores records ([[syn-run-record]]) against label
snapshots ([[term-label-snapshot]], [[term-label-status]]). The package imports `mailroom_common`
and, since #106, [[pkg-record]]: `runs/record_reader.py` is its only module that imports
`mailroom_record`, to open and verify a sealed run for `score_run`. The label interface is
structural, so it does not import [[pkg-labels]] ([[src-packages-dojo-readme]]). It never imports the engine or the desk
([[syn-package-architecture]]).

Out of scope of the scoring-core chunk, by its plan: suites, serving, cost, calibration,
bootstrap and the stage gate that re-scores imported runs. Whether a later chunk has built
any of them is not checked on this page.
