# Design integration: the engine go, the core extraction schema and the threshold method

Date: 2026-12-03. Status: proposed, for the owner's review, except Q2 and Q3 of section 7, which
the owner decided on 2026-12-03. Nothing else here is decided until the owner confirms it.

Three owner decisions landed in two days, on two branches, each written without the others:

| Date | Decision | Where it is written |
|:--|:--|:--|
| 2026-12-02 | **Go** at the gate before project 5: build the engine in this workspace now (OpenRouter the default experimental provider), then the launcher; no patch layer | `docs/plans/2026-12-02-engine-plan.md`, ADR-0009, ADR-0010, `packages/engine/` (E1 scaffold) |
| 2026-12-03 | **Core extraction schema**: start from a small evidence-backed core per class, grow one field at a time through a measured admission gate (approved, every threshold provisional) | `docs/plans/2026-12-03-core-extraction-schema-design.md`, `docs/plans/2026-12-03-core-extraction-schema-plan.md` |
| 2026-12-03 | **Threshold method**: every decision number in one registry; cutoffs fitted by expected cost, cross-fitted on dev; targets only from a measured baseline (approved; costs provisional; master design amended) | `docs/plans/2026-12-03-threshold-method-design.md`, `docs/plans/2026-12-03-threshold-method-plan.md`, `docs/specs/2026-11-18-lean-rewrite-design.md` |

The engine plan predates the other two, so it still says thresholds live in the policy file and
that the specialist composes its request from the whole client profile. This document finds every
place where the three disagree or leave a gap, and proposes one resolution for each. It changes no
approved text: the older documents get a dated "Update 2026-12-03" note that points here.

## 1. Findings

| # | Where | What disagrees | Proposed resolution (section) |
|:--|:--|:--|:--|
| F1 | ADR-0009; engine plan "Goal" and the 12 `policy`-home rows; `packages/engine/README.md` | "Thresholds and budgets live in one policy file" against "every decision number lives in one registry; a number in two places is an anti-goal" | The policy names each decision point by registry id; it holds no numeric literal (2) |
| F2 | Threshold design 1 and 6; engine plan E7 | `legacy` must reproduce today's hand-set cutoffs (HF-035, HF-037, HF-055, ...) for router replay and Set F, but "a cutoff is never chosen by hand" | A `reproduced` registry section, readable only by the `legacy` lineage (2.2) |
| F3 | Threshold design 6 ("the engine refuses a run whose fitted file fails `--check`"); engine boundary (no `mailroom_dojo`) | `--check` lives in the Dojo (`mailroom_dojo.fit`); the engine may not import the Dojo | The launcher's preflight runs `--check`; the engine checks only the pin and that every point resolves; the fitted-file reader lives in `mailroom_common.thresholds` (3) |
| F4 | Engine plan open question 4 (model-bound thresholds) | The plan proposes a "calibration block" in the run spec; the threshold method already binds a cutoff to the runs it was fitted on | The fitted file records its input runs' agent-to-model map; preflight refuses a mismatch. Answers open question 4 (3) |
| F5 | Engine plan E6b; port design 4.1 | The specialist "composed from the client profile's class and subclass schemas" asks for every profile field; the core design asks for exactly the run's schema version | The specialist reads the run's engine schema version (`legacy` frozen, `core` v1 and on) (4) |
| F6 | Engine plan "What `legacy` means" (open question 1); port design 4.1, D3a gate and X2 | The engine plan proposes the vendored snapshot `8cebcd86` plus the default-on hotfixes at sandbox `6cc8f74`; D3a's `legacy` extracted section is pinned to llm-mailroom `070663f` and the 0.30.0 tag | If open question 1 is accepted, D3a's `legacy` section is the vendored `EXTRACTION_SCHEMAS` at `8cebcd86` with the always-on subclass composition (HF-020, HF-023) applied, and X2 becomes "the `legacy` pin confirmed" (4.1) |
| F7 | Port design 3 (R-H); threshold design 6; core design 3 | R-H adds `client_profile_hash`, `engine_schema_version` and `engine_schema_hash`; the threshold method also needs the registry and fitted-file hashes on the run | Widen R-H before it is built, so the header changes once (5) |
| F8 | Threshold plan "Not in this plan" (D6 produces `FitRow`s); engine plan section 4 (`decision` events) | Nothing says what a `decision` event must carry for D6 to build a `FitRow` | A payload contract on `decision` events, no record schema change (5.2) |
| F9 | Threshold design (`dev`, `test`); core plan 0.2 (`pool`, `calibration`, `dev`, `heldout`) | Two names for the sealed split; the `calibration` set (1,000 documents, the largest) has no role in either design | `test` means `heldout`; the role of `calibration` is an owner question (6, Q3) |
| F10 | Threshold costs; core design | `missed_key_field` has a cost but "key field" has no definition | A key field is a field of the run's schema version whose gold is valued (6, Q4) |
| F11 | Threshold design 6 (`thresholds: unfitted`, "archives nothing") | Internal bands (sorter, reviewer, judge) cannot be fitted from a run that never calls the optional verifier on a document: the counterfactual is missing | The baseline run turns every optional verifier on and archives nothing (6, Q2) |
| F12 | Port design section 6 row 16 and section 10 | The 2026-12-02 go is not recorded; row 16 still waits for row 9 (the stage-2 gate) | Record it as owner decision 8, a deviation from the stage order, with what still gates on stage 2 (8) |

