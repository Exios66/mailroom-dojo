# mailroom-labels

`mailroom_labels`: every label the benchmark scores against, as versioned, hash-checked
snapshots that load with no network; the precedence that turns label layers into one
effective label per document field; the data-quality gate; and the coverage report.
Plan: `docs/plans/2026-11-18-labels-plan.md`. Requirements served: R4, R6, R8, R9.

Install `packages/record` from this workspace first (editable). The labels package
depends on the bare name `mailroom-record`, which pip would otherwise try to resolve on
PyPI, where no such package of ours is published.

```bash
.venv/bin/pip install -e packages/record -e "packages/labels[dev]"
.venv/bin/python -m pytest packages/labels/tests -q
mailroom-labels verify [--strict] [--document-roles config/clients/<client>/document-roles.yaml] --profile config/clients/<client>/profile.yaml labels/<snapshot>...
mailroom-labels coverage --profile ... --json-out c.json --md-out c.md labels/<snapshot>...
mailroom-labels import-hub|import-interim|import-near-gold|import-review --out labels/<snapshot> ... [--check]
mailroom-labels import-subclass-corrections --out labels/<snapshot> --source-file ... --source-path ... \
    --repository ... --commit <40-hex> [--check]
mailroom-labels import-splits --out config/clients/<client>/splits/<split> --source-file ... --source-manifest ... \
    --source-path ... --repository ... --commit <40-hex> --index labels/<hub snapshot> [--check]
```

`verify` exits 0 with no error and 1 with any error; warnings fail it only under
`--strict`, which exits 1 on any warning that the `known_warnings` of the snapshot that
raised it do not accept; `coverage`
exits 1 and writes nothing when verification finds an error; an importer exits 1 when it
refuses its source or, with `--check`, when the fresh build differs from `--out`; usage and
profile errors exit 2. The importers read parquet, so they need the `import` extra
(`pip install -e "packages/labels[import]"`; `dev` includes it).

## Modules

