# Changelog

Every notable change to this workspace, newest first. The format follows
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and releases follow
[Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html) (ADR-0024).

**How to use this file**

- **Every pull request adds its line under `## [Unreleased]`**, in the group that fits:
  Added, Changed, Deprecated, Removed, Fixed or Security. One line per pull request, written
  for a reader who did not see it: what changed and why it matters, the area in bold, and a
  link to the pull request.
- **A release** moves the `[Unreleased]` lines under a new `## [X.Y.Z] - YYYY-MM-DD`
  heading, adds a two-line summary, and updates the links at the bottom; the tag
  `vX.Y.Z` goes on the commit on `main` that carries it.
- **When to release:** `make release-check` (`scripts/suggest_release.py`) counts the
  changes since the last tag, suggests the next version once a threshold in
  `config/release/policy.json` is met, and lists any squash-merged pull request this file
  misses, with a draft line for it. Merge commits (promotions and back-merges) are not
  counted or checked: the squash commits they carry are.
- While the version is 0.y.z, a breaking change bumps the minor version, a feature the
  minor version, and a fix or a docs-only release the patch version. 1.0.0 is the owner's
  call.
- To roll back to a release, check out or branch from its tag, for example
  `git switch --detach v0.0.1`.

## [Unreleased]

### Added

- **launcher:** The launcher package and its `mailroom` command (tracker #75, step C1): it mounts
  the record, labels and Dojo commands unchanged, registers every command with one effect class in
  `config/commands/registry.v1.yaml`, and refuses `spend`, `write-config`, `hosted-write` and
  `destructive` commands to callers with no terminal (exit 3) before they run; `mailroom commands
  check` compares the registry with the live commands and the generated reference ([#131](https://github.com/Exios66/mailroom-dojo/pull/131)).
- **docs:** The live-run launcher design and ADR-0029 (proposed): the `mailroom run` commands, run
  spec, preflight and spend gate are to be built before the engine, and live runs start through a
  temporary `sandbox-bridge` backend that drives a pinned sandbox checkout until the engine's
  `native` backend replaces it ([#130](https://github.com/Exios66/mailroom-dojo/pull/130)).

### Changed

- **docs:** The records of the v0.2.0 release: the project memory's rulings that shipped in
  it say so, its branch auto-delete gotcha covers 2026-12-11 and a tag gotcha is added, the
  wiki is re-ingested from `main` at `d52856f`, and the synthesis pages say what v0.2.0
  released. ([#134](https://github.com/Exios66/mailroom-dojo/pull/134))

## [0.2.0] - 2026-12-09

The release that prices runs: an OpenRouter price sheet v2 with backend profiles, a run
layer for calls, tokens, latency and cost, document outcomes and the archive gate's rates,
the engine's policy schema and compiler, ratio and ordinal scorers for the merger fields,
transformed label status words, phrase grounding of entity names in the factuality audit,
and the first gold gate round tooling (cells, audit sample and blind packet).

### Added

- **dojo:** Two bundled scorer plug-ins for the merger fields built from MAUD (build plan
  Task 2): `ratio` scores an exchange ratio 1 only when it equals the label at the label's
  precision (`0.45123` against `0.4512` matches, `0.4513` does not), and
  `matching_right_period_ordinal` gives credit by step distance on the business-day scale
  (1, 0.667, 0.333, 0; registered in `config/thresholds.yaml`); `continuous` and
  `no_matching_right` score 1 only against themselves (the design's `none` was renamed by owner
  ruling 2026-12-08: `none` is a null word, so its label would be skipped as empty). A label the
  scorer cannot read, such as a ratio collar, is listed as unscorable instead of counting as 0,
  whether or not a prediction exists, and whatever type a prediction switches the field to; to
  decide, every plug-in is now probed with a `NO_PREDICTION` sentinel and may raise
  `UnscorableExpected` to mark its label unscorable (any other error means the label is
  readable), and the audit then reads that label as matching nothing. Closed-type fields fold
  onto their vocabulary before scoring, and a profile may not switch a field without a
  vocabulary to a closed type. No existing field changes type, so no current score moves. ([#123](https://github.com/Exios66/mailroom-dojo/pull/123))
- **engine:** The policy compiler (step E2): a policy file under `config/policies/` is loaded, validated and hashed, every cross-reference is checked at compile time (nodes, destinations, review causes, threshold registry ids, toggles), and one condition evaluator routes a handoff through its ordered rules; a provider or model key, or a number, anywhere in a policy is refused at load, and a test scans the committed policies and prompts for provider and model names; a toggle registry gives every switch an owner, a test and an expiry with capped live experiments, and names the nodes whose routes may read it (`START` for the entry route); `mailroom-engine graph --policy <name>` draws the graph from the compiled file; and a `legacy` skeleton is held equal to a capture of the vendored llm-mailroom route table ([#122](https://github.com/Exios66/mailroom-dojo/pull/122))
- **labels:** Two new label status words for labels derived from the MAUD and CUAD expert
  label sets: `transformed_exact` (ground truth, ranked just above the staged cut, its
  documented absences included) and `transformed_heuristic` (silver, ranked last), read from a
  new `transformed` snapshot kind with a per-cell trace (ADR-0017). Every copy of the status,
  rank and layer lists (profile, dictionary, glossary, Dojo constants) moves with them; the
  regenerated profile re-versions every schema lineage with no field changed. ([#121](https://github.com/Exios66/mailroom-dojo/pull/121))
- **dojo:** The run layer's first chunk (issue #49, D5): `score_run_layer` reads every model
  call of a sealed run through one reader, whatever the backend, and reports, for the run and
  for each (agent, model) pair, call counts, tokens, latency (mean and percentiles), tokens per
  second, error rate, completion classes (length finish and context overflow kept apart; a
  tool-call finish counts as completed) and
  token-priced cost from a versioned price sheet in `config/prices/`; for the run only, the
  share of documents finished (it and the error rates carry an exact 95% interval) and the
  cost per document, which it also gives per class when the
  caller passes the classes. A field a backend does not report is missing with one reason,
  never zero or a partial sum, and a new backend label needs no code change.
  ([#119](https://github.com/Exios66/mailroom-dojo/pull/119))
- **dojo, config:** One OpenRouter price log for the run layer (issue #49, D5 part 2a):
  `config/prices/token-prices.v2.yaml` prices every chat and decision model in OpenRouter's two
  catalogs with a token price (438 chat, 40 decision; free, per-request, router-priced and
  time-of-day-priced models are listed as skipped with their reason), each with its endpoint,
  billing (decision models are priced on input tokens only; one billed on output is refused), dated snapshot slug, context and
  output limits, source and date, written by a script from saved catalogs (each pinned in the
  sheet by its SHA-256) whose `--check` reports price drift; a roster of the 59 models the sandbox evaluated or configured
  (`config/prices/evaluated-models.yaml`), each priced, skipped with a reason or flagged as no
  longer listed; and one backend profile per launch path in `config/backends/`, with OpenRouter
  the default, its endpoints (chat and Decisions API) and each role's default model, so a run may
  use any priced model, not only the sandbox's 16.
  ([#124](https://github.com/Exios66/mailroom-dojo/pull/124))
- **dojo:** Document outcomes and the archive gate's rates (D6, first part): every scored document of a run is graded correct, review, unscorable, wrong or crash, per label tier slice, with a cause code and a utility (a class mismatch on an archive counts as a wrong archive; while the class label tier is unpublished it is flagged, counted per slice and per row, and its rows say `mixed` rather than a clean gold status); the review, correct-archive and wrong-archive rates carry exact binomial intervals, and the quality bar and utility weights are provisional entries of the threshold registry, never code ([#118](https://github.com/Exios66/mailroom-dojo/pull/118))
- **dojo:** Gold gate rounds can be prepared: `gate_round.py` builds a round's cell list from
  the rc.19 promotion queue (dev only, held-out documents refused, values named by hash), draws
  the seeded, stratified audit sample from the registry's `gold_gate` policy, and writes the blind
  review packet a person fills in, which never shows a candidate's source, tier or queue and is
  refused inside the repository
  ([#101](https://github.com/Exios66/mailroom-dojo/pull/101)).

### Changed

- **docs:** Cuts v0.2.0: the thirteen pull requests merged into `develop` since v0.1.0 move under
  this heading, ahead of the promotion of `develop` to `staging`.
  ([#126](https://github.com/Exios66/mailroom-dojo/pull/126))
- **labels:** The field evidence report and the label EDA digest no longer record the scoring
  profile's whole-file sha256. The report records `scoring_fields`, the sha256 of only what it
  reads from it (each profile field's type and offering subclasses, canonical JSON, form
  `mailroom-labels/scoring-fields/v1`); the digest records the same `scoring_fields` hash, so
  the two stay in step. An edit to a threshold, an audit or a vocabulary in
  `scoring.yaml` now leaves both reports byte-identical and re-versions no schema lineage (owner
  ruling 2026-12-09). Changing the header re-ran the report step once: the 2026-12-09 reports
  and 62 lineages re-versioned with no field changed, the last re-version a scoring-only edit
  causes; the 2026-12-08 reports stay as written. ([#128](https://github.com/Exios66/mailroom-dojo/pull/128))
- **docs:** The records of the v0.1.0 release: the release plan's outcome, a README that lists
  whole-run scoring, the offline intake classifier and document roles, status lines that match
  what is on `main`, and two promotion steps: check that GitHub did not delete `develop` or
  `staging` on merge, and read changes only on the target when the combined diff is reviewed. ([#117](https://github.com/Exios66/mailroom-dojo/pull/117))
- **dojo tests:** The Dojo test suite review of 2026-12-08, logged in `docs/test-suite-log.md`:
  28 deliberate mutations across scorers, tiers, `score_run`, statistics, the judge band,
  applicability, label folding, fit admission and the intake classifier; new cases or assertions
  for the four that no test caught (a loss is as significant as a gain, a bound equal to the risk
  clears it, a review rate at the ceiling is no breach, a short token is not searched inside a
  label); the work-time budgets read CPU time, so other processes' load no longer counts against
  them; two near-duplicate tests folded into tables. Scoring
  code is unchanged. ([#120](https://github.com/Exios66/mailroom-dojo/pull/120))
- **dojo:** The factuality audit grounds an entity name (`entity_name`, `insured_party`,
  `insurer`, `parties`, `recipient`, `sender`, `signatories`) only when the document holds it as
  a phrase (its words together and in order, `phrase_support` at least 0.94), not when 70% of
  its words appear anywhere; every other field keeps token coverage. A value of stopwords only
  is never grounded, and one over 256 characters must be an exact phrase. Every number of the
  rule (the cut-off and its search limits) is set in the profile's audit section and hashed into
  it; none has a code default. On mailroom-dataset dev
  ground truth this cuts the share of one-word-swapped names accepted from 19.1% to 1.2% while
  keeping 90.6% of true names (93.4% before). Hallucination rates on those fields change from
  the next run. Owner ruling 2026-12-07; the fit is in `docs/label-roadmap/2026-12-07/`.
  ([#113](https://github.com/Exios66/mailroom-dojo/pull/113))

### Fixed

- **dojo:** the OpenRouter price sheet builder prices a model whose prompt and completion
  rates are 0 but whose cached prompt tokens cost money (a paid cache-read rate), instead of
  skipping it as `free`; a paid cache-write rate alone, which the sheet keeps but never applies,
  still leaves it `free`. The price sheet, backend profile and roster loaders refuse with a
  `ConfigError`, instead of hanging, a file whose mapping or list holds itself (a YAML alias loop)
  and a file that expands past 100,000 values (a YAML alias bomb). The committed sheet is
  unchanged.
  ([#127](https://github.com/Exios66/mailroom-dojo/pull/127))
- **scripts:** `make docs-sync DOCS_SYNC_ARGS="--fix --pr N"` no longer gives this pull
  request's number to an `[Unreleased]` line that an earlier pull request left with its `#PR`
  placeholder and this branch moved or reworded. It reads the whole diff: a moved line stays the
  base's, a line filled by hand is accounted for, and when a base placeholder line was reworded
  or deleted it fills none of the branch's placeholders and reports them instead. ([#125](https://github.com/Exios66/mailroom-dojo/pull/125))

## [0.1.0] - 2026-12-07

The first release to reach main through staging (ADR-0021). It adds whole-run scoring from
the record, the label tier as a key of each result, the offline intake classifier, AURC in
the threshold fit, the rc.19 silver review lists, the first synthetic claims routing steps,
run-scope stage contracts, and the docs-sync and review-feedback tooling.

### Added

- **docs:** The plan for this first production release: cut v0.1.0 on `staging`, promote
  `staging` to `main` gated on the merged result, tag the merge commit, then finish the
  ADR-0021 cutover; it lists the owner settings that block it, among them `main`'s
  linear-history rule, which would refuse the promotion's merge commit.
  ([#114](https://github.com/Exios66/mailroom-dojo/pull/114))
- **labels:** The Hub snapshot keeps each document's source corpus, its role in a claim file
  and its matter (`hub/v2`; a v1 snapshot reads with all three empty), the first step for the
  synthetic insurance claims of `ideal-claims-machine`, which ADR-0027 makes ground truth
  reported by source corpus; the design plans the rest (attachments by role, packages apart,
  the new lines' subclasses, splits by matter).
  ([#104](https://github.com/Exios66/mailroom-dojo/pull/104))
- **dojo:** `score_run` scores a whole sealed run from the record into a frozen, hashed scorecard: the run is verified and read up to its last seal only, the stage contract leaves broken documents out (counted per rule) and refuses a run that fails a run-scope rule, every document lands in one counted bucket, and trusted and silver rows are never pooled (#48, [#106](https://github.com/Exios66/mailroom-dojo/pull/106)).
- **labels:** Documents route by their role in a claim file: the client's
  `document-roles.yaml` says which roles speak for the claim, which are attachments and which
  are packages, and `verify --document-roles` fails a role the file does not list (never read
  as claim-level) and a package beside the documents it repeats. A document with no role reads
  as before. The design adds the email-header re-pin of the Hub, the larger synthetic corpus
  and the correspondence swap.
  ([#105](https://github.com/Exios66/mailroom-dojo/pull/105))
- **docs:** ADR-0028 (proposed) and its design: a Digital Forensics Expert that triages claim
  attachments by role, builds archive packages and owns a client-declared `other` class. It is
  a toggle, off by default: with it off a run counts and scores the same documents with the
  same values, and `other` documents are counted apart as out of scope. It adds to ADR-0027's
  scoring and never changes it.
  ([#109](https://github.com/Exios66/mailroom-dojo/pull/109))
- **dojo:** An offline intake classifier beside the sorter (issue #79): `mailroom-dojo
  intake-classifier train|diagnose|disagree` trains a small TF-IDF classifier on `pool` and
  `calibration`, reports its diagnostics on `dev`, and flags documents where its class
  disagrees with a sorter run, as a free second opinion that is never a prompt input; its
  settings live in `config/intake-classifier.yaml`.
  ([#88](https://github.com/Exios66/mailroom-dojo/pull/88))
- **governance:** A self-improvement loop for the review bots and the project memory: every
  handled bot finding, bot silence and agent mistake gets a line in
  `docs/review-feedback/observations.jsonl`, checked in `make test`; a weekly round reads the
  digest and refines the bot rules, the reviewer's lessons and the memory (ADR-0023). Adds
  Bugbot's rule file. ([#73](https://github.com/Exios66/mailroom-dojo/pull/73))
- **common:** Stage contracts gain run-scope rules (legacy contract v2): an empty run is
  refused instead of reported clean, a document missing from the run header leaves the
  headline, and torn import lines and missing provenance in the header are warned about.
  ([#96](https://github.com/Exios66/mailroom-dojo/pull/96))
- **dojo:** The threshold fit now reports each routing score's AURC (area under the
  risk-coverage curve) beside its signal check, with a perfect ranking's AURC for scale, so
  routing scores can be compared by how well they order documents for review; the fitted
  file moves to `mailroom.thresholds_fitted/v3`
  ([#92](https://github.com/Exios66/mailroom-dojo/pull/92)).
- **labels:** The rc.19 silver promotion queue is in the repository as the label repair
  campaign's work list: 7,474 silver candidates with their values, sources and role in the
  current extraction schemas. Held-out documents are left out; committing the values is an
  owner ruling recorded in the label rules. ([#95](https://github.com/Exios66/mailroom-dojo/pull/95))
- **labels:** A review list of the rc.19 silver labels cut down to the fields each document
  type's core extraction schema needs (class core and family fields): 3,291 promotion
  candidates in review order and a per-field catalog with per-split counts of documents,
  candidates and existing gold, held-out never counted and no label value. 901 candidates are
  eligible for the first gold gate rounds, on six provisional fields in `dev`.
  ([#98](https://github.com/Exios66/mailroom-dojo/pull/98))
- **governance:** `make docs-sync` and the `docs-sync` skill keep the knowledge wiki,
  `CHANGELOG.md` and facts repeated across the docs in step: one run reports a stale wiki
  ingest, work-in-progress rows for merged pull requests (with `--github`, also for closed and
  newly opened ones and moved heads), merged pull requests the changelog misses, broken version
  links, `#PR` placeholders and every fact in `config/docs-sync/claims.json` that disagrees with
  its source. `--fix` repairs the claims and the changelog; wiki findings are repaired by hand.
  `cut-release` moves `[Unreleased]` under a new version. Every build holds the claims and the
  changelog's section order and version links; placeholders and coverage are checked on demand.
  ([#108](https://github.com/Exios66/mailroom-dojo/pull/108))

### Changed

- **docs:** The knowledge wiki's work-in-progress page lists the pull requests that are on
  `staging` but not on `main` yet, and the changelog gains the missing line for #111.
  ([#112](https://github.com/Exios66/mailroom-dojo/pull/112))
- **dojo:** The intake classifier's subclass model now trains with class-balanced weights,
  set per level in `config/intake-classifier.yaml` (`class_weight`: subclass `balanced`, class
  `none`, which trains exactly as before), so rare subclasses pull as hard as common ones; each
  model file records its weighting; the model file schema is now `mailroom-dojo/intake-classifier/v2`,
  so a model file from before this change is refused by its schema and must be retrained;
  the config's schema is now `mailroom-dojo/intake-classifier-config/v2`, since `class_weight`
  is a required key. ([#103](https://github.com/Exios66/mailroom-dojo/pull/103))
- **docs:** The README now says what the workspace runs today, which commands exist and which
  packages are still a scaffold, with a reading map; the knowledge wiki is re-ingested and its
  work-in-progress, schema, Dojo and overview pages are current with `main`
  ([#100](https://github.com/Exios66/mailroom-dojo/pull/100)).
- **governance:** The label rules name the one sanctioned held-out use, the subclass
  replication check in schema derivation, and record the owner's rulings that pooled evidence
  counts and evidence bars leave held-out out.
  ([#69](https://github.com/Exios66/mailroom-dojo/pull/69))
- **dojo:** Each scored result is keyed by its label tier: a trusted slice (gold and ground
  truth) and a silver slice, never pooled. Headlines, default views and the archive gate show
  the trusted slice only, calibration never reads silver, and every labelled measure must state
  its tier; the metric table moves to version 5 and gains nine planned labeling benchmark rows
  (ADR-0026). ([#89](https://github.com/Exios66/mailroom-dojo/pull/89))

### Fixed

- **prompts:** The corporate-records prompts read an execution signature on every record in a
  bundled filing, not only the first record; every other value still comes from the first
  record, and a Secretary of State's certifying signature or a notary acknowledgment does not
  count as one. ([#86](https://github.com/Exios66/mailroom-dojo/pull/86))
- **ci:** The release-suggest job skips its suggestion when fetching the version tags fails,
  instead of counting from whatever stale tags the checkout holds, which could suggest a release
  from the wrong baseline (carries #80). ([#111](https://github.com/Exios66/mailroom-dojo/pull/111))
- **governance:** The guard tests' fake `grep` and `curl` now start on the test's own Python
  instead of the `python3` found on `PATH`. On CircleCI that `python3` is a pyenv shim that runs
  `grep` itself, so the fake `grep` called itself without end and the `lint` job timed out on
  every pull request. ([#107](https://github.com/Exios66/mailroom-dojo/pull/107))

- **labels:** The resolver's random-input invariant test no longer fails now and then on a
  cell the Hub labels twice (a `hub` and a `hub:absent` row) where the winning gold or
  staged label equals the `hub:absent` row: that resolves as the `hub:absent` label (ground
  truth), as the resolver's documented rule says. Four inputs are pinned as fixed examples.
  The resolver itself is unchanged.
  ([#97](https://github.com/Exios66/mailroom-dojo/pull/97))

- **labels:** The evidence bars and family member eligibility are sized on the pool,
  calibration and dev documents only, as the pooled counts already were. The class bars
  drop (contract 25 valued and 10 confirming, corporate_record 20 valued, correspondence
  16 and insurance_claim 17 confirming, merger_agreement 10 valued), four corporate record
  subclass fields clear `too_little_truth`, and no field changes status. `contracts.yaml`
  gains a `withheld` record for fields kept out of the contracts by an owner ruling
  (`instrument_kind`) and a provisional `officer_title` contract.
  ([#93](https://github.com/Exios66/mailroom-dojo/pull/93))

- **labels:** The schema selection refuses a family with one member. One member always meets
  the family quorum, so a one-member family let a field unique to that subclass enter as a
  family add and skip the subclass-add bar (held-out replication, stability and the owner's
  sign-off). A family's `rulings` that is not a list is now a configuration error.
  ([#99](https://github.com/Exios66/mailroom-dojo/pull/99))

## [0.0.1] - 2026-12-05

The first pre-release. It collects the groundwork of the lean Mailroom rewrite from the
first commit to this release: the run record, the shared libraries, labels with tiers, the
Dojo scoring core, the review desk, the engine scaffold, the v1 extraction schemas and their
specialist prompts, and the rules, CI and wiki that hold the work together.

### Added

#### Packages and code

- **record:** The append-only, hash-chained run record and its store: an event log with one
  hash chain per document, chained seals, content-addressed blobs with tombstones, and
  read-time schema upgrades (ADR-0001 to ADR-0005).
  ([#2](https://github.com/Exios66/mailroom-dojo/pull/2))
- **common, dictionaries:** The two shared leaf packages: an error family, a strict YAML
  loader with typed overlays, canonical hashing, JSONL IO, logging with secret redaction,
  and versioned vocabularies (ADR-0007); with the workspace's dev tooling and gates.
  ([#6](https://github.com/Exios66/mailroom-dojo/pull/6))
- **record:** Import sandbox run folders as records (idempotent, free text kept only as
  hashes), rebuild the floor replay timeline, pack, unpack and prune runs, and the stage 1
  gate (ADR-0006). ([#13](https://github.com/Exios66/mailroom-dojo/pull/13))
- **labels:** Versioned, hash-checked label snapshots with tamper detection, four label
  layers resolved by a profile-driven precedence, a strict quality gate, coverage reports,
  importers that refuse to drop source data, the `mailroom-labels` command and the real
  label data. ([#5](https://github.com/Exios66/mailroom-dojo/pull/5))
- **dojo:** The Dojo scoring core, ported from llm-dojo-scoring 0.30.1, with a validated,
  hashed per-client scoring profile in place of global settings and hard-coded tables.
  ([#7](https://github.com/Exios66/mailroom-dojo/pull/7))
- **desk:** The human review desk, step D1: enqueue, the queue fold, the review policy and
  reviewers, event-sourced on the run record so a restart loses nothing (ADR-0008).
  ([#9](https://github.com/Exios66/mailroom-dojo/pull/9))
- **dojo:** Statistics (bootstrap, Wilson, calibration, ranking, cutoff search and paired
  run comparison), the `Measure` type and the flat metric table (steps D1 and D2), and the
  port plans. ([#8](https://github.com/Exios66/mailroom-dojo/pull/8))
- **labels:** The core schema inputs and label tiers: the 2026-11-30 near-gold labels, the
  reviewed subclass corrections, the runbook-v2 split, and the field evidence report with
  provisional evidence rules (core plan 0.1 to 2, gold gate G1).
  ([#20](https://github.com/Exios66/mailroom-dojo/pull/20))
- **labels:** Field contracts for 45 core and add-on fields, checked against the client
  profile; urgency gets its four-level scale.
  ([#24](https://github.com/Exios66/mailroom-dojo/pull/24))
- **labels:** The v1 schema lineages: one core per class, a family layer and one schema per
  subclass, derived from the field evidence report and logged in a hash-chained admission
  log, with a calibration sweep of the family policy (G2).
  ([#29](https://github.com/Exios66/mailroom-dojo/pull/29))
- **dojo:** Scoring on each document's effective extraction schema, with results reported
  per label tier (G3). ([#53](https://github.com/Exios66/mailroom-dojo/pull/53))
- **desk:** Case actions (assign, claim with a lease, release, escalate, defer, reopen,
  resolve), the case view and label export (steps D2 and D3).
  ([#18](https://github.com/Exios66/mailroom-dojo/pull/18))
- **dictionaries:** Every review cause names a family that says whether it counts as a
  review and whether a production policy may park on it, so outages no longer inflate the
  review rate; with the predecessor lessons design.
  ([#60](https://github.com/Exios66/mailroom-dojo/pull/60))
- **common:** The stage contract checker, the legacy stage contract (12 rules) and its
  command (M1). ([#65](https://github.com/Exios66/mailroom-dojo/pull/65))
- **engine:** The engine go decision, the E1 scaffold with its boundary test, the
  no-patch-layer scan, and ADR-0013 (the policy file is the graph) and ADR-0014 (no patch
  layer). ([#16](https://github.com/Exios66/mailroom-dojo/pull/16))
- **common:** The threshold registry, `config/thresholds.yaml`, which names every number
  the workspace decides with, each with a reason and its source.
  ([#61](https://github.com/Exios66/mailroom-dojo/pull/61))
- **labels:** Generated `core_v1` specialist prompts, one per class core and per subclass,
  built from the v1 schemas and field contracts, with a drift check in `make check`
  (ADR-0018, ADR-0019). ([#32](https://github.com/Exios66/mailroom-dojo/pull/32))
- **dojo:** `mailroom-dojo fit`: per-class cost-minimising routing cutoffs fitted on the
  calibration set, with out-of-fold rates and bounds, a signal check that sends no-signal
  classes to review, and a hashed fitted file that `fit --check` verifies.
  ([#67](https://github.com/Exios66/mailroom-dojo/pull/67))
- **dojo:** A judge band fitted per class and subclass (below it reviews, above it
  archives, inside it goes to the judge), kept only where the judge meets its quality bar.
  ([#68](https://github.com/Exios66/mailroom-dojo/pull/68))
- **labels:** The v2 insurance and corporate record schemas: the insurance core adds
  insurer and date filed, and corporate records gain a governing records family.
  ([#76](https://github.com/Exios66/mailroom-dojo/pull/76))
- **labels:** A held-out-free label EDA for every class (field profiles, co-occurrence,
  clause clusters, deal points, family checks), a dated digest with `--check`, and a review
  notebook. ([#90](https://github.com/Exios66/mailroom-dojo/pull/90))

#### Designs, plans and label work

- **plans:** The merger and contract schemas design, from MAUD and CUAD.
  ([#22](https://github.com/Exios66/mailroom-dojo/pull/22))
- **labels:** The draft gold gate round-one review packet for the class cores with no gold
  yet. ([#28](https://github.com/Exios66/mailroom-dojo/pull/28))
- **labels:** A counts-only silver-label gap catalog (942 rows) for the label repair
  roadmap. ([#27](https://github.com/Exios66/mailroom-dojo/pull/27))
- **plans:** The Mailroom MCP gateway design across pipeline, scoring and archive.
  ([#44](https://github.com/Exios66/mailroom-dojo/pull/44))
- **plans:** The MAUD and CUAD schema build plan, with the owner's approval conditions.
  ([#35](https://github.com/Exios66/mailroom-dojo/pull/35))
- **plans:** The agent development loop design: hand-off cards, a finding taxonomy, tiered
  review and telemetry for the agents that build this repository.
  ([#72](https://github.com/Exios66/mailroom-dojo/pull/72))
- **adr:** ADR-0025: one `mailroom` command, owned by the launcher, over a registry where
  every command declares its effect class, shared by the CLI, the TUI and agents.
  ([#77](https://github.com/Exios66/mailroom-dojo/pull/77))

#### Governance, CI and the knowledge wiki

- **governance:** Agent guidance (`CLAUDE.md`, `AGENTS.md`), the PR flow, the session-link
  guard, guard hooks and their tests. ([#4](https://github.com/Exios66/mailroom-dojo/pull/4))
- **wiki:** The knowledge wiki of the workspace and its graph, with `make wiki` and
  `make wiki-check`. ([#19](https://github.com/Exios66/mailroom-dojo/pull/19))
- **wiki:** Work-in-progress tracking and the wiki-upkeep rule that makes the wiki every
  agent's first resource reference. ([#23](https://github.com/Exios66/mailroom-dojo/pull/23))
- **repo:** The PR template, review-bot configs, and the test-suite and file-organization
  rules. ([#26](https://github.com/Exios66/mailroom-dojo/pull/26))
- **agents:** The label-work and parallel-work rules.
  ([#30](https://github.com/Exios66/mailroom-dojo/pull/30))
- **agents:** The roadmap trackers rule: read the tracker, claim the step, record shipped
  work with its evidence. ([#34](https://github.com/Exios66/mailroom-dojo/pull/34))
- **ci:** The develop, staging and main promotion pipeline with its `promotion-path` CI job
  (ADR-0021); CI runs the full session-link guard and the governance tests.
  ([#63](https://github.com/Exios66/mailroom-dojo/pull/63))
- **agents:** A running project memory catalog under `.claude/`.
  ([#62](https://github.com/Exios66/mailroom-dojo/pull/62))
- **release:** This changelog, semantic versioning (ADR-0024) and `make release-check`,
  which suggests the next release from the changes since the last tag and checks that this
  file names every merged pull request.
  ([#74](https://github.com/Exios66/mailroom-dojo/pull/74))

### Changed

- **governance:** One fresh pre-PR review per pull request, worked through a written
  checklist, in place of up to three adversarial rounds.
  ([#11](https://github.com/Exios66/mailroom-dojo/pull/11))
- **readme:** The workspace READMEs restructured for quick reading.
  ([#12](https://github.com/Exios66/mailroom-dojo/pull/12))
- **plans, adr:** The finished record plan archived; every design and decision record now
  names the others. ([#33](https://github.com/Exios66/mailroom-dojo/pull/33))
- **rules:** The label roadmap folder documented as on `main`.
  ([#64](https://github.com/Exios66/mailroom-dojo/pull/64))
- **wiki:** Re-ingests that kept the generated wiki and its status pages current.
  ([#31](https://github.com/Exios66/mailroom-dojo/pull/31),
  [#66](https://github.com/Exios66/mailroom-dojo/pull/66), [#71](https://github.com/Exios66/mailroom-dojo/pull/71))

### Fixed

- **common:** Redaction linearity tests measure CPU-time growth instead of a wall-clock
  bound, so they no longer fail on loaded CI machines.
  ([#14](https://github.com/Exios66/mailroom-dojo/pull/14))
- **record, labels:** Five hardening fixes from late review findings: overflowing floats,
  malformed review lines and oversized integers are refused or treated as absent.
  ([#15](https://github.com/Exios66/mailroom-dojo/pull/15))
- **wiki:** The generator drops relative links from quoted prose.
  ([#36](https://github.com/Exios66/mailroom-dojo/pull/36))
- **labels:** The evidence counts pool only the pool, calibration and dev splits; held-out
  documents no longer leak into them. ([#78](https://github.com/Exios66/mailroom-dojo/pull/78))

[Unreleased]: https://github.com/Exios66/mailroom-dojo/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/Exios66/mailroom-dojo/releases/tag/v0.2.0
[0.1.0]: https://github.com/Exios66/mailroom-dojo/releases/tag/v0.1.0
[0.0.1]: https://github.com/Exios66/mailroom-dojo/releases/tag/v0.0.1