## 2. Decision numbers in the policy file (F1, F2)

### 2.1 The rule

A policy file stays the whole graph (ADR-0009): nodes, edges, ordered rules, decision slots,
which budgets apply where. It stops holding **values**. Every place a rule compares against a
number, or a budget or cap applies, names a registry id instead:

```yaml
# config/policies/core-v1.yaml (planned, E7): a fragment
edges:
  extract:
    - when: {field: confidence, op: ">=", threshold: route.archive_cutoff}   # per class, from the fitted file
      to: judge_verify
    - default: human_review
      cause: below_archive_cutoff
budgets:
  extract.retries: policy.retry.extract                                     # owner-set limit
```

- The compiler resolves every id against the registry (`config/thresholds.yaml`, planned,
  threshold plan Task 1) and, for `fitted` ids, the fitted file the run pins. An unknown id, a
  `per: class` id used without a class, or a numeric literal in a comparison or budget position is
  a compile error. Rule order and structure stay in the policy; only values move.
- The arm's identity becomes three hashes: policy, registry, fitted file. Two arms that differ
  only by a refit differ by the fitted hash, which the Dojo already compares on (section 5).
- Engine guardrail **G11** (proposed for the engine plan): no numeric literal in a policy's
  decision positions; enforced by the compiler with a planted positive control, and by the
  threshold plan's workspace test extended to `config/policies/` (planned; every numeric leaf there is a
  registry reference).
- **Not decision numbers**, so not registered: facts of a backend or a model (context windows,
  rate limits, prices). They stay in the run spec and the price sheet (`config/prices/`, planned,
  D5). Windowing that changes what an agent reads (HF-032's head and tail sizes) is a decision
  number and is registered as a policy limit.

### 2.2 `reproduced`: the legacy values

`legacy` and `legacy-rc18` exist to reproduce today's routing (router replay, Set F
faithfulness). Their cutoffs must equal the old hand-set values, which the threshold method
forbids as fresh choices. Proposed: a fifth registry section, `reproduced`, beside `costs`,
`method`, `fitted`, `measures` and `policy`:

```yaml
reproduced:
  legacy.judge_archive_min_score:            # HF-055
    per: class
    values: {merger_agreement: 0.85, insurance_claim: 0.85}
    source: {repo: sandbox, commit: 6cc8f74, file: config/taxonomy.overlay.yaml, sha256: "<64 hex>"}
    reason: "reproduces legacy at the confirmed pin; not a calibrated value"
```

- Each entry names its pin, file and hash; the E7 inventory re-check script fails when the pinned
  file disagrees.
- Only policies whose lineage is `legacy` may read `reproduced` ids; the compiler refuses one
  anywhere else. Every experiment arm uses `fitted` cutoffs (or owner-set `policy` limits), so no
  old hand-set cutoff leaks into a new arm.
- Reports print a `reproduced` value as such, as they print `provisional` ones.

### 2.3 The decision points `legacy` has today

From the engine plan's `policy`-home rows. The id names are proposals; E2 fixes them.