| Module | What it does |
| --- | --- |
| `models.py` | Frozen models: `LayerRecord`, `LayerFact`, `CorpusEntry`, `FieldLabel` (with its `tier`), `DocumentLabels` (with `fields_by_tier`), `Finding`, `SnapshotManifest`; the ranks, status words and tiers |
| `errors.py` | Typed errors: `ManifestMissing`, `ManifestMismatch` (with `kind`), `UnknownSnapshotSchema`, `CorruptLine` (file and line), `DuplicateSnapshot`, `ProfileError`, `ConfigError` (label sets and other client config files, every problem listed) |
| `profile.py` | `ClientProfile` and `load_profile`: classes, fields, Dojo field types, vocabularies, precedence, tiers (`tier_of`) |
| `snapshot.py` | `write_snapshot`, `build_manifest`, `load_snapshot` (verifies before reading), `load_snapshot_set`, `snapshot_refs`, `label_snapshot_ids`; `LabelSnapshot.rows()` streams the raw native rows |
| `document_roles.py` | `load_document_roles`, `DocumentRoles`: what each `group_role` token of a class means (claim-level, attachment or package; no role reads as claim-level), from the client's `document-roles.yaml` (ADR-0027) |
| `labelset.py` | `load_label_set`, `LabelSet`, `QualityGateFailed`: the set-level surface a scorer uses; `load_label_set_names` and `label_set_directories` read the client's named sets (`label-sets.yaml`) |
| `layers.py` | Readers for the six native label snapshot kinds (`hub`, `interim`, `near_gold`, `review`, `staged`, `transformed`), read-time upgrades (review v1 to v2, hub v1 to v2) and the gate-only gold rule |
| `resolve.py` | `resolve`: the precedence, staleness and scorability rules; a reviewed subclass correction that fits the index (`layers.corrected_subclasses`) is the document's subclass, and a label made for it is not stale |
| `quality.py` | `check`, `check_dirs`, `verify`: typed findings for every data-quality check, with the client's document roles when given (`unknown_group_role`, `package_beside_its_documents`) |
| `findings.py` | Finding kinds and their severities |
| `coverage.py` | Scorable documents and fields per class, by status, rank and tier; JSON and Markdown |
| `evidence.py` | `field_evidence`, `evidence_from_files`, `render_evidence_markdown`, `scoring_fields_ref` (the hash of the scoring field types and offering subclasses the field evidence report reads; the EDA digest records the same hash): per profile field, labelled and valued documents per set and tier, dominant and within-subclass shares (pooled counts leave out the sets named by `pooled_exclude_sets`, which count only per set), scope from the scoring profile (verified documents of a named label set only) |
| `splits.py` | `load_splits`, `build_splits`, `SplitAssignments`: committed split assignments with their manifest and retired lists (`is_retired`, `retired()`), checked against the corpus index (every document exactly one set) |
| `importers/` | `hub.py`, `interim.py`, `near_gold.py` (both on `overlay.py`; value-centred concise excerpts and their `full_span` pointers in `excerpts.py`), `review.py`, `subclass_corrections.py` (reviewed subclass decisions only, never their evidence text or notes), `common.py`: pure, deterministic builders from files already on disk |
| `evidence_rules.py` | `load_evidence_rules`, `load_contract_scales`, `scope_measures`, `failing_rules`, `judge_report`, `judged_evidence_from_files`: the client's `extraction-schema/evidence-rules.yaml` (schema v2: the sets left out of the pooled counts, every threshold, bar scaled to the scope's documents in the pooled sets (`pooled_documents`), tier weight, simple type, descriptive field and field that needs a contract; `status: provisional`) applied to the field evidence report, each field passing or naming its failing rules from a closed set, with the measures and bars; per class `passing_fields` and `unconfirmed_only_fields` |
| `schema_families.py` | `family_numbers`, `uniting_failing`, `choose_family_adds`, `family_excludes`, `subclass_add_failing`, `resample_row`, `resamples`: the family rules and the subclass-add checks as pure functions over the evidence report's per-subclass counts, and seeded bootstrap resamples of them (documents drawn within each subclass) |
| `schema_calibration.py` | `calibrate`, `to_json`, `to_markdown`: the sweep of the family policy grid in `derivation-rules.yaml`, counting distinct effective schemas and each add's stability over the resamples, choosing the fewest schemas whose every add is stable |
| `subclass_names.py` | `load_subclass_names`, `SubclassNames.schema_name`, `apply`: the schema name of each subclass the dataset files (`extraction-schema/subclass-names.yaml`; for contracts the CUAD folder names map onto the 25 canonical subclasses of the scoring profile, the joint-venture filing folder folding into `joint_venture`). The field evidence report counts by schema name, the lineages are derived and filed by schema name, and `Lineages.effective_schema` accepts either spelling |
| `extraction_schema.py` | `load_lineages`, `Lineages.effective_schema(doc_class, subclass)`, `applicability`, `plan_lineages`, `write_lineages`, `check_lineages`, `read_log`: the schema lineages of `extraction-schema/` (gold gate plan, step G2). A core per class from `schema-selection.yaml`, each field `confirmed` (passes every evidence rule), `provisional` (fails only `derivation-rules.yaml` `provisional_rules`) or dropped with its failing rules; a schema per family of two or more subclasses (`families/<family>.v<N>.yaml`: the core minus the core fields every member lacks, plus up to `family_max_adds` fields the script finds unite the members, each passing every evidence rule at family scope and with a field contract, or `provisional` by an owner ruling); a schema per subclass (by its schema name, `subclass_names.py`) derived from its family, or its core, by `exclude` (valued share under `subclass_exclude_valued_share` on at least `subclass_min_docs` labelled documents, or not offered) and `add` (only with passing subclass evidence, held-out replication on at least `heldout_min_labelled` labelled held-out documents, calibration stability, failing its family's rules, a field contract and a signed-off rationale, at most `subclass_max_adds`; else `proposed`); a subclass with no lineage gets the core with a warning; every version logged in the hash-chained `admission-log.jsonl`, never rewritten; a class held for another design is `selection_status: placeholder` |
| `contracts.py` | `load_contracts`, `parse_contracts`, `missing_contracts` (keys with no contract), `uncovered_fields` (those also not withheld by a ruling the file records): the client's `extraction-schema/contracts.yaml` (schema `mailroom-labels/field-contracts/v1`, `status: provisional`), with an optional `withheld` mapping of the fields an owner ruling keeps without a contract (each a profile field with a one-line reason and no contract; `uncovered_fields` counts them as accounted for), one contract per `<class>.<field>` with what it is, where the value comes from (per subclass where templates differ), what empty means, normalisation, lessons that each name a declared source, open questions, and for a judged field an ordered scale (levels with definitions and flags, one rating method, and an ordinal scoring rule: a credit per distance in levels with its own status and calibration note), every field, type and subclass checked against the client profile; the loaded mappings are read-only (so the loaded objects cannot be pickled or deep-copied; reload from the file instead), and `Scale.credit` gives an off-scale prediction 0 |
| `specialist_prompts.py` | `load_spec`, `build_prompt_set`, `check_prompt_set`, `write_prompt_set`, `render_prompt`, `select_prompt`: the specialist prompt sets in `config/prompts/<set>/` (ADR-0018, ADR-0019), one prompt per class core and per subclass, generated from the effective schema lineages and the field contracts with a hand-written `prompt-set.yaml` (role, subclass descriptions, output rules); refuses a field without a contract, a placeholder core, a field name, backtick or provider name in the hand-written text, and a missing or extra subclass description, and a rendered prompt that names a provider or an expert label set; `select_prompt` picks a document's prompt by the effective schema the lineages give it, so an unknown subclass falls back to the core prompt as the schema does; the manifest pins every prompt's sha256 and its schema's id and hash |
| `cli.py` | `mailroom-labels verify`, `coverage`, `evidence`, the five snapshot `import-*` commands, `check-full-spans` and `import-splits` |
| `eda/` | The label EDA (standard library on this package; plain dicts out): `data.py` (`load_revision` of a named set, a snapshot or a list of snapshots, refusing the evidence rules' `pooled_exclude_sets` with `HeldOutRefused`; the same valued test as `evidence.py`), `config.py` (`config/clients/<client>/label-eda.yaml`), `profiling.py` (shape, segments, field profile with completeness bands and quality flags), `cooccurrence.py` (phi, lift, average-linkage clusters, within-subclass phi), `clauses.py` (CUAD presence with unlabelled kept apart, MAUD answer tokens and Cramer's V with a small-cell flag, subclass profiles, the core test), `families.py` (the derivation's uniting rules on the counted labels), `review.py` (revision catalog, diff of two revisions, planning and writing a new label set), `digest.py` (all of it per class, JSON and Markdown); behind `docs/notebooks/label-eda/` |

Scripts (`scripts/`): `fetch_hub.py` downloads pinned Hub files and verifies each against
the dataset's `manifest.txt`, deleting any download that fails or does not match (the only
code here that touches the network);
`build_profile.py` writes the client profile from the dataset's EDA schemas, the Hub and the
workspace's `profile-extensions.yaml` (`--extensions`: fields the EDA registry lacks, each with
its type and reason; a field another source already defines is refused, and the file's sha256 is
in the profile header) (`--check` compares); with `--reuse-sources <generated profile>` instead of `--eda-dir`,
`--eda-commit` and `--hub-dir` it rebuilds offline, copying `dataset`, `vocabularies` and
`classes` byte for byte from that profile and recomputing only the code tables (`precedence`,
`scorable_statuses`, `tiers` and `legacy_gold_reviews`), and its header says so; with that notice taken out, its output
is byte for byte a full build's (`tests/test_build_profile_reuse.py`). That mode does not
re-verify the source hashes, and it trusts the reused blocks as they are: a hand edit to
`dataset`, `vocabularies` or `classes` in the reused profile is carried over, and nothing
offline detects it or any other staleness against the sources (only the header's sha256 of
the reused text records what was copied). The next time the EDA checkout and a Hub download
are available, run a full build from the sources and `--check` it; `labels_report.py` writes the data-quality and coverage reports in
`docs/reports/labels/` with our own tokens only (a label value appears as its type, size and
a short sha256, never as text); `field_evidence_report.py --date <date>` writes `field-evidence-<date>.json` and `.md` in
`docs/reports/labels/` for the `current` label set, counted on the evidence rules'
`count_tiers` by schema subclass name (`--subclass-names`), with the sets the rules name under
`pooled_exclude_sets` (`heldout`, `heldout-retired`) left out of every pooled count and of the
documents the bars are sized on, listed in the report's header, and judged by them (`--check` compares); the header names the scoring profile by `scoring_fields`, the sha256 of only the field types and offering subclasses it reads (`evidence.scoring_fields_ref`, owner ruling 2026-12-09), so a scoring edit that changes no field type leaves the report byte-identical and re-versions no lineage (the schema id stays `mailroom-labels/field-evidence/v1` for both header shapes: a v1 report names the scoring profile by `scoring_profile`, the whole-file sha256, up to 2026-12-08 and by `scoring_fields` from 2026-12-09, and dated reports stay as written);
`derive_schemas.py --date <date>` derives the extraction schema lineages from `schema-selection.yaml`, `derivation-rules.yaml`, `subclass-names.yaml`, the evidence rules, `contracts.yaml` (read through `contracts.py`) and the committed field evidence report, writing only the next version of a lineage whose derivation changed, with its log entry (`--check` compares, verifies the log chain and every file's logged sha256); `derive_schemas.py --calibrate --date <date>` writes `docs/reports/labels/schema-calibration-<date>.json` and `.md` (with `--check`, compares);
`build_specialist_prompts.py` writes the specialist prompt set `config/prompts/core_v1/` from its `prompt-set.yaml`, the schema lineages and `contracts.yaml` (`--check` compares, `make prompts`);
`label_eda_report.py --date <date> [--revision <set or snapshot>]` writes the label EDA digest `docs/reports/labels/label-eda-<date>.json` and `.md` (`mailroom_labels.eda.digest`; every count leaves out the evidence rules' `pooled_exclude_sets`; its header names the scoring profile by the same `scoring_fields` hash as the field evidence report from 2026-12-09 and by the whole-file `scoring_profile` sha256 up to 2026-12-08, both under `mailroom-labels/label-eda-digest/v1`; `--check` compares);
`derive_review_snapshot.py` derives a new review snapshot whose
notes name the reviewing role instead of a person's initials (`--check` compares; see
"Rebuild the committed snapshots" below).

## Layers, ranks and statuses

| Layer | Native shape (`layer_schema`) | Ranks it emits | Status word |
| --- | --- | --- | --- |
| `hub` | `mailroom-labels/hub/v2`: one row per dataset document, with `fields.<f>.{value, presence}` and the dataset's routing columns `source_corpus`, `group_role` and `matter_id` (ADR-0027; a v1 row reads with all three null) | `hub` (populated), `hub:absent` (documented absence or `not_applicable`) | `hub` |
| `interim` | `mailroom-interim-labels/v1` (sandbox interim overlay) | `interim:correction`, `interim:gap_fill`, `interim:derived`, `interim:disputed` (never truth) | `interim` |
| `near_gold` | `mailroom-interim-labels/v1` (sandbox near-gold overlay, `basis: near_gold:<how>`) | `near_gold` | `near_gold` |
| `review` | `mailroom-labels/review/v2` (current; v1 is read through an upgrade): one decision per line | `review:gold` (only a decision whose `gate` names a round and its signer, taken as written until G6 checks it against a signed round file, or a v1 human decision), `review:near_gold` (any other) | `gold`, `near_gold` |
| `staged` | `mailroom-labels/staged/v1`: one row per document of a staged overlay cut (rc.19), with `fields.<f>.{value, presence}` | `staged` | `staged` |
| `transformed` | `mailroom-labels/transformed/v1`: one row per (document, field) a versioned transform derives from the MAUD and CUAD expert labels, with `status` and a `trace` of hashes and offsets (no tier key; a trace grade that contradicts the status, or any other status, is a `malformed_record`; ADR-0017) | `transformed:exact`, `transformed:heuristic` | `transformed_exact`, `transformed_heuristic` |

The Hub has two ranks because the sandbox treats them differently: interim `gap_fill` and
`derived` replace a Hub documented absence or `not_applicable` (`apply_overlay` skips only
a populated Hub field), while a near_gold label never replaces any Hub presence code
(`apply_near_gold`). The mailroom precedence is `review:gold`, `interim:correction`,
`transformed:exact`, `staged`, `hub`, `review:near_gold`, `interim:gap_fill`, `interim:derived`,
`hub:absent`, `near_gold`, `transformed:heuristic`: `staged` sits just above `hub` and the older
ranks keep their order (ADR-0011); an exact transformed label sits just above `staged`, its
documented absences included (a CUAD absence is an exhaustive expert annotation), and a heuristic
one is last until its rank evaluation (ADR-0017).

**Review rows v2 and the gate.** A v2 decision is a v1 decision plus `reviewer.id` and
`reviewer.initials` (id a name or null, initials 2 to 6 capital letters or null) and a `gate`
block, null or `{round_id, basis, signed_by}` with `basis` one of `human_decision`,
`human_audit`, `model_accept_in_passed_round` or `legacy_human` and `signed_by` initials or
null. Only a decision whose gate names a round and a signature is `review:gold`; a person's
decision with no gate, or with a null `signed_by` or `round_id`, is `review:near_gold`. A
signature that is not initials, or a signed `human_decision` or `human_audit` row whose
reviewer has no initials, is a `malformed_record`, and so is a v1 row whose reviewer already
carries an `id` or `initials` (the upgrade never overwrites them). A v1 human decision upgrades to the gate
`{round_id: null, basis: legacy_human, signed_by: null}`, which is gold **only** in a review
snapshot the client profile pins under `legacy_gold_reviews` (snapshot id and manifest hash:
the committed pre-gate desk decisions, `gold-review-2026-11-18-r2`); in any other v1 snapshot
it is `review:near_gold`. `legacy_human` in a native v2 file is never gold. A basis that does
not fit the reviewer (`human_*` from a model, `model_accept_in_passed_round` from a person) is
a `malformed_record`. `import-review` writes v2 with a null `gate` and null reviewer id and
initials, so a desk log or decision file imported today is silver (`review:near_gold`), a
person's decisions included; a decision line that carries its own `gate` is a rejected line.
A gold decision that confirms a Hub label (same value and presence as the field's `hub` or
`hub:absent` label, any gate basis) does not make it gold: the resolver keeps the Hub label,
status `hub`, tier ground truth, with the decision in `layers_seen`; a gold decision that
differs from the Hub's label, or where the Hub has none, is gold. The same holds for a
`staged` value: one whose value and presence equal the field's non-stale `hub` or `hub:absent`
label resolves as that Hub label (status `hub`, tier ground truth, the staged row in
`layers_seen`), so only a cell where the staged value differs from the Hub becomes silver.

**Tiers.** The profile's `tiers` puts every status word in exactly one label tier: `gold`
(`gold`), `ground_truth` (`hub`, `transformed_exact`) and `silver` (`interim`, `near_gold`, `staged`,
`transformed_heuristic`). A status in
no tier or in two fails the profile load. Every `FieldLabel` carries its `tier`;
`scorable_fields` ignores it, so silver stays scorable. "silver" is never a status word. The
label `tiers` map is not a field's own `tier` key (`tier1`, `tier2` under `classes.<c>.fields`),
which says how much a field weighs.

The exact field-by-field shapes are in the `layers.py` docstring. The client profile's
`precedence` orders the ranks (highest first); a rank it leaves out is never truth, and
`interim:disputed` can never be listed. A label whose content hash or class disagrees with
the Hub corpus index is stale: it is never truth, and its document is unverified, so the
document has no scorable fields but does not block any other. A staged label's subclass is
the sandbox's reviewed subclass correction, not a disagreement: it becomes the document's
subclass, and only two staged labels naming different subclasses make the document stale
(and `verify` reports a `staged_subclass_conflict` error naming the document and the
snapshots on each side). `DocumentLabels.subclass_source` says where the subclass came from:
`hub` (the corpus index), `staged` (a staged correction) or `layer` (no index entry). The
subclass travels on a staged row's field labels, so a staged row with no fields is a
`malformed_record`, never a correction dropped silently.

## Snapshots

A snapshot is a directory of `.jsonl` files plus `manifest.json`: every file with its
sha256, row count and byte size, the source, the layer schema, the builder, accepted
warnings, and `manifest_hash` (the canonical hash from `mailroom_record.hashing` of the
manifest without that key). Loading refuses a missing, extra, changed, truncated, grown or
reordered file, a wrong row count and a wrong manifest hash, each with its own
`ManifestMismatch.kind`, before any row is read.

## Importers

Each importer reads files already on disk, never the network, and writes a snapshot
through `build_manifest`, recording its sources (repository, revision or commit, path and
sha256 of every input file) and its builder (`mailroom_labels.importers.<kind>` and
`BUILDER_VERSION`). Building twice from the same inputs gives byte-identical files, so
`--check` rebuilds in memory and compares with the committed snapshot without writing.
`--out` must be missing, empty or an earlier build of the same snapshot id, which is
replaced whole (no file of the old build survives); anything else, an invalid snapshot id
or an unreadable option file is a usage error (exit 2, one line). The new build is written
into a temporary directory beside `--out` and swapped in only once every row is written
and its manifest validates, so a refused import or an error leaves an earlier build exactly
as it was and leaves no temporary directory behind. A crash (the process killed) between the
swap's two renames can leave the earlier build only in the hidden `.<name>.build-*/old`
directory beside `--out`; recover it by hand with `mv .<name>.build-*/old <name>` in that
parent directory (or rebuild), then delete the hidden directory.
Nothing is dropped or repaired silently: every omission, mapping and refusal is counted in
the manifest's `source` (for example `presence_mapped` for `pending_annotation` read as
`unlabeled`, `decoded_json_lists`, `not_imported`).

