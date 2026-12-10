# Project 5: the engine

**Decision records:** [ADR-0013](../adr/0013-the-policy-file-is-the-graph.md), [ADR-0014](../adr/0014-no-patch-layer.md).

Serves R1, R2, R3, R4, R5, R8, R9 and R10 of `docs/specs/2026-11-18-lean-rewrite-design.md`.
Package: `packages/engine/` (`mailroom_engine`; scaffold from E1). Configuration it reads:
`config/policies/` and `config/prompts/<prompt_set>/` (both planned) and
`config/clients/<client>/` (exists).

The owner's decision (2026-12-02), in summary: this is the "go" at the gate before project 5
(design, "The go or no-go gate"). Build the new engine inside this workspace now, with OpenRouter
as the default experimental provider, then the launcher. A core motive: the old stack collected
54 runtime vendor hotfixes (wrappers installed over a vendored llm-mailroom) and 28 scoring
hotfixes, many stacked on the same functions. The engine must be built so that cannot happen
again.

## Update 2026-12-03: thresholds and the core schema

The owner approved the core extraction schema and the threshold method the day after this plan
(`docs/plans/2026-12-03-core-extraction-schema-design.md`,
`docs/plans/2026-12-03-threshold-method-design.md`). `docs/plans/2026-12-03-design-integration.md` (proposed, for the owner) says what
that changes here; nothing below is rewritten until the owner confirms it, except the
HF-034 row and the order-dependent-stacks risk, which on 2026-12-04 were changed to read as
finding F13 proposes (HF-034's parking rule before HF-014's archive rule). In short:

- **Policy values move to the registry.** A policy names each decision point by its id in
  `config/thresholds.yaml` (planned) and holds no numeric literal (proposed guardrail G11);
  `legacy` and `legacy-rc18` read today's values from a `reproduced` section pinned to the
  sandbox commit. Affects the Goal, the 12 `policy`-home rows, E2 and E7.
- **The specialist asks for the run's schema version** (`legacy`, or `core` v1 and on), not every
  profile field. Affects E6b and the R4 synthetic type test.
- **Open question 4** is answered by the fitted file's model map, checked by the launcher's
  preflight, which also runs `mailroom-dojo fit --check` (the engine may not import the Dojo).
- **`decision` events** carry `point`, `class`, `score`, `value`, `source` and `action`, so the
  Dojo can build fit rows; **R-H** gains the registry and fitted-file hashes and a
  `thresholds_mode`.
- **Open question 1** (the `legacy` pin), if accepted, also moves the D3a `legacy` schema pin,
  X2 and the routing capture run (port design).
- **Review findings** (section 10 there): F13, HF-034's parking rule comes before HF-014's
  archive rule in a first-match policy; F14, the E9 claim key adds the run's configuration
  identity, model map and client profile included.

## Update 2026-12-04: the integration decided, and later scoring requirements

The owner decided every call of the integration on 2026-12-03 and 2026-12-04, each as
recommended (`docs/plans/2026-12-03-design-integration.md`, section 7): policies name registry
ids (Q1), open question 4 is answered by the fitted file's model map and preflight (Q6), and the
`legacy` pins move with open question 1 if it is accepted (Q7). No answer to open question 1 or
the other open questions below is recorded here. The integration's section 11 lists the scoring
requirements that came after it; for the engine they mean, without rewriting the rows below:

- **The schema is per class and subclass.** The specialist asks for the document's effective
  schema (its class core plus its subclass or family schema), and a field that only some
  subclasses carry (merger `per_share_cash_amount`, `exchange_ratio`) comes from the subclass
  schema, never from the class core (owner, 2026-12-04). Affects HF-020, HF-023 and E6b.
- **The judge band is per class and subclass in new arms.** HF-007 and HF-055 stay per class in
  `legacy` (reproduced). In a new arm `route.judge_band` is two fitted cutoffs per (class,
  subclass), with no judge step where the judge has not shown it meets its bar (after PR #68
  merges). A `decision` event at that point also carries the subclass, the judge's verdict and
  its spend.
- **Failures are classified.** Engine nodes check the `engine` stage contract lineage before each
  write (`mailroom_common.contracts`, on `main`; MCP gateway design, section 3.2). The class
  (`integrity` for a broken record, `output` for a bad model output) belongs to the contract rule,
  and the checker attaches it, with the stage and a reason token, to each failure it reports
  (gateway design, 3.3), so the Dojo can leave out a broken record and score a bad output as 0.
  E4's provider errors (timeout, rate limit, repair) are neither: they keep their own cause token
  and stage, and gain no second class field. Affects E2, which writes the `engine` lineage's
  rules.