| Hotfix | Decision number | Registry id (proposed) | Kind in `legacy` | Kind in a new arm | Fittable from a baseline run |
|:--|:--|:--|:--|:--|:--|
| HF-035 | per-class archive floor on extraction confidence | `route.archive_cutoff` | reproduced | fitted (`score: specialist_confidence`) | yes |
| HF-007 | judge band high, per-class opt-out | `route.judge_band` | reproduced | fitted (`score: specialist_confidence`) | yes, if the judge runs on every document (Q2) |
| HF-055 | per-class judge archive minimum score | `route.judge_archive_min` | reproduced | fitted (`score: judge_score`) | yes |
| HF-014 | arbiter accept-with-caveats confidence floor, per class | `route.arbiter_accept_floor` | reproduced | fitted (`score: arbiter_confidence`) | only where the arbiter ran |
| HF-037 | per-node bands `sorter_high`, `reviewer_high`, `arbiter_high`, `extraction_low` | `route.sorter_band`, `route.reviewer_band`, `route.arbiter_band`, `route.extraction_low` | reproduced | fitted where fittable, else owner-set `policy` with a reason, `provisional` | sorter and reviewer bands only if the reviewer runs on every document (Q2) |
| HF-012 | per-node retry budget (overlay: 1) | `policy.retry.<node>` | reproduced | owner-set policy limit | no (a limit) |
| HF-018 | loop governor: rounds, calls, spend tripwire per document | `policy.governor.{rounds,calls,spend_usd}` | reproduced | owner-set policy limit | no |
| E8 slots | per-slot override cap | `policy.slot.<slot>.cap` | reproduced (baseline settings) | owner-set policy limit | no |
| HF-032 | sorter head and tail characters over a length | `policy.window.sorter.{head,tail,over}_chars` | reproduced (`legacy-rc18` only, open question 3) | owner-set, or none | no |

HF-011, HF-034, HF-036, HF-038 and HF-040 are rules and rule order, with no number of their own,
and stay pure policy.

## 3. Who checks a fit before a run (F3, F4)

The engine may import `mailroom_common`, `mailroom_dictionaries` and `mailroom_record` only. So:

| Check | Where | Why there |
|:--|:--|:--|
| Load the registry and the fitted file; resolve every decision point; refuse an unregistered point at start-up | engine, through `mailroom_common.thresholds` (planned, threshold plan Task 1; the fitted-file **reader** joins it there, the writer stays in `mailroom_dojo.fit`) | the engine needs the values and must refuse what it cannot resolve |
| The run spec's pin equals the fitted file's sha256 | engine at start-up, and launcher preflight | cheap, and both hold the bytes |
| `--check`: every input hash of the fit (registry, rows, label manifest, runs, fit code) is unchanged | launcher preflight (L1), which may import the Dojo; also `mailroom-dojo fit --check` by hand | it needs the Dojo; preflight already refuses runs on named faults |
| The fit's model map equals the run spec's map for every agent whose score a fitted point reads | launcher preflight (L1) | answers engine open question 4 without a model name in any policy |

For the last row, the fitted file's `inputs` block gains `agent_models`: the map shared by every
input run, read from their headers (`Run.agent_models`, on `main`). If the input runs disagree on
the agents a fitted point reads, `mailroom-dojo fit` refuses, naming the agent. A run spec with
`thresholds: unfitted` skips the last two rows; it is only allowed for a baseline (section 6).

## 4. The schema a specialist is asked for (F5, F6)

- **One field list per run.** The engine reads the run's engine schema version: `legacy` (frozen,
  4.1 below) for the `legacy` lineage, `core` v1 (then one version per admitted field) for every
  new arm. The generic specialist (E6b) composes its request from that version's `extracted`
  fields for the class and the observed subclass, and nothing else. The requested-field list rides
  on the handoff (HF-024, already in the plan), so the judge, the arbiter and the Dojo see the same
  list.
- **Where the versions live.** Until D3a lands, `core` versions live in
  `config/clients/mailroom-dataset/extraction-schema/` (planned, core plan decision 1); D3a reads
  them as `extracted` versions beside `legacy` (port design 4.1 update). The engine reads them
  through its own small loader, as 4.1 already says for every package.
- **A class with no core** (core design 3): the sorter still classifies it, no extraction call is
  made, and the engine routes it by the policy's `no_core_schema` cause; the Dojo reports the
  class as "no core schema", never as zero.
- **The R4 synthetic type test** in the engine (E6b) gains a core schema and a field contract, as
  the core design's section 7 asks of every package.