| Command | Reads | Refuses |
| --- | --- | --- |
| `import-hub` | `manifest.txt` and the `ground_truth` parquet shards from `fetch_hub.py`; with `--default-dir`, the `default` shards for the text check | a revision with no entry in `--pins` (`hub-revisions.yaml`), a `manifest.txt` or shard whose sha256 is not the one pinned for `--revision`, a missing shard, or one not listed in or whose sha256 differs from `manifest.txt`. Documents whose text does not hash to the Hub's `content_sha256`, or have no `doc_text`, are listed in `source.text_unverified_documents`; `source.text_check.run` says whether the check ran, and without `--default-dir` it did not, so `verify` warns `text_unchecked` (unknown unless listed, so `--strict` fails) |
| `import-interim`, `import-near-gold` | a sandbox overlay directory (`MANIFEST.json` + `.jsonl`) at a named commit | a listed file that is missing or whose sha256 differs from the overlay's `MANIFEST.json` (the overlay manifest records no row counts; the rows read are recorded in the snapshot's `source.files`), or a `.jsonl` file it does not list |
| `import-review` | review decision files and the review desk log | a source with a malformed line or a desk decision word it does not know (see below). An `unsure` desk mark is a normal outcome, never a label: it is listed under `source.undecided` (with `replaced` when a later dated human decision settled the label), and it is refused only when it cannot be ordered against a human decision on its label (see below). A decision replaced by a later decision or `unsure` mark, or by a human decision, is listed under `superseded` with its reason |

