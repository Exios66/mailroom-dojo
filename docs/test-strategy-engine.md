# Test strategy: `mailroom_engine` (project 5)

What the engine must prove, how each claim is tested and where the test lives. The plan is
`docs/plans/2026-12-02-engine-plan.md` (build order E0 to E10, guardrails G1 to G10); the
decisions are ADR-0013 (the policy file is the graph) and ADR-0014 (no patch layer). The
workspace-level rules are `AGENTS.md`, section 6 (R8), and `.claude/rules/test-suite-upkeep.md`.

This file is written at step E1. The section "E1: the scaffold" describes tests that exist
today. Every later section is the **planned** failure matrix for its step: the test files it
names do not exist yet, and each step's PR replaces "planned" with the real test and its
mutation evidence, as `docs/test-strategy-desk.md` does for D1 to D3.

## Principles

- **A wrong route is a wrong score.** The engine decides which node sees a document and
  whether it parks, archives or fails. A silent change of route changes every number the
  Dojo reports, so routing is proven by replay against stored runs (E7), not by examples
  alone.
- **The record is the only state.** Every claim about what happened is checked by reading
  the run record back and verifying it (`mailroom_record.verify_run`), never by inspecting
  engine memory.
- **No real model call in any test.** Every model path runs through the fake backend (E4) or
  the replay client (E5). An adapter is tested with recorded fixtures and no network.
- **Failure is typed and never silent.** Each failure the plan names (timeout, rate limit,
  non-JSON body, truncated body, code defect, cap reached, a too-long input (HF-009), `NotRecorded`) has a
  test that asserts the exact type and the event it writes, not just "it failed".
- **Failures are classified for the Dojo** (updated 2026-12-04, MCP gateway design on `main`,
  section 3). Each node checks the `engine` stage contract lineage before it writes
  (`mailroom_common.contracts`); the class (`integrity` or `output`) comes from the violated
  rule, with its stage and reason token. Provider errors (E4) keep their own cause token and
  carry no class. The planned tests are in the E2 table.
- **Faults are real.** Killed workers are real killed processes (`kill -9` on a child
  process), leases expire on an injected clock, and disk faults are injected the way
  `docs/test-strategy-record.md` does it.
- **Invariants, not only examples.** `hypothesis` drives the compiler (random valid policies
  compile and hash stably; random invalid ones are refused with the exact error) and the
  condition evaluator (closed operator set, any typed field).
- **Tests must fail when the code is wrong.** Each step records at least one deliberate
  mutation per guarded behaviour and the test that turned red.

## E1: the scaffold (tests that exist)

| Claim | Test |
|:---|:---|
| The engine imports only `common`, `dictionaries` and `record` of the workspace | `packages/engine/tests/test_boundaries.py`: no forbidden sibling (`dojo`, `labels`, `desk`, `launcher`), only the allowed set, no import the walker cannot check |
| The boundary walker sees what it must | same file: the walker reads the engine source (non-empty), a planted forbidden import is caught for each sibling, and every spelling of a dynamic import (`importlib.import_module`, `__import__`, aliases) is seen |
| The package is what it says | same file: `__version__` matches the installed metadata; the public surface is empty until E2 (`__all__ == []`) |
| No runtime monkeypatching in any package (G1) | `tests/test_no_patch_layer.py`: the real workspace scans clean; every `packages/*/src/` tree is scanned; one planted fixture per G1 pattern (attribute assignment at any depth, `setattr` under every spelling, `sys.modules` writes, `importlib.reload`, `unittest.mock` imports, symlinks) is reported with its line and enclosing function; ordinary code is not; property tests show any assignment to an imported name is reported, and assignments to parameters and `self` are not |
| No hotfix or patch modules (G2) | same file: each planted G2 name is reported; caches, metadata and names outside the root are skipped; a word that only contains a patch word is not flagged |
| The allowlist cannot rot or hide an engine finding | same file: every entry still matches a real finding, each entry absorbs exactly one finding, a stale entry is reported, no engine finding is ever allowlisted, a malformed or non-UTF-8 allowlist is refused |
| The check fails loudly on what it cannot read | same file: a NUL byte, a too-deep expression and running out of memory while parsing are reported, not raised; an unreadable file, an unlistable folder, a folder without permissions and a missing root each exit 2 with one line |
| The check is in the gate | `make no-patch-layer` is part of `make check` (`Makefile`) |

The plan's E1 acceptance check is "each planted pattern reported (positive controls); one
mutation (removing one pattern from the scan) turns a test red". The mutation evidence for
this step is in "Mutation check (E1)" below.