### 4.1 The `legacy` pin and D3a

If the owner accepts engine open question 1 (`legacy` is the vendored llm-mailroom snapshot
`8cebcd86` plus the default-on hotfixes at sandbox `6cc8f74`), three pins in the port design
move with it:

1. D3a's `legacy` `extracted` section equals the vendored `EXTRACTION_SCHEMAS` at `8cebcd86`
   **with the always-on subclass composition applied** (HF-020, HF-023: the predicted subclass
   picks the committed subclass field lists), not the bare table at `070663f`. Otherwise
   `legacy` would ask the specialist for a different field list than the old stack does, and
   router replay and Set F would compare unlike runs.
2. X2 ("the `legacy` tag exists") becomes "the `legacy` pin confirmed by the owner, with its
   hashes in the E7 fixture manifest". The 0.30.0 tag is no longer waited for.
3. Row 17, the routing capture run, is made on the rc.18 configuration at that pin.

If the owner keeps the 0.30.0 tag instead, the engine plan's `legacy` section changes and these
three stay as written.

## 5. What the record must carry (F7, F8)

### 5.1 R-H, widened before it is built

R-H (port design section 3) is a Run header version bump, tier 3 (record schema). Proposed: add
the threshold fields in the same bump, so the header changes once.

| Field | Type | Native run | Imported sandbox run |
|:--|:--|:--|:--|
| `client_profile_hash` | sha256 | from the run spec | as R-H already says (from `spec.lock.json`) |
| `engine_schema_version` | string | `legacy` or `core-v<N>` | the frozen `legacy` version |
| `engine_schema_hash` | sha256 | the version file's hash | the frozen `legacy` hash |
| `thresholds_registry_hash` (new) | sha256 or null | the registry the run read | null |
| `thresholds_fitted_hash` (new) | sha256 or null | the pinned fitted file; null when `unfitted` | null |
| `thresholds_mode` (new) | `fitted`, `unfitted`, `reproduced` | from the run spec and lineage | `reproduced` |

The upgrader from version 1 fills the new fields as an imported run does. An imported run's
thresholds are the sandbox's own; the importer does not invent a registry hash for them.

### 5.2 The `decision` event contract

`Event.decision` is already a free JSON object (`mailroom_record.models`), so this needs no
record schema change, only a documented contract that E2 tests and D6 reads. Every routing
decision that compares against a registered number carries:

| Key | Meaning |
|:--|:--|
| `point` | the registry id (for example `route.archive_cutoff`) |
| `class` | the class whose value applied, or null for a pooled or unclassed point |
| `score` | the value compared, as recorded (our own number, never model text) |
| `value` | the cutoff or limit used |
| `source` | `fitted`, `pooled`, `review_all`, `reproduced`, `policy` or `unfitted` |
| `action` | what the rule chose (`archive`, `judge`, `review`, ...) |

D6 then builds a `FitRow` (threshold plan Task 2) per document and decision point from these keys
plus the labels: `score` from the event; `archive_wrong` and `missed_key_fields` from the
extraction scored against gold on the run's schema fields; `spend_usd` from the run's
`model_call` events priced through `config/prices/` (planned, D5).

## 6. The first calibrated run: the critical path (F9, F10, F11)

The threshold method's baseline and the core design's admissions need the same first run. In
order, with who starts what:

