# Plan: subclass schema lineages, label tiers, the gold gate and the labeling benchmark

**Decision records:** [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md).

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to build this plan step by step. Each step is one
> pull request. Read `docs/plans/README.md` first.

**Goal:** per-class and per-subclass extraction schemas in their own lineages, every label
carrying a gold, ground truth or silver tier, a gold gate that turns the rc.19 dev labels into
gold, and a labeling benchmark published per gate round.

**Architecture:** definitions and checks live in this workspace (`packages/labels`,
`packages/dojo`, `config/clients/mailroom-dataset/`). The sandbox follows through pinned copies
and runs the parts this workspace cannot run yet (the model review sessions, the blind review
tool, the rc.19 export); its results come back as label snapshots. Nothing is patched across
repositories.

**Spec:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` (approved 2026-12-03).
Decision records: ADR-0009 to ADR-0012. It amends
`2026-12-03-core-extraction-schema-design.md`; this plan restates that plan's steps 3 and 4 and
leaves its steps 0.1, 0.2, 0.3, 1, 2 and 5 as written. The sandbox's half is
`docs/design/plans/2026-12-03-gold-gate-sandbox-alignment.md` in `local-mailroom-sandbox`
(steps S1 to S6 below refer to it).

## Global constraints

- Every number is a policy entry in `config/thresholds.yaml` (threshold method), `status:
  provisional`: `audit_rate` 0.10, `audit_min_per_class` 59, `audit_stratum_min_cells` 5,
  `audit_rate_on_fail` 0.30, `gate_wrong_accept_upper_95` 0.05, `subclass_exclude_valued_share`
  0.10, `subclass_min_docs` 10, `subclass_max_adds` 1. No such number in code.
- Tier map: `gold: [gold]`, `ground_truth: [hub]`, `silver: [interim, near_gold, staged]`.
- Precedence: `review:gold, interim:correction, staged, hub, review:near_gold, interim:gap_fill,
  interim:derived, hub:absent, near_gold`. The older ranks keep their relative order.
- Only a review row whose `gate` block names a signed round is `review:gold`. A v1 human row is
  gold with basis `legacy_human` only in the pre-gate review snapshot the profile pins
  (`legacy_gold_reviews`). Any other human row is `review:near_gold`.
- A correct Hub value stays ground truth; it never becomes gold.
- Headline measures, `dojo fit` and calibration read gold and ground truth only.
- Committed snapshots are never edited; `docs/reports/` is written by scripts only; the profile
  is generated, never hand-edited; labels never imports the Dojo.
- No real model call in any test. No paid run and no hosted write without the owner's go-ahead.
- Public repository: snapshots and reports carry tokens, hashes and values the dataset already
  publishes. No new document text, names or local paths.
- No prompt, policy or schema names a provider or a model.
- Each step: its own PR, one fresh `pre-pr-reviewer` pass, evidence per
  `.claude/rules/evidence-contract.md`, one deliberate mutation shown red for each new test. Steps
  G1 and G4 change a label schema, so an `adversarial-reviewer` does their review instead.
- No session links anywhere.

## Review focus

Inputs the design implies that are most likely to bite; each has a test in the step that owns it.

1. A document whose subclass has no lineage file (a new or renamed subclass): the effective
   schema is the class core with a recorded warning, never an error and never the full schema
   (G2).
2. A class whose accepted cells are fewer than 59: the audit takes all of them, and the gate
   outcome says "census" rather than computing a sample bound (G6).
3. A staged cell whose document text hash does not match the Hub index: the document is
   unverified and its cells are left out of the gate and listed, never gated on the wrong text
   (G4, G6).
4. A gate round imported twice, or a second round over the same cell: the later signed round
   wins and the earlier decision stays in `layers_seen`; an unsigned duplicate changes nothing
   (G1, G9).
5. A person's `correct` whose value equals the candidate after normalisation: it counts as
   `keep` in the benchmark, so trivial formatting is not a wrong accept (G7).

## Who builds what, and in what order

| Step | Repository | Waits for |
|:--|:--|:--|
| G1 Tiers, the `staged` kind, review rows v2 | here (labels) | nothing |
| G2 Schema lineages and derivation | here (labels) | core plan steps 0.1 to 2 |
| G3 Dojo: subclass applicability and `label_tier` | here (Dojo) | G1, G2 |
| G4 `import-staged`, the rc19 label set, the coverage ledger | here (labels) | G1, G2, S3 |
| G5 Field contracts and generated prompts | here (labels) | G2, S2 |
| G6 Gate rounds: cells, sampler, outcome, signing | here (Dojo) | G3, G4, threshold plan task 1 |
| G7 Labeling benchmark | here (Dojo) | G6 |
| G8 Admission: gold and ground truth, silver by consensus or bypass | here (Dojo) | G3, core plan step 4's files |
| G9 Round one: import, sign, publish | here | G5 to G7, S4 to S6, the owner's go-ahead |
| S1 Skill doctor on the labeling skill | sandbox | nothing |
| S2 Mislabel catalogue and workflow repair | sandbox | S1 |
| S3 rc.19 dev export | sandbox | G2 (the field lists) |
| S4 Pinned schemas, `core_fields` v2, HF-064 and SHF-035 on subclass schemas | sandbox | G2, G5 |
| S5 Gate round runner and the blind review tool | sandbox | G5, G6 (the cell list format) |
| S6 Run round one | sandbox | S2, S4, S5, the owner's go-ahead |

G1, S1 and the core plan's early steps can start at once and in parallel.

## Steps

### G1: tiers, the `staged` kind and review rows v2 (labels)

Files: `packages/labels/src/mailroom_labels/models.py` (`Layer` and `StatusWord` gain `staged`;
`RANK_STATUS` gains `staged -> staged`; `Tier = Literal["gold", "ground_truth", "silver"]`;
`FieldLabel.tier`; `DocumentLabels.fields_by_tier`), `profile.py` (top key `tiers`; every status
word in exactly one tier), `scripts/build_profile.py` (`TIERS`, the new `PRECEDENCE`),
`layers.py` (`mailroom-labels/staged/v1` reader; `mailroom-labels/review/v2` with an `UPGRADES`
entry from v1; the gate-only rule), `resolve.py` (sets `tier`), `coverage.py` (a column per
tier), `config/clients/mailroom-dataset/profile.yaml` (regenerated), `packages/dojo`
`labels_interface/__init__.py` and `measures/measure.py` (`staged` joins `LABEL_STATUSES` and
`LABEL_STATUS_WORDS`), the labels README and `labels/README.md`.

Review row v2: v1 plus `reviewer.id`, `reviewer.initials` and
`gate: {round_id, basis, signed_by}` with `basis` one of `human_decision`, `human_audit`,
`model_accept_in_passed_round`, `legacy_human`. Staged row: `{document_id, doc_class, subclass,
content_sha256, fields: {<field>: {value, presence}}}`; the manifest's `source` names the cut's
version, its manifest sha256 and the sandbox commit.

Tests (`packages/labels/tests/`): every status maps to one tier and an unmapped status fails the
profile load; a staged value outranks `hub` and loses to `review:gold` and `interim:correction`;
the committed `2026-11-18` set still reproduces `docs/reports/labels/coverage-2026-11-18.json`
with only the new tier columns added; a v1 human row upgrades to gold `legacy_human`; a v2 human
row with no `gate` block is `review:near_gold`; a v2 row whose `gate.signed_by` is empty is never
gold; the three tests that reject `silver` as a status still pass; the Dojo's status cross-check
tests pass.

Evidence: suite summary lines for labels and Dojo; the regenerated profile's diff (tiers and
precedence only); the mutation (drop the gate-only rule, the ungated-row test goes red).

### G2: schema lineages and derivation (labels; replaces core plan step 3)

Files: `config/clients/mailroom-dataset/extraction-schema/<class>/core.v1.yaml` and
`<class>/<subclass>.v1.yaml` (written by script), `contracts.yaml`, `admission-log.jsonl` (its
first entries), `packages/labels/src/mailroom_labels/extraction_schema.py` (`load_lineage`,
`effective_schema(doc_class, subclass) -> EffectiveSchema{id, hash, fields}`, `derive_subclass`,
the re-check), `packages/labels/scripts/derive_schemas.py` (`--check`),
`scripts/build_profile.py` (per-subclass applicability from the effective schemas),
`packages/labels/tests/test_extraction_schema.py`, the README layout-map line.

The class cores are re-derived from the evidence report under the evidence rules, as core plan
step 3 says. For each subclass the script applies the two derivation rules of the design
(section 1) and writes `base`, `exclude` and `add`, each entry with its reason and evidence
numbers. A subclass with neither list still gets a file. The field lists go to the owner before
the PR is marked ready.

Tests: derivation is deterministic and byte-identical across runs; a core change without
re-derived subclass files fails `--check`; an `exclude` or `add` without evidence or a contract
fails; a second `add` on one subclass fails under `subclass_max_adds: 1`; planted evidence just
under and just over `subclass_exclude_valued_share` gives exclude and keep; review focus 1; the
log's chain verifies and an edited line fails.

Evidence: the derived lists per class and subclass with every excluded, added and dropped field
and its rule; each lineage file's hash; the mutation output.

### G3: the Dojo enforces subclass schemas and reports tiers (Dojo)

> **Build note (2026-12-04, builder's call, confirmed by the owner the same day).** G3 was built without copying the
> schemas into the scoring profile. `FieldSpec.subclasses` and `scoring.yaml` are unchanged; the
> Dojo instead takes the document's effective schema as an argument
> (`score_extraction(schema=...)`), read through a structural Protocol that the labels package's
> `EffectiveSchema` satisfies, and checks it against the profile (same class, selected, every field
> declared with the same type). Reasons: one source of truth for applicability (ADR-0009, no
> generated copy to drift), the schema id and hash travel with every scored result, and the old
> parity corpora are untouched because applicability is opted into per call. The scoring
> profile's content hash therefore does not change. Placeholder schemas are refused. The per-tier
> `*_vs_gold` rows of `measures/metrics.yaml` are left to a follow-up (G3b); the headline rule is
> enforced in `MetricTable.check` now. The Files, Tests and Evidence lines below are the
> original plan; where they name `FieldSpec.subclasses`, a regenerated `scoring.yaml`, the
> `*_vs_gold` rows or a profile hash change, this note supersedes them.

Files: `packages/dojo/src/mailroom_dojo/profile/` (`FieldSpec.subclasses` filled from the
effective schemas; an exclude form), `field_scoring/` (a field outside the document's effective
schema is `not_requested`), `labels_interface/` (passes `field_tier`), `measures/measure.py`
(`Measure.label_tier`: one tier, `mixed` or `none`; `combined_label_tier`),
`measures/metrics.yaml` (headline rows require `gold` plus `ground_truth`; `*_vs_gold` rows per
tier, with the superseded 2026-11-18 note), `config/clients/mailroom-dataset/scoring.yaml`
(regenerated section), tests beside each.

Tests: a document scored on its true subclass's schema when the predicted subclass differs (a
zero, not an unscored row); a field outside the schema is `not_requested` and changes no
average; a headline measure over a silver label is refused with a named error; a silver measure
is produced in its own row; the scoring profile's content hash changes only where the schemas
say.

Evidence: suite summary line; the before and after profile hashes; the mutation (drop the
applicability check, the not-requested test goes red).

### G4: `import-staged`, the `rc19` label set and the coverage ledger (labels)

Files: `packages/labels/src/mailroom_labels/importers/staged.py`, `cli.py` (`import-staged
--source-dir --cut-version --cut-manifest-sha256 --repository --commit --out`),
`labels/staged-rc19/` (the new snapshot), `config/clients/mailroom-dataset/label-sets.yaml`
(entry `rc19`), `packages/labels/scripts/labels_report.py` (the coverage ledger, written to
`docs/reports/labels/harvest-rc19.json` and `.md`), `tests/test_importers.py`,
`tests/test_real_snapshots.py`.

The importer reads the sandbox's export (S3: one JSONL of dev documents with rc.19's value and
presence per schema field, plus the cut's `MANIFEST.json`), refuses a cut whose manifest sha256
is not the one given, keeps only dev-split documents and effective-schema fields, and checks
each document's text hash against the Hub index.

A staged row's subclass travels on its field labels, and the reader refuses a row with no
fields (`malformed_record`, G1): a dev document for which rc.19 holds no schema field is listed
as a gap, never written as an empty row. The staged subclass is the document's subclass
(`DocumentLabels.subclass_source: staged`), and the Dojo derives the `cms_source_table` marker
from `document.subclass` (`labels_interface.expected_values`), so a staged subclass correction
changes an expected scored value, not only which schema applies.

Tests: a cut with the wrong manifest hash is refused; a non-dev document or a field outside the
schema is dropped and counted; review focus 3; the ledger test fails when a harvested cell has
no outcome, and when a schema field's dev coverage in the `rc19` set is below the export's own
count.

Evidence: the import command and exit code; `mailroom-labels verify --strict` over `rc19`; cells
per class, subclass and field, by tier; the manifest's source block.

### G5: field contracts and generated prompts (labels)

Files: `config/clients/mailroom-dataset/extraction-schema/contracts.yaml` (one contract per core
and add-on field: what it is, where the value comes from, what empty means, normalisation, known
failure patterns from S2, each lesson with its source),
`packages/labels/src/mailroom_labels/prompts.py` (`render_labeler_prompt(schema)`,
`render_reviewer_prompt(schema)`), `packages/labels/scripts/build_prompts.py` (`--check`),
`config/clients/mailroom-dataset/labeler-prompts/<class>/core.v1.md` and
`<class>/<subclass>.v1.md`, and the same under `reviewer-prompts/`, tests, the layout-map lines.

The prompt wording starts from the sandbox's subagent briefs (`PASS_BRIEF_TEMPLATE.md` after S1),
read and summarised, never copied wholesale. A subclass prompt is the class prompt plus the
subclass's section.

Tests: every effective schema has both prompts and every prompt names exactly its schema's
fields; a prompt contains no path, no provider or model name and no field outside its schema;
`--check` fails after a contract edit until the prompts are rebuilt; the labeler and reviewer
prompts of a schema share each field's contract text.

Evidence: the prompt count per class; hashes; the mutation (add a field to a schema without
rebuilding, `--check` goes red).

### G6: gate rounds (Dojo)

Files: `packages/dojo/src/mailroom_dojo/gold_gate/` (`cells.py`: `build_cells(label_set, split)`;
`sampler.py`: `draw_audit(accepted, policy, seed)`; `outcome.py`: `class_outcome(audited,
policy)`; `round.py`: the round file and signing), `packages/dojo/scripts/gate_round.py`
(`cells`, `sample`, `outcome`, `sign --initials`), `config/thresholds.yaml` (the policy
entries), `config/clients/mailroom-dataset/gate-rounds/<round_id>/` (cell list hash, policy
hash, prompt hashes, outcome, signature), tests.

A cell is `{round_id, document_id, doc_class, subclass, field, schema_id, candidate_hash,
source_tier, source_rank}`. The cell list is the contract with the sandbox (S5): the sandbox
returns one model verdict and, for queued cells, one person decision per cell.

Tests (property and planted): allocation meets the rate, the minimum and one per stratum of at
least `audit_stratum_min_cells`, with smaller strata pooled per field; the same seed gives the
same draw and a different seed a different one; review focus 2; planted audits just above and
just below the bound give fail and pass; an unsigned round promotes nothing; a failed class
names its failing strata and proposes `audit_rate_on_fail`.

Required here (found in the G1 review): nothing yet ties a review v2 row's `gate.round_id` to a
signed round file, so after G1 a hand-written v2 row with a made-up round id and any initials in
`gate.signed_by` resolves as gold. G6 adds that check: a gate row is gold only when
`config/clients/mailroom-dataset/gate-rounds/<round_id>/` exists, is signed, and lists the row's
cell; otherwise it is refused (a quality error) or read as `review:near_gold`. Test: a v2 row
naming a round id with no round file, and one naming a real round but a cell outside its cell
list, are never gold.

Evidence: the property test names and summary line; the planted pass and fail outputs; the
mutation (use the point estimate instead of the upper bound, the planted-fail test goes red).

### G7: the labeling benchmark (Dojo)

Files: `packages/dojo/src/mailroom_dojo/statistics/agreement.py` (`cohen_kappa`),
`packages/dojo/src/mailroom_dojo/labeling_benchmark/`, `packages/dojo/scripts/
labeling_benchmark.py` (writes `docs/reports/labeling-benchmark/<round_id>.json` and `.md`; and
`--labels <snapshot> --benchmark labeling-v<N>` for a later run),
`config/clients/mailroom-dataset/benchmarks/labeling-v1.yaml`, `measures/metrics.yaml`
(`labeling_*` rows), tests, the layout-map lines.

Hub-confirmation equality is exact today (G1): a gate decision or staged value confirms a Hub
label only when its canonical JSON value and presence are identical, so `"Hub "` against `"Hub"`
reads as a correction and turns gold. The benchmark's agreement and the resolver's confirmation
must use the field contracts' normalisation rule (G5) instead, with a test where values that
differ only by that rule count as a confirmation.

Tests: kappa on hand-worked tables, and a property test (perfect agreement is 1, independent
raters near 0); inverse-probability weights recover a planted population rate; review focus 5;
the known-failure-pattern slice is reported apart; every number is a `Measure` with n and
`label_tier: gold`; the report is byte-identical across runs.

Evidence: the fixture results; the report over a synthetic round; the mutation (drop the
weights, the planted-population test goes red).

### G8: admission reads gold and ground truth; silver by consensus or bypass (Dojo)

Files: `packages/dojo/src/mailroom_dojo/admission/` (the tier filter; log entry kinds
`provisional_on_silver`, `bypass`, `supersedes`), `packages/dojo/scripts/record_admission.py`
(`--initials --comment --revisit-when`), `admission_history.py` (prints the table and writes
`docs/reports/dojo/admission-history.md`), tests.

Tests: an admission on silver without a person's entry is refused; a bypass without initials or
a comment is refused; the history lists who, why, the numbers then and now, and whether
`revisit_when` is met; a revision is a new entry pointing at the old one and the old line is
unchanged; the chain verifies.

Evidence: the refusal test names; a history report over a synthetic log; the mutation.

### G9: round one (waits for the owner's go-ahead)

1. `gate_round.py cells` over the `rc19` set on dev; commit the cell list's hash and the policy
   hash.
2. The sandbox runs the model review and the blind person review (S6) and exports review v2 rows.
3. `mailroom-labels import-review` writes the round's snapshot; `gate_round.py outcome` computes
   each class's result.
4. The owner signs with initials; only then is the gold snapshot committed and the `current`
   label set updated.
5. `labeling_benchmark.py` writes the round's report and `labeling-v1.yaml`.
6. The coverage ledger is rebuilt; every harvested cell has an outcome.
7. Deferred from G1 to here: two signed rounds on one cell (review focus 4). Today the resolver
   ranks both as `review:gold` and the quality gate reports a conflict; before a second round
   is imported, the later signed round must win, with the earlier decision kept in `layers_seen`.

Evidence: each command with its exit code; cells per class by outcome; the audit counts and
bounds per class; the signature line (initials only); the benchmark's headline rows with sample
sizes.

## Not verified by this plan

- Any number from a real round: nothing here runs a model.
- The sandbox steps, which are verified in the sandbox's plan and repository.
- Calibration, held-out and test sets: later rounds.

## Test strategy (R8)

Property tests for the sampler, the derivation and kappa; planted-population tests for the gate
outcome and the benchmark weights; byte-identity tests for every generated file and report; one
deliberate mutation per new test, shown red, in each PR's evidence.