## Planned failure matrix, by step

Each row names the step that writes the test. None of these test files exists yet.

### E2: policy schema and compiler

| Fault or claim | Expected behaviour | Planned test |
|:---|:---|:---|
| Unknown key, field, operator, node or review cause in a policy | refused at compile time with the YAML path | `test_policy_compiler.py` (planned) |
| A policy that names a provider or a model (G9, R5) | refused; the name scan over `config/policies/` and `config/prompts/` fails | `test_provider_free.py` (planned) |
| Rule order (HF-034's parking rule before HF-014's archive rule on `arbiter`; HF-055 before HF-011 on `judge_verify`) | first match wins; each documented order has a test that the reverse order gives a different route | `test_rule_order.py` (planned) |
| The `legacy` skeleton's topology | equals the vendored `ROUTE_SPECS` and `PLAIN_EDGES` capture (11 conditional routes plus the entry route, 3 plain edges) | `test_legacy_topology.py` (planned) |
| Policy hash | stable under key order and reload; changes with any rule; the threshold registry and fitted-threshold hashes (ADR-0013) recorded beside it | property test in `test_policy_compiler.py` (planned) |
| Toggles (G5 to G7) | schema and `toggles.yaml` agree both ways; a past-`expires` experimental toggle fails on an injected clock; a promoted toggle whose key remains is refused; the experimental cap and the per-node cap hold | `test_toggle_registry.py` (planned) |
| A contract violation before a write (MCP gateway design, 3.2 and 3.3) | the write is refused; the failure carries the rule's class, the stage and the reason token | `test_engine_contracts.py` (planned) |
| A numeric literal in a policy (integration Q1) | refused at compile time; a policy names registry ids only | `test_policy_compiler.py` (planned) |
| The judge band in a new arm (integration section 11, S5; on `main` since #68) | the compiled policy reads `route.judge_band` per (class, subclass); a `decision` event at the band carries the subclass, the judge's verdict and its spend | `test_decision_events.py` (planned) |
| Every edge goes through the policy router (G4) | a walk of the compiled graph finds no other edge function; `mailroom_engine.__all__` has no rule-registration function | `test_policy_compiler.py` (planned) |

### E3: node registry and typed handoffs

| Fault or claim | Expected behaviour | Planned test |
|:---|:---|:---|
| One `handoff` event per edge | each edge writes exactly one event; the run verifies | `test_handoffs.py` (planned) |
| Hostile model text across a handoff | a sentinel string planted in a synthetic document never appears in any event payload (with a positive control that the scan sees it) | `test_handoff_leak.py` (planned) |
| Registering a node after start (G3) | refused; no engine source passes `replace=True` | `test_registry_closed.py` (planned) |

### E4: model client and fake backend

| Fault | Expected behaviour | Planned test |
|:---|:---|:---|
| Timeout | typed failure, recorded before the engine acts | `test_model_client_faults.py` (planned) |
| Rate limit with `retry_after` | waits as told on an injected clock; never parks the document | same (planned) |
| Non-JSON body (HF-054), truncated body | one repair re-ask, then a typed failure; both calls recorded | same (planned) |
| Too long for the output budget (HF-048) | one length re-ask, then a typed failure | same (planned) |
| Code defect in an adapter (HF-056) | a typed code-defect failure, distinct from a model failure | same (planned) |
| Spend cap reached mid-document (HF-004) | the call over the cap is refused from the record's running total; no call is made | same (planned) |
| The bytes sent are the bytes hashed (G8) | for every agent, the captured request hash equals the recorded `prompt_id` hash | `test_prompt_hash.py` (planned) |
| An adapter honours the Protocol | the conformance kit passes for the fake backend and, with recorded fixtures, for the OpenRouter adapter | `test_adapter_conformance.py` (planned) |

### E5: replay client

| Fault or claim | Expected behaviour | Planned test |
|:---|:---|:---|
| Replay of a run recorded through the fake backend | identical event sequence | `test_replay.py` (planned) |
| A step output that was never recorded | typed `NotRecorded`, never a fresh model call | same (planned) |
| A replay whose stored outputs differ from the policy's expectation | every mismatch listed with its document and step, never dropped | same (planned) |

### E6 and E7: nodes, policies and router replay

| Claim | Expected behaviour | Planned test |
|:---|:---|:---|
| Each hotfix family row has its native home | one test per row of the plan's behaviour inventory, in the node or policy that owns it (for example HF-033 over HF-003 in the intake rows) | per-node test files (planned) |
| Rendered prompts match the old code (E6a) | the rendered prompts are byte-identical to the old code's with the `legacy` hotfixes on (capture script run in the sandbox, never in CI) | the capture comparison test (planned) |
| The specialist asks for the effective schema (integration section 11, S2 and S3) | a document's request lists its class core plus its subclass or family fields; a subclass-only field (merger `exchange_ratio`) is never asked of a subclass whose schema lacks it | `test_effective_schema_request.py` (planned) |
| A new document type needs no engine edit (R4) | a synthetic type runs end to end from a profile entry, a schema and a prompt, and no engine source names it | `test_synthetic_document_type.py` (planned) |
| Router replay against stored runs | for each stored document-run, the path of handoffs and the final outcome are identical to the stored run under the policy its lock names; every mismatch listed | the replay script and its test (planned) |
| Mock end to end (E7) | the fixture set gives the same outcomes on the old pipeline in mock mode and on the new engine with the fake model | the mock parity test (planned) |
| Desk hand-off | the engine flushes and closes its writer before a park; a desk outage never parks; a resolved case resumes from the record | `test_desk_handoff.py` (planned) |

### E8: decision slots

| Claim | Expected behaviour | Planned test |
|:---|:---|:---|
| Each slot off by default | the default policy runs with every slot off | `test_decision_slots.py` (planned) |
| Each slot on and off | each slot runs both ways through the replay client | same (planned) |
| Caps | the call over a slot's cap is refused | same (planned) |
| One `decision` event per call | probability and cause carried as our own tokens, never model text | same (planned) |

### E9: queue and workers

| Fault | Expected behaviour | Planned test |
|:---|:---|:---|
| A worker killed with `kill -9` mid-document | the document resumes on another worker without repeating a recorded call | `test_queue_kill.py` (planned, real child process) |
| Lease expiry | the lease is reclaimed after expiry on an injected clock; a live heartbeat keeps it | `test_queue_leases.py` (planned) |
| Breaker states | an open breaker makes documents wait, never park; half-open lets one call through | `test_breaker.py` (planned) |
| Repeated failure | dead-letter after the set number of attempts, with the cause | `test_queue_leases.py` (planned) |
| Duplicate upload | links to the first result by content hash and policy | `test_queue_dedupe.py` (planned) |
| Throughput | at or above 249 documents a minute with the fake model and durable writes; the bench script writes the report (not a unit test, not in CI) | bench script (planned) |

### E10: API

| Claim | Expected behaviour | Planned test |
|:---|:---|:---|
| Upload and review-resolve keep today's shape | contract tests against the desk's compatibility routes | `test_api_contract.py` (planned) |
| No trace sink is required | a run with no exporter configured completes and verifies | same (planned) |

## What is tested, by risk

Protect first, in the order `.claude/rules/test-suite-upkeep.md` gives: the record's
integrity (every engine write goes through `mailroom_record` and is verified), then routes
and outcomes (the router replay, E7, is the engine's equivalent of score parity), then the
spend cap and the model client's failure taxonomy, then the guardrails, then everything else.

## Mutation check (E1)

Run on 2026-12-04 with the workspace's `.venv`, one mutation at a time, each restored before
the next. Baseline: `.venv/bin/python -m pytest packages/engine/tests tests/test_no_patch_layer.py -q`
gave `240 passed, 3 skipped` (the three skips: folder permissions do not bind when the tests
run as root; the injected-fault tests cover the same path).

| Mutation | Test that turned red |
|:---|:---|
| `scripts/check_no_patch_layer.py` stops reporting an item store or delete on `sys.modules` (one pattern removed from the scan, the plan's E1 check) | 7 tests: `test_each_planted_g1_pattern_is_reported` for `sys-modules-item`, `sys-modules-alias`, `sys-modules-from`, `sys-modules-del`, `rebound-sys-modules` and `rebound-sys`, and `test_cli_prints_one_line_per_finding_and_exits_1` |
| `mailroom_engine.__all__` gains a name before E2 | `test_public_surface_is_empty_until_e2` |
| `mailroom_engine/__init__.py` imports `mailroom_dojo` | `test_engine_imports_no_forbidden_sibling_package`, `test_engine_imports_only_common_dictionaries_and_record` |

## Gaps left for later steps

- No engine behaviour exists yet: every planned row above is unproven until its step lands.
- The G1 and G2 check is an accident guard, not a security boundary: dynamic loading of a
  mock library and mutation through a star import are documented coverage limits of
  `scripts/check_no_patch_layer.py`.
- The router replay depends on the stored runs named in the plan (E7); until they are
  imported, the replay test has no corpus.