| # | Step | Owner of the work | Waits for |
|:--|:--|:--|:--|
| 1 | Labels: near-gold import, splits, evidence report and rules, core v1 with contracts (core plan 0.1 to 3) | labels thread | nothing |
| 2 | Registry and fit code (threshold plan Tasks 1 to 6), fed by synthetic `FitRow` files | Dojo thread | nothing |
| 3 | R-H widened (5.1) | record thread, tier 3 review | nothing |
| 4 | Engine E1 to E7 with the policy rule of 2.1 and the schema rule of 4; `config/policies/core-v1.yaml` (planned) beside `legacy` | engine thread | 1 (for `core-v1`), 3 |
| 5 | Launcher L1 (run spec pins the fitted file and the schema version; preflight runs section 3's checks) and L6 (spend gate) | launcher thread | 2, 3, Dojo D5 (price sheet) |
| 6 | Dojo D4, D5 run reader, D6 `FitRow` producer | Dojo thread | 3, 4's event contract (5.2) |
| 7 | **Baseline run**: `core-v1`, `thresholds: unfitted`, on `calibration` (the fit, Q3) and `dev` (arm A of the first admissions), every optional verifier on (Q2), nothing archived | **the owner starts it**, through the spend gate | 4, 5 |
| 8 | `mailroom-dojo fit` with the provisional costs; the sweep report | Dojo thread | 6, 7 |
| 9 | The owner sets the costs, then the targets, each with a reason | **the owner** | 8 |
| 10 | Admissions, one field at a time, each a paired run against the current version | owner-started runs; Dojo admission report | 9 |

Step 7 is the only paid step before step 10. The owner's questions in section 7 (Q2 to Q4) decide
its shape and its cost.

## 7. Calls for the owner

Each has a recommendation. Q2 and Q3 are decided (owner, 2026-12-03); the rest wait for the owner.

| Q | Question | Recommended | Why |
|:--|:--|:--|:--|
| Q1 | Policies name registry ids and hold no numeric literal; `legacy` reads a `reproduced` section (2.1, 2.2) | yes | keeps ADR-0009's "one file is the graph" and the threshold method's "one list of numbers" both true; old cutoffs cannot leak into new arms |
| Q2 | **Decided 2026-12-03: yes.** The baseline run (step 7) calls every optional verifier (judge on every document, sorter reviewer on every classification) and archives nothing | yes | without it, the judge and sorter bands have no counterfactual and cannot be fitted; the extra cost is bounded by the documents drawn and goes through the spend gate. The alternative is to fit only `route.archive_cutoff` and `route.judge_archive_min` and keep the bands owner-set and provisional |
| Q3 | **Decided 2026-12-03: (c).** What the `calibration` set (1,000 documents) is for: (a) unused, as both designs read today; (b) pooled with `dev` for `mailroom-dojo fit` only; (c) fits read `calibration`, admissions read `dev` | (c) | thresholds and fields are then tuned on different documents, so an admission's paired run is not measured on the documents that set its cutoffs; it also gives the fit 1,000 documents instead of 900. It changes the approved decision 4 of the threshold design ("cross-fitting on dev"), so only the owner can choose it. `heldout` is the threshold design's "test" in every case |
| Q4 | A "key field" (the `missed_key_field` cost) is a field of the run's schema version whose gold is valued; a miss is an empty or wrong archived value | yes | ties the cost to the core design, so admitting a field raises the stakes of missing it, and an unvalued field never costs a miss |
| Q5 | Widen R-H with the three threshold fields (5.1) | yes | one tier-3 header change instead of two |
| Q6 | Engine open question 4 is answered by the fitted file's `agent_models` and preflight (section 3), not by a run-spec calibration block | yes | a fit is already bound to its runs; binding it to their model map adds one field and no model name in a policy |
| Q7 | If engine open question 1 is accepted, move D3a's `legacy` pin, X2 and row 17 with it (4.1) | yes, together with open question 1 | otherwise `legacy` and D3a disagree on the field list |
| Q8 | Record the 2026-12-02 go as port design decision 8 (section 8) | yes | the port design still shows row 16 waiting for the stage-2 gate |

## 8. The go, in the port design's terms (F12)

Proposed text for the port design's section 10, decision 8:

> **8 (2026-12-02).** Go at the gate before project 5, ahead of the stage-2 gate (row 9): the
> engine is built in this workspace now (`docs/plans/2026-12-02-engine-plan.md`), with OpenRouter
> as the default experimental provider, then the launcher. This deviates from the master design's
> order, which reads the gate after stage 2. Stage 2 still gates what it measures: Set F's
> faithfulness half compares `legacy-rc18` with rc.18-era runs (engine plan), and the stage-2
> numbers (row 9) are still reported before cutover (row 26). The approach-3 fallback stays
> available under the engine's time box (engine open question 6).

## 9. What this document does not change

- The approved text of the core extraction and threshold designs, ADR-0009 and ADR-0010, and the
  master design. Each older document gets a dated update note that points here.
- Any code. Every change above lands through the step that owns it (E2, E6b, E7, L1, R-H, D6,
  threshold plan Task 1), with its own review and evidence.
- The next design the threshold method names, the archive integration (the replicated copy of the
  record and the client archive hand-off, owner decision 2026-12-03). It is its own document:
  `docs/plans/2026-12-03-archive-integration-design.md` (draft, for the owner).