A source the importer cannot take whole is refused (exit 1, nothing written): a line that is
not a strict JSON object (a repeated key, `NaN`, `Infinity` or `-Infinity` included, or a
float such as `1e999` that overflows), lacks a required key, has a review `doc_id` or `field`
that is not a name, or would not load as a snapshot row (nested more than 64 levels deep, or a
string holding a lone surrogate) (`source.rejected_lines`), a Hub row whose
`gt_fields` or `gt_presence` is not an object (`unparseable_gt_fields`), a desk decision
word other than `keep`, `use_suggestion`, `correct` or `unsure` (`not_imported`), an `unsure` mark
that cannot be ordered against a human decision on its label (`unordered_undecided`). `--allow-rejected` writes the snapshot anyway, for inspection: the
left-out items are listed under those keys and `verify` reports each non-empty one as a
`dropped_source_data` error, so such a snapshot never passes the gate. A UTF-8 byte-order
mark at the start of a source file is skipped, not rejected.

`import-review` keeps one decision per label: a human decision beats a Claude one; among
human decisions the latest `reviewed_at` wins, compared as instants (an ISO 8601 string
with a UTC offset, or null; anything else is a rejected line). Nothing is decided by a
guess: the same instant written two ways is a tie, and an undated human decision cannot be
ordered against a dated one, so a tie or an undated decision with another value is kept
beside the winner and `verify` reports a `conflicting_decision` error (an equal value is
merged). An `unsure` mark counts as a mark: when the latest `unsure` on a label is later
than every human decision on it, those decisions are withdrawn (listed under `superseded`,
never gold) and the label stays undecided, as on the desk. An `unsure` mark that cannot be
ordered against a human decision on its label (either is undated, or the latest mark and
the latest decision are the same instant) is listed under `source.unordered_undecided`,
which refuses the import like a rejected line (`--allow-rejected` writes it, and `verify`
reports a `dropped_source_data` error).