- **The registry** is `config/thresholds.yaml` with `mailroom_common.thresholds` (on `main`
  since #61).
- **The owner's targets** are the cost at about 20 million documents and a small human-review
  backlog. Every edge into `human_review` keeps its cause token (HF-036), so the Dojo and the desk
  can count reviews by cause, class and subclass; the review-all fallbacks of the band fit are the
  ones to watch.

## Goal

A multi-agent graph whose shape, thresholds and budgets live in one policy file, with nodes that
pass typed handoffs, one provider-free model client, and the run record as its only state. The
`legacy` policy reproduces what the old stack does today, including the hotfixes that are on by
default, and every behaviour a hotfix added has one native home: a policy rule, a node's own
code, a prompt, or configuration. There is no layer that patches engine code at run time, and
the rules that keep it that way are tests.

## Requirements served

| Req | How this project serves it | Checked by |
|---|---|---|
| R1 | `legacy` matches today, then policies compete on the same draws; a provider outage makes a document wait, never park | router replay, mock end to end, Set F (cutover) |
| R2 | Specialists keep per-field evidence and the judge's field contract (HF-041, HF-059, HF-060 families) natively; extraction is never truncated except by the declared, owned head-read toggle (open question 3) | per-node tests on recorded inputs; Dojo per-field reports |
| R3 | The sorter-to-specialist hand-off stays the default graph shape; a specialist may refuse a wrong hand-off (HF-028) | handoff events in the record; refusal route test |
| R4 | A new document type is a client-profile entry, a schema and a prompt: no engine edit | an end-to-end synthetic document type test (E6) that also asserts no engine source names the type |
| R5 | No agent, prompt or policy names a provider or a model; backends are adapters behind one Protocol | AST test over `config/policies/` and `config/prompts/` (both planned) for provider and model names; adapter conformance kit |
| R8 | Fault, property and stateful tests on the queue, the client, the compiler and resume; real killed processes | `docs/test-strategy-engine.md` (E1 tests and the planned matrix for E2 to E10) |
| R9 | One-way imports (`common`, `dictionaries`, `record` only); tuning in `config/`; the no-patch-layer rules below | `scripts/check_boundaries.py` row `engine`; the guardrail tests |
| R10 | The eight decision slots are policy-configured nodes, off by default, with caps; every slot call is a `decision` event | slot tests; router replay over slot outputs where stored |

## What `legacy` means

The design's call ("Which commit is today for `legacy`?") named the 0.30.0 tag. The owner's brief
for this project restates it: `legacy` is **the vendored llm-mailroom graph plus the hotfixes that
are on by default**, not the bare vendored graph. This plan uses that definition and asks the
owner to confirm the pin (open question 1). Concretely:

- **Reference pin.** The sandbox's vendored llm-mailroom snapshot (pin `8cebcd86` in the
  sandbox's `_VENDOR_PINS`), the sandbox's `src/mailroom_sandbox/vendor_hotfixes.py` and
  `config/taxonomy.overlay.yaml` at one named sandbox commit (proposed: `6cc8f74`, the
  `jjb-staging` head), recorded with their sha256 in the E7 fixture manifest. Later sandbox
  changes are ported only by an explicit list, as the design does for later 0.30 fixes.
- **Two policies, one lineage.** `legacy` (planned) is the vendored graph plus every hotfix that
  is always on or on in the overlay. `legacy-rc18` (planned) is `legacy` plus the settings the
  runnable sandbox run configs on staged label overlay 9.3.1-rc.18 add (the `job.*` switches and
  `by_class` thresholds in the sandbox's `config/runs/production/slice-*.yaml` and
  `config/runs/rb1-r13b-devall-rc18-*.yaml`, including one judge pass and no arbiter
  re-extraction). Only rc.18 configs (and rc.19 once pinned) stay runnable on the old stack, so
  Set F's faithfulness half compares `legacy-rc18` on the new engine with rc.18-era runs of the
  old one.
- **Hotfixes being retired.** The sandbox consolidation (sandbox commit `d6d3b61`, on top of
  `6cc8f74`) retires HF-030 and HF-049, which no runnable run config turns on, moves them to the
  sandbox's `config/hotfix_archive.yaml`, and groups the remaining 52 install steps into 39 fixes.
  The retired two are not carried. Its install steps and fingerprints are otherwise unchanged, so
  this inventory holds at either commit.

Inventory provenance: the hotfix table below was read on 2026-12-02 from the sandbox repository's
`docs/vendor-hotfixes.md`, `src/mailroom_sandbox/vendor_hotfixes.py` and
`config/taxonomy.overlay.yaml` in its working checkout, which another agent is editing. It could
not be read at `6cc8f74` from this session. E7's first step re-reads all three at the confirmed
pin with a script and fails on any id, target or default that differs from this table.

## 1. Behaviour inventory: every hotfix and its native home

**State in the old stack:** `always` (no switch), `overlay` (switched on by
`config/taxonomy.overlay.yaml`), `rc18` (switched on by the rc.18 run configs, not by the
overlay), `off` (off in the overlay and the rc.18 configs), `retiring` (being removed upstream of
this plan). `legacy` carries `always` and `overlay`; `legacy-rc18` adds `rc18`; `off` and
`retiring` are not ported (an experiment that needs one re-proposes it as a policy option with an
owner, a test and an expiry, guardrail G5).

**Engine home:** `policy` (a rule, threshold or budget in `config/policies/`), `node` (the node's
or the model client's own code, with its test), `prompt` (a prompt set file in
`config/prompts/`), `config` (client profile in `config/clients/` or the run spec), `record` (an
event or field the engine writes natively), `none` (not carried).

### Judge (12)

| Id | State | Old behaviour, in short | Home | Where in the engine |
|---|---|---|---|---|
| HF-002 | always | completeness judge parse failure re-asked once with a repair note, then an error route | node | model client structured-output contract: one repair re-ask, then a typed `ParseFailed` that the policy routes to review |
| HF-013 | always | accuracy judge parse failure raises instead of "inaccurate 0.0" | node | same contract as HF-002; a parse failure is never a verdict |
| HF-025 | off | `judge:` section: judge rulings recorded; `mode: correct` single ruling | none | rulings are `decision` events natively (no switch); the correcting judge is not carried |
| HF-026 | off | arbiter makes no call in `mode: correct` | none | not carried (depends on HF-025's correct mode) |
| HF-027 | off | judge-ordered field-only re-extraction | none | not carried; a targeted re-extraction can come back as a policy option |
| HF-039 | overlay | class-specific source-grounding rules in both judge calls | prompt | per-class judge sections in the prompt set |
| HF-041 | overlay | judge sees each requested field's definition and allowed values | prompt | the judge template renders the field contract from the class schema |
| HF-042 | always | judge's expected fields are the fields the specialist was asked for | node | the specialist's handoff carries the requested-field list; the judge reads it |
| HF-048 | overlay | judge reply cut at its output cap re-asked with room | node | model client: a length-finish reply gets one re-ask with a larger allowance, inside the spend cap |
| HF-052 | overlay | judge schema lists `reasoning` before score and label | prompt | field order of the judge's output schema in the prompt set |
| HF-059 | overlay | judge receives the specialist's cited quote and section per field | prompt | judge template renders the evidence entries carried by the handoff |
| HF-061 | off | judge returns `flagged_fields` | none | not carried (missed its gate) |

### Routing (15)

| Id | State | Old behaviour, in short | Home | Where in the engine |
|---|---|---|---|---|
| HF-007 | overlay | confidence above `judge_band_high` still reaches the judge unless a class opts out | policy | edge condition on `extract` with a per-class `judge_above_band` setting |
| HF-011 | overlay | partial verdict on the last judge pass goes to the arbiter | policy | rule on `judge_verify`; `legacy-rc18` sets it off (one judge pass, no arbiter retry) |
| HF-012 | overlay | node re-runs after a transient error bounded (overlay: 1) | policy | retry budget per node in the policy; client-level retries in `mailroom_common.retry` |
| HF-014 | overlay | arbiter `accept_with_caveats` with full source and enough confidence archives | policy | rule on `arbiter` with a per-class confidence floor |
| HF-015 | overlay | arbiter with no re-extraction budget left cannot choose `retry_extraction` | node | the arbiter builds its allowed decisions from the remaining budget the policy reports |
| HF-019 | off | near-duplicate matter conflicts linked, not escalated | none | identical files are deduplicated by the queue's content-hash claim; near-copy linking is not carried |
| HF-034 | rc18 | per-class `caveat_acceptance_parks` turns an archiving acceptance into review | policy | per-class rule on `arbiter`, ordered before HF-014's archive rule (first match wins; F13) |
| HF-035 | rc18 | per-class archive floor on extraction confidence | policy | per-class threshold on the archive edges (calibration binding: open question 4) |
| HF-036 | always | a document parked by the floor carries a review cause | policy | every edge into `human_review` names its cause token in the policy file |
| HF-037 | overlay | per-node confidence bands (`sorter_high`, `reviewer_high`, `arbiter_high`, `extraction_low`) | policy | thresholds are per node by construction; there is no shared `high` |
| HF-038 | overlay | a valid first extraction reaches the judge before a confidence-only retry | policy | rule order on `extract` |
| HF-040 | overlay | under the floor with retries spent: review with no more judge, arbiter or boss calls | policy | rule on `judge_verify` and `arbiter` reading the spent budgets |
| HF-049 | retiring | park below the floor after the reread even with arbiter repair unspent | none | retired |
| HF-053 | off | extraction-gate probability archives a partial verdict (per class; no run config sets it, the rc.18 runs record the gate in shadow to calibrate it) | none | not carried by `legacy`; a decision-slot archive gate policy (E8) once the shadow sweep reads out |
| HF-055 | overlay | per-class `judge_archive_min_score` (merger and insurance 0.85) | policy | per-class threshold on the `judge_verify` archive edge, ordered before HF-011's rule |

### Intake and long documents (8)

| Id | State | Old behaviour, in short | Home | Where in the engine |
|---|---|---|---|---|
| HF-003 | always | intake's cleaned text replaces the document only if it keeps 90% of words | node | intake returns no cleaned text (HF-016), and no node ever replaces the original: a transcript is a new blob version |
| HF-008 | always | each window's confidence and length kept on the merged extraction | record | each window is a `window` blob and a `model_call` event; the merge records its inputs |
| HF-009 | always | an API-routed specialist reads the whole document; too long is a typed failure to review | config | windowing is an agent setting in the run spec (context budget per agent), never a provider test; too long is a typed `TooLong` routed by the policy |
| HF-010 | always | an API-routed sorter or intake that needs more than one window fails | config | same setting as HF-009 for `sorter` and `intake` |
| HF-016 | always | intake returns triage and a section map only; the prompt's clean block removed | prompt | the intake prompt and schema in the prompt set ask for triage only; no runtime rewrite of prompt text |
| HF-017 | always | a failed intake read gives the sorter no prior, not "unknown 0.0" | node | the intake handoff's triage is optional and typed; absent is not zero |
| HF-032 | rc18 | sorter reads head 120k and tail 8k of a document over 150k characters | config | a declared `head_tail` window strategy for the sorter, owned and expiring (open question 3) |
| HF-033 | rc18 | intake reads the first 40k characters of a document over 150k | config | same strategy for intake; a head read never replaces the document |

### Specialist handoff (6)

| Id | State | Old behaviour, in short | Home | Where in the engine |
|---|---|---|---|---|
| HF-006 | always | an explicit extraction confidence of 0.0 is kept; only a missing one gets the fallback | node | the handoff's confidence is `float \| None`; absent and zero are different values |
| HF-028 | always | the specialist checks the sorter's class and may refuse; refusal goes to review; no type-field fill from the subclass | prompt | hand-off instruction in the specialist prompts; the refusal edge is a policy rule; no derived fill in node code |
| HF-029 | rc18 | list items the document cannot quote are dropped | node | a procedural evidence-check node, wired after `extract` by `legacy-rc18` |
| HF-030 | retiring | merger section reads | none | retired |
| HF-047 | overlay | a schema violation is named (`field: rule`) in the retry handoff | node | the retry handoff has a typed `violations` list (rule tokens, never values) |
| HF-060 | overlay | three specialists return a reasoning trace with a quote per field | prompt | the specialist schemas and prompts in the prompt set ask for it |

### Subclass prompts and schemas (8)

| Id | State | Old behaviour, in short | Home | Where in the engine |
|---|---|---|---|---|
| HF-001 | always | null corporate `record_type` filled from the subclass map | config | the subclass-to-`record_type` map lives in the client profile; whether it fills is the profile's rule, not code |
| HF-020 | always | corporate request composed from the observed subclass and its schema; field definitions with the overlay switch | config | subclass schemas in the client profile; one generic specialist composes the request from them |
| HF-021 | always | same on the LangChain single-window path | config | one specialist code path, so the duplicate goes away |
| HF-022 | always | same in every chunk | config | windows use the same composed schema |
| HF-023 | always | the predicted subclass picks the extraction schema from the committed subclass field lists (`job.subclass_schemas`, always on for pipeline runs) | config | subclass field lists in the client profile; the generic specialist composes from them (shared with HF-020) |
| HF-024 | always | judge, arbiter and retry see the fields the extraction was asked for | node | the requested-field list rides on the handoff (shared with HF-042) |
| HF-057 | overlay | correspondence subclass typed by content, not carrier, in the sorter catalog | config | subclass descriptions in the client profile, rendered into the sorter prompt |
| HF-058 | overlay | sorter system prompt's correspondence rule agrees with HF-057 | prompt | the sorter prompt in the prompt set |

### Spend, backpressure and transport (5)

| Id | State | Old behaviour, in short | Home | Where in the engine |
|---|---|---|---|---|
| HF-004 | always | each call priced as it returns; next call refused at the cap or the per-document call ceiling | node | the client checks the run's caps against the record's running total before every call (design, "Failure handling") |
| HF-005 | always | the watcher queues an inbox file only below the queue-depth limits | node | the queue's bounded claim and per-provider concurrency limit (E9) |
| HF-018 | rc18 | loop governor: per-document rounds, calls and spend tripwire | policy | per-document budgets in the policy, enforced by the executor |
| HF-054 | always | a non-JSON provider body is a transient failure | node | the adapter Protocol's error taxonomy maps it to a retryable `ProviderError` |
| HF-056 | always | a code defect seen by the retry layer is never treated as transient | node | only `ProviderError` is retried (`mailroom_common.retry` already works this way); any other exception propagates |

### Summary

| Family | Rows | always | overlay | rc18 | off | retiring |
|---|---:|---:|---:|---:|---:|---:|
| Judge | 12 | 3 | 5 | 0 | 4 | 0 |
| Routing | 15 | 1 | 9 | 2 | 2 | 1 |
| Intake and long documents | 8 | 6 | 0 | 2 | 0 | 0 |
| Specialist handoff | 6 | 2 | 2 | 1 | 0 | 1 |
| Subclass prompts and schemas | 8 | 6 | 2 | 0 | 0 | 0 |
| Spend, backpressure and transport | 5 | 4 | 0 | 1 | 0 | 0 |
| **Total** | **54** | **22** | **18** | **6** | **6** | **2** |

So `legacy` carries 40 behaviours (22 `always`, 18 `overlay`), `legacy-rc18` 46, and 8 are not
carried.

| Home | Rows | Ids (HF-) |
|---|---:|---|
| policy | 12 | 007, 011, 012, 014, 018, 034, 035, 036, 037, 038, 040, 055 |
| node | 15 | 002, 003, 004, 005, 006, 013, 015, 017, 024, 029, 042, 047, 048, 054, 056 |
| prompt | 8 | 016, 028, 039, 041, 052, 058, 059, 060 |
| config | 10 | 001, 009, 010, 020, 021, 022, 023, 032, 033, 057 |
| record | 1 | 008 |
| none | 8 | off: 019, 025, 026, 027, 053, 061; retired: 030, 049 |

The counts are by each row's primary home; several rows also touch a second one, as the tables
say (HF-028's refusal and HF-009's too-long failure are also policy edges). HF-031, HF-043 to
HF-046, HF-050 and HF-051 are not in the active table and are not carried. The overlay also
carries one HF-037 setting (`insurance_claim.arbiter_high: 0.95`) and the HF-055 class
thresholds; those values move into `legacy` as policy thresholds.

The 28 scoring hotfixes are the Dojo's concern, not the engine's: the Dojo scores imported old
runs with its own versioned scorers. Guardrails G1 to G3 below are written so the Dojo can adopt
them unchanged; proposing that is a follow-up for the Dojo thread.

## 2. No patch layer: the guardrails

Each rule is a test or a check in `make check`. "Planned" files arrive with the step named.

| # | Rule | Enforced by |
|---|---|---|
| G1 | **No runtime monkeypatching.** No engine source assigns to an attribute of a module or a class it imported (`mod.f = ...`, `Cls.m = ...`), calls `setattr` or `object.__setattr__` on anything but `self` inside its own class, writes `sys.modules[...]`, calls `importlib.reload`, or imports `unittest.mock`. | `scripts/check_no_patch_layer.py` (E1): an `ast` scan over every package's `src/`, wired into `make check`, with planted positive controls (one fixture per pattern, each must be reported). |
| G2 | **No hotfix or patch module.** No module or package under `packages/*/src/` has the word hotfix, patch, monkeypatch, override or shim (or a plural) in its name, split into words (`dispatch.py` is allowed). | the same script; a planted file is reported. |
| G3 | **Registries are closed before the first document.** Nodes and backends register at startup through `mailroom_common.registry`; the engine freezes each registry before it claims a document, and engine source never passes `replace=True`. | a test that registering after start is refused; the AST scan for `replace=True` in `packages/engine/src/` (planned). |
| G4 | **Routing is data.** Every conditional edge is a policy-file rule evaluated by one condition evaluator over typed handoff fields, with a closed operator set. There is no Python router per node and no runtime rule registry (the old `add_route_rule` has no counterpart). | compiler tests: an unknown field, operator, node or cause is refused at compile time; a public-surface test lists `mailroom_engine.__all__` and fails on any rule-registration function; a test walks the compiled graph and asserts every edge function is the policy router. |
| G5 | **Every toggle has an owner, a test and an expiry.** Any policy or run-spec key that switches behaviour on or off is declared in `config/policies/toggles.yaml` (planned, E2) with `id`, `owner` (a person's initials), `introduced`, `expires`, `state` (`experimental`, `promoted`), the policy nodes it touches, and the test id that runs both states. | a test that the schema's toggle keys and the registry agree both ways; that each named test id is collected; that an `experimental` toggle past `expires` fails (date from an injected clock in tests, the build date in CI). The failure says: promote it or remove it. |
| G6 | **Promotion deletes the toggle.** A promoted behaviour becomes unconditional in the policies that descend from `legacy` (or in node code) and its key is removed from the schema in the same PR. Old runs stay reproducible because each run stores its policy hash, its threshold registry and fitted hashes (ADR-0013), and its code version. | the registry test refuses a `promoted` entry whose key is still in the schema. |
| G7 | **A ratchet on live experiments.** The number of `experimental` toggles is at most `max_experimental` in `toggles.yaml` (proposed start: 6, open question 8), and no node is touched by more than 3 live toggles (in the old stack 7 hotfixes target `CompletenessJudge.judge_completeness` and 6 target `routing.after_arbiter`). | a test on the registry; raising the cap needs the owner's line in an ADR, checked by the test against the ADR's id named in the file. |
| G8 | **Prompts are files, rendered once.** No code rewrites prompt text after it is rendered. The bytes sent are the bytes whose hash is recorded on the `model_call` event. | a fake backend captures every request; a test asserts the request hash equals the recorded `prompt_id` hash for every agent (HF-016 rewrote served text; this makes that impossible to hide). |
| G9 | **Policies are closed and provider-free.** Unknown keys are refused; a policy cannot change schemas or prompts; no policy or prompt names a provider or a model. | schema tests; the R5 name scan over `config/policies/` and `config/prompts/`. |
| G10 | **A fix is a code change with a test, in the node that owns it.** No wrapper over another module's function, no fix that depends on install order. | review checklist item, backed by G1 and G2. |

## 3. Build order and proof gates

PR-sized steps. Each step is one PR with its own fresh pre-PR review
(`.claude/rules/orchestration.md`). The design's gates for the engine stage are router replay,
mock end to end and the throughput floor (249 to 276 documents a minute with the fake model and
durable writes); each step names the gate it moves forward.

| Step | Builds | Waits for | Proof gate for the PR |
|---|---|---|---|
| E0 | This plan; ADR-0013 (the policy file is the graph) and ADR-0014 (no patch layer) (both written, Proposed); `docs/test-strategy-engine.md` (written with E1); the README map line for `packages/engine/` | owner's go (given) | docs checks: every path and command exists or is marked planned |
| E1 | Package scaffold; boundary test (copy of `packages/record/tests/test_boundaries.py` with the engine's forbidden list: `dojo`, `labels`, `desk`, `launcher`); `scripts/check_no_patch_layer.py` (G1, G2) wired into `make check` | E0 | boundary test green; each planted pattern reported (positive controls); one mutation (removing one pattern from the scan) turns a test red |
| E2 | Policy schema and compiler: load, validate and hash a policy (via `mailroom_common.config`), the condition evaluator, the toggle registry (G5 to G7), `mailroom-engine graph --policy <name>` (planned) drawing from the same file | E1 | the compiled topology of a `legacy` skeleton equals the vendored `ROUTE_SPECS` and `PLAIN_EDGES` (11 conditional routes plus the entry route, 3 plain edges, at the vendored snapshot), compared with a committed capture of the vendored declaration; property tests: random valid policies compile and hash stably, random invalid ones are refused with the exact error |
| E3 | Node registry and typed handoffs: the envelope (sender, confidence as `float \| None`, blob refs, request to the receiver, requested-field list, violations), partial state updates, the entry-point group `mailroom.nodes` (the desk's node loads through it), one `handoff` event per edge | E2 | each edge writes one event and verifies with `verify_run`; a sentinel string planted in a synthetic document never appears in any event payload (leak test with a positive control) |
| E4 | Model client: one function keyed by agent name; the backend adapter Protocol (capabilities, error taxonomy, usage, cost fields reported or absent); the fake backend; the adapter conformance kit; structured output with one repair re-ask (HF-002, HF-013) and one length re-ask (HF-048); the cap check before each call from the record's running total (HF-004); every response recorded before the engine acts on it | E3 | fault tests through the fake backend: timeout, rate limit with `retry_after`, non-JSON body (HF-054), truncated body, code defect (HF-056), cap reached mid-document; the G8 hash test. The OpenRouter adapter is built against this kit (open question 5) and tested with recorded fixtures, no network |
| E5 | Replay client: a backend that serves stored step outputs from a record, so any graph can re-run with no model call | E4 | a synthetic run recorded through the fake backend replays to the identical event sequence; a missing stored output is a typed `NotRecorded`, never a fresh call |
| E6a | Classification nodes: intake (triage only), sorter, sorter reviewer, classification arbiter; prompts from `config/prompts/deploy_v1/` (planned, project 4) | E4; project 4's materialised prompts | each node on recorded inputs with the fake model; rendered prompts byte-identical to the old code's with the `legacy` hotfixes on (capture script run in the sandbox, never in CI); the intake-family and subclass-family rows above each have a test |
| E6b | Specialists: one generic specialist composed from the client profile's class and subclass schemas, windowing per agent setting, evidence entries | E6a | the R4 synthetic document type end to end; the specialist-handoff rows each have a test |
| E6c | Verification nodes: judge, arbiter, boss, the evidence-check node | E6b | the judge-family rows each have a test; HF-015's budget-dependent decision set |
| E6d | Procedural nodes (transcriber, image extractor, reporter, archivist) and the human review hand-off to the desk (engine flushes and closes its writer first; outage never parks) | E6c; desk D4 | a fake engine loop parks a document, the desk resolves it, the engine resumes from the record |
| E7 | `config/policies/legacy.yaml` and `legacy-rc18.yaml` (planned): the routing-family rows as ordered rules, the eight decision slots at their baseline settings; the inventory re-check script at the confirmed pin | E6a to E6d | **router replay**: for every stored document-run the engine has (design: 100 in v1, 95 in slice-100 r2) plus the rc.18-era runs, feed the stored step outputs to the policy matching each run's lock; path of handoffs and final outcome identical, every mismatch listed. **Mock end to end**: the fixture set gives the same outcomes on the old pipeline in mock mode and the new engine with the fake model |
| E8 | Decision slots: sorter reviewer, archive gate, judge replacement, judge check, boss check, arbiter veto, closed-field resolver, field review, each off by default with caps; one `decision` event per call | E7 | each slot on and off through the replay client; caps refuse the call over the cap; slot events carry probability and cause as our own tokens |
| E9 | Queue and workers: claim by content hash and policy (SQLite locally), leases with heartbeat, a breaker per provider, per-provider concurrency, dead-letter after a set number of attempts, resume from the record | E7 | **throughput** at or above 249 documents a minute with the fake model and durable writes (bench script writes the report); a real killed worker's document resumes on another worker without repeating a recorded call; a duplicate upload links to the first result; an open breaker makes documents wait, never park |
| E10 | API: upload and review-resolve in today's shape (the desk's compatibility routes), health; the engine runs with no trace sink; optional exporters fed from record events | E9; desk D5 | API contract tests; a run with no exporter configured completes and verifies |

After E10 the launcher project starts (run spec, preflight, spend gate, backends), and Set F
belongs to cutover: the owner starts the paid parity runs through the spend gate with their own
initials.

**Amended 2026-12-10 (ADR-0029, proposed; the owner chose the route):** the launcher's run
commands, spec, preflight and spend gate start before E10, with a temporary `sandbox-bridge`
backend; the `native` backend still waits for this plan's E7
(`2026-12-10-live-run-launcher-design.md`).

## 4. What the engine reads from and writes to the record

Dependency direction: `engine` imports `mailroom_common`, `mailroom_dictionaries` and
`mailroom_record` only (`scripts/check_boundaries.py`, row `engine`). It never imports
`mailroom_dojo`, `mailroom_labels`, `mailroom_desk` or `mailroom_launcher`; the desk's node is
loaded through the `mailroom.nodes` entry-point group. The launcher composes the engine; the Dojo
reads what the engine wrote and never the other way round.

**Writes**, in the record's fixed order: blob, then event, then index.

| What | Record API | Fields the engine fills |
|---|---|---|
| The run header | `EventLog.create_run(Run)` | `kind` (`full_pipeline` or `service_period`), `backend`, `origin="native"`, `policy_name`, `policy_hash`, `prompt_set`, `prompt_hashes`, `agent_models` (from the run spec, never from a policy), `code_version`, `label_snapshot_ids`, `document_ids`, `caps` |
| Document versions and outputs | `BlobStore.put(data, role)` | roles `original`, `transcript`, `window`, `extraction`, `verdict`, `archived_record`, `report` |
| Events | `EventLog.open_writer(run_id, writer_id).append(...)`, `flush()`, `close()` | `handoff` per edge; `model_call` with `agent`, `model`, `prompt_id`, tokens, `latency_ms`, `price_basis`; `decision` per slot call and per routing decision with `decision` and `cause`; `output` for the archive outcome; `error` with a cause token (transient, defect, dead-letter); `serving` for backend fields; payloads hold our own tokens only, never document or model text |
| The derived index | `Index.apply(event)`, `Index.add_run(run)` | after each flush |
| Seals | `seal_run(log, run_id)` | at the end of an experiment run; on a fixed period for a service-period run |

**Reads:** `EventLog.iter_events(run_id, doc_id)` and `doc_head_seqs(run_id)` to resume a
document from its last complete event and to skip any step whose result is recorded;
`BlobStore.get(sha256)` for the replay client; `Index.review_queue(run_id)` to leave documents in
review alone; `audit_sandbox_run(folder)` (through the imported runs) to know which routing
inputs a stored run carries before router replay.

**Record follow-ups this plan needs** (owned by the record thread; a record schema change gets
the adversarial review):

1. A blob role for a raw model response (proposed `model_response`), so the replay client can
   serve stored step outputs of new runs; today's roles cover extractions and verdicts but not a
   sorter's or reviewer's raw answer.
2. A public "is this run closed" call (also asked by the desk plan, follow-up 2).

## 5. Risks, the time box and open questions

### Risks

| Risk | Effect | What this plan does |
|---|---|---|
| The legacy target moves: the sandbox keeps adding, promoting and retiring hotfixes while the engine is built | `legacy` chases a moving target | one pin with hashes (open question 1); later changes by explicit list; E7's re-check script fails on drift |
| Stored v1 and v2 runs predate most overlay promotions (many on 2026-12-01) | router replay with today's `legacy` disagrees with them for the wrong reason | replay each stored run against the policy its own lock implies (lock-derived overlay on `legacy`); the rc.18-era runs carry the main comparison |
| Stored runs lack some routing inputs (no per-call tokens, per-attempt extractions or slot outputs; record plan, "Notes from checking the real run folders") | some paths cannot be replayed | replay covers what is present; one new recorded rc.18 run with every input captured, started by the owner, covers the rest (as the design's calls already say) |
| Order-dependent stacks: HF-033 over HF-003, rules on `judge_verify` in the order HF-055, HF-011, and on `arbiter` HF-034's parking rule before HF-014's archive rule (F13: the old stack's HF-034 rewrote HF-014's result, which in a first-match policy means HF-034 comes first) | a different rule order gives different routes | rule order is explicit in the policy file and each documented order has a test |
| Prompt injections live in hotfix code (HF-016, HF-039, HF-041, HF-052, HF-058, HF-059, HF-060) and the base prompts live in old code | the materialised prompt set misses one and the mock end to end diverges | E6a's byte-identity check runs against the old code with the `legacy` hotfixes on, not the bare vendor |
| Model-bound thresholds (HF-035's `archive_floor_model`) | a policy would have to name a model, against R5 | open question 4 |
| LangGraph scheduling limits throughput or exact replay | the floor or router replay fails | the engine owns the graph definition; the executor can be swapped (design, "Trade-offs accepted") |
| llm-mailroom's `langchain_agents/memory.py` outcome ledger feeds state outside the record into retry prompts | exact replay breaks | not ported; its absence is an intended difference to list at E7 |

### The time box

The design time-boxes the engine stage and names the fallback (slim the current pipeline in
place). Proposed, for the owner to set (open question 6): **20 working days from E1's merge to
the E7 router-replay gate**, with a checkpoint after E4. If router replay is not matching (or
every mismatch signed off) by the end of the box, the fallback is taken; the record, labels,
Dojo and desk are unaffected.

### Open questions for the owner

1. **The `legacy` pin.** Confirm that `legacy` is the vendored llm-mailroom snapshot `8cebcd86`
   plus the default-on hotfixes at sandbox `6cc8f74`, replacing the design's 0.30.0 tag call.
   Recommended: yes, because the rc.18 run configs are the only ones that stay runnable.
2. **The Set F baseline runs.** Which rc.18-era stored runs (and which draw) are the faithfulness
   baseline, and when is rc.19 pinned? Recommended: the production slice-500 config on rc.18.
3. **Head reads.** HF-032 and HF-033 read only the head (and tail) of a document over 150,000
   characters, against "documents are never truncated". Recommended: carry them in `legacy-rc18`
   as one owned, expiring toggle for faithfulness, and test sliding windows as an experiment
   policy.
4. **Model-bound thresholds.** HF-035's floor is calibrated to one model's confidence scale.
   Recommended: the policy names the threshold slot; the value and the model it was calibrated
   for live in the run spec's calibration block, and preflight refuses a mismatch.
5. **Where the OpenRouter adapter lives.** Recommended: in the launcher (design, R5 table: backends
   are the launcher's), built right after E4 against the engine's conformance kit, so the engine
   stays provider-free.
6. **The time box.** Recommended: 20 working days from E1's merge to the E7 gate, checkpoint
   after E4.
7. **Off-by-default hotfixes** (HF-019, HF-025 to HF-027, HF-053, HF-061). Recommended: not
   ported; an experiment that needs one re-proposes it as a toggle under G5 (HF-053 as an E8
   archive-gate policy once its shadow sweep reads out).
8. **The ratchet.** Start `max_experimental` at 6 and at most 3 live toggles per node, raised only
   by an owner-approved ADR?

## Not in this project

The launcher, backends other than the fake and replay ones, the spend gate, Set F runs, the Dojo
scoring of engine runs (the Dojo reads the events), the prompt materialisation itself (project 4),
and any change to the sandbox, llm-mailroom or llm-dojo-scoring repositories.