`--known-warnings` takes `config/clients/<client>/known-warnings.yaml`, keyed by snapshot id;
each entry is `{kind, doc, field, reason}` (plus an optional `file`), needs a `reason`
(`doc` and `field` are each a string or null; a malformed entry refuses the import, exit 1), and
the importer records the snapshot's entries in its manifest. An entry accepts only a
warning raised by its own snapshot (and, with `file`, located in that data file): the same
warning from another snapshot stays unknown and fails `verify --strict`.

### Rebuild the committed snapshots

```bash
python packages/labels/scripts/fetch_hub.py --out <new empty download dir> \
    --revision ccd040f6a1b6b414bdefd161cdc622b68f6dacf8 \
    parquet/ground_truth/train/train-00000-of-00001.parquet parquet/ground_truth/test/test-00000-of-00001.parquet \
    parquet/default/train/train-00000-of-00001.parquet parquet/default/test/test-00000-of-00001.parquet
mailroom-labels import-hub --out labels/hub-ccd040f6 --profile config/clients/mailroom-dataset/profile.yaml \
    --dataset-dir <download dir> --default-dir <download dir> --revision ccd040f6a1b6b414bdefd161cdc622b68f6dacf8 \
    --pins config/clients/mailroom-dataset/hub-revisions.yaml --check
mailroom-labels import-interim --out labels/interim-2026-11-01 --source-dir <sandbox>/data/labels/interim \
    --source-path data/labels/interim --repository Exios66/local-mailroom-sandbox \
    --commit 93f298c2c03c58d36c5ef15874736c6ea211d9ab \
    --known-warnings config/clients/mailroom-dataset/known-warnings.yaml --check
mailroom-labels import-near-gold --out labels/near-gold-2026-11-17 --source-dir <sandbox>/data/labels/gold-overlay \
    --source-path data/labels/gold-overlay --repository Exios66/local-mailroom-sandbox \
    --commit 93f298c2c03c58d36c5ef15874736c6ea211d9ab --check
mailroom-labels import-near-gold --out labels/near-gold-2026-11-30-r4 --source-dir <sandbox at df4dfd1>/data/labels/gold-overlay \
    --source-path data/labels/gold-overlay --repository Exios66/local-mailroom-sandbox \
    --commit df4dfd1abdf40df875454a04371a83ac3d35a831 \
    --known-warnings config/clients/mailroom-dataset/known-warnings.yaml \
    --excerpt-policy config/clients/mailroom-dataset/overlay-import.yaml --check
mailroom-labels check-full-spans --snapshot labels/near-gold-2026-11-30-r4 --source-root <sandbox at df4dfd1>
mailroom-labels import-subclass-corrections --out labels/subclass-corrections-df4dfd1 \
    --source-file <sandbox at df4dfd1>/data/labels/review/subclass_corrections.jsonl \
    --source-path data/labels/review/subclass_corrections.jsonl --repository Exios66/local-mailroom-sandbox \
    --commit df4dfd1abdf40df875454a04371a83ac3d35a831 --check
```

`--excerpt-policy` replaces each evidence excerpt longer than the configured cap (never a label
value) by a concise excerpt: a window centred on the label value, cut at word boundaries with the
policy's marker (`importers/excerpts.py`). The span gains a `full_span` pointer (no text) and, when
the value itself is longer than the cap, `value_exceeds_cap`; the manifest records the cap, the
authority statement (the concise excerpt is the evidence of record) and counts. The earlier
imports were built without it and rebuild without it. `check-full-spans` re-derives every concise
excerpt from its pointer against a source checkout whose files have the pinned sha256.

`<sandbox>` is a checkout of the sandbox at that commit (for the 2026-11-30 snapshot, the files
at `df4dfd1` read with `git show`, for example). The committed review snapshot
`labels/gold-review-2026-11-18-r2` is **frozen: it is never rebuilt**. It was derived from the
imported snapshot `gold-review-2026-11-18` (manifest
`cf19afd1b077056bc64d2d666bafb23f2bfe301d1c3f19b64121f7e50895c6bf`, not kept in the tree), whose
decision files are project files, not in a public repository: `scripts/derive_review_snapshot.py`
copied every row and only replaced the reviewer's initials at the start of a note with
`review desk`; its manifest keeps the import's `source` (path, rows and sha256 of each decision
file and the desk log, `source.files`) and records the derivation under `source.derived_from`.
The recipe that wrote it cannot reproduce it today: `import-review` now writes
`mailroom-labels/review/v2` and the derivation copies its source's layer schema, so a rebuild
would be a v2 snapshot with another manifest hash. The client profile pins this snapshot's id
and manifest hash under `legacy_gold_reviews`, and only that pinned v1 snapshot reads its 8 human
desk decisions as gold `legacy_human`; a pinned id that loads with another hash or layer schema
is a `legacy_pin_mismatch` error in `mailroom-labels verify`, never 8 gold labels silently read
as near_gold. `derive_review_snapshot.py` stays for new review snapshots, which are v2 and
silver until a signed gate round.

A committed snapshot is never rewritten in place: `--check` must report it identical, with one
known exception. `labels/hub-ccd040f6` is a `mailroom-labels/hub/v1` snapshot, and `import-hub`
now writes `mailroom-labels/hub/v2` rows with the three routing keys (ADR-0027), so its
`import-hub ... --check` line above reports `DIFFERS` (exit 1) against the committed v1 files.
That snapshot is **frozen** like the review snapshot above: it stays as committed and reads
through the v1-to-v2 upgrade with the routing keys null, so its labels and scores are
unchanged; the recipe above records how it was built. A rebuild of that revision is written as
a new v2 snapshot with a new id, as any intended data change is. An intended
data change is written as a new snapshot (a new `--out labels/<new-id>` and a new id), after which
the profile, known warnings and reports are pointed at the new snapshot, `mailroom-labels verify`
runs on the set and `labels_report.py` refreshes the reports; the golden counts in
`tests/test_real_snapshots.py` change only for that intended data change.

## Boundaries

`mailroom_labels` imports `mailroom_record` and no other workspace package
(`tests/test_boundaries.py`). Library code names no class or field: they are profile data.

## Using a label set (what the Dojo codes against)

```python
from mailroom_labels import load_label_set, load_profile

labels = load_label_set(["labels/hub-ccd040f6", "labels/interim-2026-11-01",
                         "labels/near-gold-2026-11-17", "labels/gold-review-2026-11-18-r2"],
                        load_profile("config/clients/mailroom-dataset/profile.yaml"))
labels.snapshot_id          # member ids, sorted, joined with "+"
labels.manifest_hash        # hash_obj of the sorted [snapshot_id, manifest_hash] pairs
for doc in labels.documents():   # resolved DocumentLabels, sorted by document id
    doc.scorable_fields, doc.fields
labels.snapshot_refs()      # [{snapshot_id, kind, manifest_hash}, ...]
labels.label_snapshot_ids() # Run.label_snapshot_ids: ["<snapshot_id>@<manifest_hash>", ...]
# or a named set of config/clients/mailroom-dataset/label-sets.yaml:
from mailroom_labels import label_set_directories
current_dirs = label_set_directories("config/clients/mailroom-dataset/label-sets.yaml", "current", "labels")
```

`documents()` and `document(id)` hand out copies of list and dict label values, so
changing a value you were given never changes the label set; a document's `fields` and
`untrusted` are read-only views and the models are frozen. That is the whole guarantee:
a deliberate write through `__dict__` or `object.__setattr__` is not defended against (a
document with no list or dict value is the stored object itself), and `profile` is not
deep-frozen. A snapshot manifest stores `source` and `known_warnings` deep read-only
(`stored_source`, `stored_known_warnings`: read-only views and tuples) and its `source`
and `known_warnings` hand out fresh copies. A `DocumentLabels` copies (`copy.deepcopy`)
and pickles; a `LabelSet` does neither.

`load_label_set` verifies every manifest, runs the quality gate and raises
`QualityGateFailed` (with the full report) when it finds an error or a warning that the
snapshot raising it does not accept: it is strict by default, the same rule as
`verify --strict`, so a run can never be scored against a set that does not pass
`mailroom-labels verify --strict` (for example a Hub import whose text was not checked,
which only warns `text_unchecked`). `strict=False` loads such a set for inspection, with
the warnings in `report`; a scorer never passes it.
