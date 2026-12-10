# Test strategy: `mailroom_engine` (project 5)

What the engine must prove, how each claim is tested and where the test lives. The plan is
`docs/plans/2026-12-02-engine-plan.md` (build order E0 to E10, guardrails G1 to G10); the
decisions are ADR-0013 (the policy file is the graph) and ADR-0014 (no patch layer). The
workspace-level rules are `AGENTS.md`, section 6 (R8), and `.claude/rules/test-suite-upkeep.md`.

This file was written at step E1 and updated at steps E2 and E3. The sections "E1: the
scaffold", "E2: the policy schema and compiler" and "E3: node registry and typed handoffs"
describe tests that exist today. Every later section is
the **planned** failure matrix for its step: the test files it names do not exist yet, and each
step's PR replaces "planned" with the real test and its mutation evidence, as
`docs/test-strategy-desk.md` does for D1 to D3.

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
| The package is what it says | same file: `__version__` matches the installed metadata (the E1 check that `__all__` stayed empty until E2 is replaced by the G4 surface test below) |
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

### E2 and E3: what the policy and handoff steps leave for later

The E2 and E3 tests that exist are in their sections below. These rows of the original matrix
need more than a runner that writes handoffs, so they move to the step that builds it:

| Fault or claim | Expected behaviour | Planned test |
|:---|:---|:---|
| A contract violation before a write (MCP gateway design, 3.2 and 3.3) | the write is refused; the failure carries the rule's class, the stage and the reason token. Needs the `engine` stage contract lineage under `config/contracts/stages/` (not written yet; only `legacy` is there today). E3's runner writes only `handoff` events, whose envelope already refuses anything that is not a short token; the check belongs with the first node that writes model output | `test_engine_contracts.py` (planned, E4 or E6) |
| The judge band in a new arm (integration section 11, S5; on `main` since #68) | the compiled policy reads `route.judge_band` per (class, subclass); a `decision` event at the band carries the subclass, the judge's verdict and its spend. The compiler already accepts the registry id; resolving a per-subclass fitted value and writing the event is node work | `test_decision_events.py` (planned, E6c) |
| Policy hash beside the registry and fitted hashes (ADR-0013) | the run header stores `policy_hash` with `thresholds_registry_hash` and `thresholds_fitted_hash`. The record's `Run` model has no field for the two registry hashes yet (a record follow-up); E3's tests create the run header themselves | with the run header writer (planned, E4 or the launcher) |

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
| `mailroom_engine.__all__` gains a name before E2 | `test_public_surface_is_empty_until_e2` (historical: removed at E2, when the package began to export the compiler; `test_the_public_surface_has_no_rule_registration_function` guards the surface now) |
| `mailroom_engine/__init__.py` imports `mailroom_dojo` | `test_engine_imports_no_forbidden_sibling_package`, `test_engine_imports_only_common_dictionaries_and_record` |

## E2: the policy schema and compiler (tests that exist)

| Claim | Test |
|:---|:---|
| The `legacy` skeleton's topology equals the vendored route table (the E2 proof gate) | `packages/engine/tests/test_legacy_topology.py`: the compiled `legacy` skeleton's nodes, destinations per conditional source and plain edges equal `tests/fixtures/vendored_route_topology.json`, captured from the vendored `ROUTE_SPECS` and `PLAIN_EDGES` (12 routes: the entry route plus 11 conditional ones, and 3 plain edges, at vendored llm-mailroom `8cebcd86`, sandbox `efb11c5`; pin provisional, engine plan open question 1) |
| The capture script captures faithfully or refuses | same file: the committed capture round-trips through the script's parser; `_same(...)` and annotated assignments are read; every other shape is refused by name; a second assignment or a `+=` to either declaration is refused; nothing is written inside the sandbox; a missing file, a non-git folder or an unwritable output exits 2; a plain folder inside another checkout is refused rather than read as that checkout's HEAD (`test_git_head_refuses_a_folder_inside_another_checkout`, on a real `git init` repository in `tmp_path`); the sandbox commit, the vendored commit and the file's sha256 are recorded; the pin note says whether sandbox `6cc8f74` resolves in the clone and whether the capture was taken at it, and the committed fixture keeps the absent-pin note |
| Every compile-time refusal names its path and token, and nothing else | `test_policy_compiler.py`: one table row per refusal the compiler documents (unknown, duplicate and unreachable nodes, missing or double outgoing edges, unknown, duplicate, undeclared and unused targets, skeleton with rules, missing default, missing, unknown and label-reading causes, unknown field, wrong operator or value type, unknown threshold, a `reproduced` id outside `legacy`, bad budgets, unknown, undeclared, unused, promoted and wrongly placed toggles, a name that differs from the file, a route from a non-node, a plain edge to a non-node or back to its own source (`self_loop`), a null operator on a flag or a count); a condition built or copied in Python is checked like one from a file (`bad_condition`); a real label-reading cause (`class_miss`) is refused against the workspace context too |
| A policy names no provider or model (R5, G9), holds no number (G11), and its conditions stay in the closed language | same file: a provider, model, backend or `agent_models` key at any depth and in any case, a number anywhere, an unknown operator, an extra key, an empty list and an expression string are refused at load with their token and path; an unknown key anywhere is refused; an empty or free-text equality or membership value and repeated membership values are refused; a trailing newline never passes a node, name, lineage, toggle, field, threshold, owner, test or ADR id, an equality or membership value, a registry toggle id or toggle node, or a CLI policy name; no file of any suffix under `config/policies/` or `config/prompts/` names a provider or a model, and a name planted in a `.txt`, `.md` or `.yaml` copy is found |
| Random valid policies compile and hash stably; random invalid ones are refused with the exact problems | same file, `hypothesis`: random chains of nodes with random extra destinations, random conditions and causes compile; the hash is the same on reload, under any key order and in YAML or JSON, and changes with the description or the rule order; one of six generic mutations gives exactly its expected set of problems |
| The committed policies compile and no rule can be registered (G4) | same file: every `config/policies/*.yaml` compiles against the workspace registries; `mailroom_engine.__all__` has no registration, rule, patch or hook function; the field and operator catalogs, a context's causes, `RATCHET_START`, a compiled policy's mappings (a `dataclasses.replace` copy's too) and those of the policy it keeps (defaults included) are read-only |
| The evaluator is the closed operator set over typed fields | `test_conditions.py`: an ordered comparison equals Python's for any finite numbers (`hypothesis`); a `None` field never passes one, and 0.0 is a value (HF-006); each operator, combinator and toggle; a missing field (even one a short-circuit would skip), a value that does not fit its field's kind (a `None` flag or count, a float or bool count), a rule value of the wrong type, a non-finite threshold or an int past the float range is an `EvaluationError`; too-deep nesting is refused; the file form round-trips (`hypothesis`) |
| Rule order is explicit and first match wins | `test_rule_order.py`: HF-034's parking rule before HF-014's archive rule (F13) and HF-055 before HF-011 each give the documented route, and the reverse order a different one; `decide` reads the policy's own toggle state, so on and off route apart; the default applies when nothing matches; a skeleton and a plain edge are refused by the router; a handoff missing a field any rule of the policy reads is refused before the first rule runs |
| Toggles have an owner, a test and an expiry; promotion deletes the key; live experiments are capped (G5 to G7) | `test_toggle_registry.py`: an experimental toggle fails the day after its expiry on an injected clock, a promoted one never; the experimental and per-node caps; a cap above the plan's start needs an ADR; incomplete entries, a toggle node that is neither a node name nor `START` and duplicate ids are refused; the committed registry holds today, its test ids exist, its ADR (if any) states the caps, and it agrees both ways with the committed policies; each of those three checks also runs on a synthetic registry and workspace with a red case, since the committed registry is empty |
| The toggle caps are registered decision numbers | `tests/test_thresholds_registry.py`: every numeric leaf of `config/policies/*.yaml` is in `config/thresholds.yaml` (`policy.engine.toggles.*`), and a policy has none |
| The picture comes from the compiled policy | `test_cli.py`: `graph` prints exactly the compiled `legacy` edges and its hash, and labels rules, defaults and causes; `check` prints the hash and exits 1 on an expired toggle; a path or bad name exits 2; a policy that does not compile exits 1 with its problems; a missing one, and an unwritable `--out`, exit 2 |

## Mutation check (E2)

Run on 2026-12-08 with the workspace's `.venv`, one mutation at a time, each restored before the
next. Baseline: `.venv/bin/python -m pytest packages/engine/tests -q` gave `145 passed`.

| Mutation | Test that turned red |
|:---|:---|
| `config/policies/legacy.yaml` drops `boss_escalation` from `retry_extract`'s destinations (one route of the skeleton) | `test_legacy_skeleton_topology_equals_the_vendored_route_table` |
| `policy_hash` leaves the description out | `test_random_valid_policies_compile_and_hash_stably` |
| The compiler skips the reachability check | `test_random_invalid_policies_are_refused_with_the_exact_problems` |
| The evaluator's `<=` compares as `<` | `test_an_ordered_comparison_equals_pythons_for_any_finite_numbers` |
| `condition_to_data` drops a `not` | `test_the_file_form_round_trips` |
| The G11 numeric-literal guard is removed | 3 rows of `test_a_provider_key_a_number_or_a_condition_outside_the_language_is_refused_at_load` |
| The R5 provider and model key guard is removed | 4 rows of the same test |
| The G5 expiry check is a day late | `test_an_experimental_toggle_fails_the_day_after_it_expires` |
| The router takes the last matching rule | both rows of `test_the_documented_order_wins_and_the_reverse_routes_differently` |
| `toggles.yaml`'s `max_experimental` changes without its registry entry | `tests/test_thresholds_registry.py::test_committed_registry_matches_its_sources` |

After the E2 review, on the same date (baseline `179 passed`), the tests added for its
findings were each shown red. Mutations of correct code:

| Mutation | Test that turned red |
|:---|:---|
| `CompileContext.build` marks every cause production-routable (`causes[key] = True`) | `test_a_real_oracle_cause_is_refused_against_the_workspace_context` |
| `decide` passes every toggle as on (`{k: True for k in compiled.toggles}`) | `test_decide_routes_by_the_policys_own_toggle_state[off]` |
| The provider and model name scan reads only `*.yaml` | the `.txt` and `.md` rows of `test_the_name_scan_finds_a_planted_name_in_any_prompt_or_policy_file` |
| `named_test_problems`, `caps_adr_problems` and `policy_agreement_problems` each drop one kind of problem | `test_named_test_problems_finds_a_missing_file_and_a_missing_function`, `test_caps_adr_problems_needs_an_adr_that_states_both_caps`, `test_policy_agreement_problems_finds_unregistered_and_dead_toggles` |

Regressions, red on the code before each fix and green after:
`test_a_trailing_newline_never_passes_a_name_or_token_check` (ten rows: each value was
accepted), the `huge-int` row of `test_an_unreadable_handoff_is_an_error_never_a_route`
(`OverflowError`), `test_graph_to_an_unwritable_out_path_exits_2` (`FileNotFoundError`),
`test_the_catalogs_the_context_and_the_compiled_policy_are_read_only` (no `TypeError`), the
four new rows of `test_the_script_refuses_a_shape_it_cannot_capture_faithfully`,
`test_the_pin_note_says_whether_the_proposed_sandbox_commit_resolves`,
`test_the_script_exits_2_when_the_output_cannot_be_written`, and the three new value rows of
`test_a_provider_key_a_number_or_a_condition_outside_the_language_is_refused_at_load`.

After the second E2 review (2026-12-08, baseline `198 passed` at the commit that added the last
of its tests), each new pinning row was shown red by one mutation of correct code, run on a
`git archive` copy, each restored before the next (23 of 23 caught):

| Mutation | Test that turned red |
|:---|:---|
| The equality value, the membership values, a registry toggle id or a toggle node checked with `match` instead of `fullmatch` | the `equality-value`, `membership-value`, `registry-toggle-id` and `registry-toggle-node` rows of `test_a_trailing_newline_never_passes_a_name_or_token_check` |
| The distinct-values clause of membership dropped | the `repeated-values` row of `test_a_provider_key_a_number_or_a_condition_outside_the_language_is_refused_at_load` |
| The route-source `unknown_node` check, the plain-edge `unknown_target` check or the `self_loop` check off; the null operators accept a flag or a count | the `unknown_route_source`, `unknown_edge_target`, `self_loop`, `bad_operator_null_on_flag` and `bad_operator_null_on_count` rows of `test_each_compile_time_refusal_names_its_path_and_token` |
| The count, flag or token kind check, the rule-value type check or the up-front field check of `evaluate` off | the matching rows of `test_an_unreadable_handoff_is_an_error_never_a_route` |
| `decide` skips the policy-wide field check | `test_decide_refuses_a_handoff_missing_a_field_any_rule_of_the_policy_reads` |
| `parse_condition` passes a parsed condition through, or the compiler skips its re-check | `test_a_condition_built_in_python_is_checked_like_one_from_a_file` |
| `CompiledPolicy` stops wrapping its mappings, `Policy` stops making read-only views or validating its defaults, or `RATCHET_START` is a plain dict | `test_the_catalogs_the_context_and_the_compiled_policy_are_read_only` |

The regressions among them (the kind checks, the policy-wide field check, the Python-built
condition, the toggle node, the read-only views and `self_loop`) were also red on the code
before each fix and green after.

After the PR #122 bot review (2026-12-08, baseline `200 passed`), its two regressions were red on
the code before each fix and green after, and the rule-order check it found unable to fail was
shown to fail:

| Change | Test |
|:---|:---|
| Regression: an entry-route rule could read no toggle (its source is `START`, which a toggle's `nodes` refused) | `test_an_entry_rule_reads_a_toggle_that_names_start` (`test_policy_compiler.py`): red with a `ValidationError` before the fix; it also pins that a toggle naming only real nodes is still refused there with `toggle_node` |
| Regression: `_git_head` read an enclosing repository's HEAD for a plain folder inside it | `test_git_head_refuses_a_folder_inside_another_checkout` (`test_legacy_topology.py`): red with `DID NOT RAISE CaptureError` before the fix |
| The rule-order hash check reversed the rules on a copy whose description had already changed, so it held whatever the hash did with rule order | `test_random_valid_policies_compile_and_hash_stably` now reverses them on an unmodified copy. Mutation: `policy_hash` sorts each route's rules before hashing; the new check turned red, the old one stayed green |

## E3: node registry and typed handoffs (tests that exist)

| Claim | Test |
|:---|:---|
| Each edge writes exactly one `handoff` event through the record, and the run verifies (the E3 proof gate) | `packages/engine/tests/test_handoffs.py`: the happy path is five edges, `START` to `END`, each event naming sender, receiver and how the route was chosen; a retry loop and a park record the sender's attempt and the review cause; an entry handoff with a desk decision takes the entry rule; `verify_run` is ok after each |
| Any walk is one event per edge, chained sender to receiver | same file, `hypothesis` (80 walks): every node's outcome is drawn at run time and may write a blob; the events are consecutive `handoff` events from `START`, each one's receiver is the next one's sender, the walk ends at `END` or at the rounds budget, every envelope reads back from its event, and the run verifies |
| What a node reports reaches the next edge and the final state | same file: a node's requested fields, violations, request, subclass update and blob land on the next `handoff` event and on the receiver's inbound handoff, and the returned state carries the class, subclass, attempts and every blob |
| A node cannot reset its own attempt count | same file: a node that tries to clear, set or pop `state.attempts` is refused (the mapping is read-only), stops at its retry budget, and the state still pickles equal |
| The rounds budget stops a loop with the edges walked durable | same file: a judge and review loop stops at `document.rounds` (12 runs, 13 edges on disk before `RoundsExhausted`); the run verifies |
| Blob, then event, then index | same file: with an index given, it is updated after the flush and shows no drift from the log; a node writes its blobs before it returns (the record's own tests guard the writer's refusal of an event naming a blob not stored) |
| The runner refuses what it cannot run | same file: a skeleton, a missing node, a policy without a `document.rounds` budget, a budget that is not a whole number, and a node that returns no `NodeResult` |
| A sentinel planted in a synthetic document never reaches an event (the E3 leak gate) | `test_handoff_leak.py`: nodes read the document and write a transcript, an extraction with a quote and a verdict note into blobs; the sentinel (and its upper-case form) is in no file of the run's folder and no event, while the store holds it in the original, extraction and verdict blobs (the control that the text went through the run) |
| The leak scan can fail | same file, positive controls: an event planted with the sentinel in its payload is reported by the same scan; a node passing the document text through any string field of its result (verdict, decision, failure, request, requested fields, class) is refused before anything is written, and the edges walked before it verify; a violation built with `model_construct` (no validation) carrying the text is refused too, because a nested instance is validated again |
| The envelope's routing fields are E2's catalog, unchanged | `test_handoff_envelope.py`, `hypothesis`: `routing_fields()` has exactly the keys of `HANDOFF_FIELDS`, each of the kind it names |
| Only short tokens enter an envelope | same file: text is refused in every string field and in a violation's field and rule, and the refusal echoes it in neither `str()` nor `errors()`; a token, field id or sender of 64 characters is accepted and one of 65 refused; any string a field accepts is token-shaped (`hypothesis`); a confidence must be finite (no NaN, infinity or bool); a sender is exactly what the compiler admits as a node name (E2's `NODE_NAME`) of at most 64 characters, or `START` (`hypothesis`) |
| A refusal echoes no refused key or value | same file: an extra key (by keyword, through `model_validate`, `model_validate_json` and `model_validate_strings`, and nested in a violation), an attempts key and invalid JSON are refused, and the text shows in none of `str()`, `errors()`, `json()` and the formatted traceback, with no chained exception |
| Each model loads its own JSON | same file, `hypothesis`: `Handoff`, `NodeResult` and `DocState` (with attempts and blobs) read back equal from their `model_dump_json()` (regression: a mode-blind wrap validator refused JSON lists for tuples) |
| Attempts hold only node names and counts of at least 0 | same file: a text, capitalised, 65-character or int key, a negative, bool or float count are refused when `Attempts` is built directly and through `DocState`, without echoing the key |
| A malformed stored event is refused by name | same file: a wrong kind, a missing key, a value of the wrong type or a non-token string makes `handoff_from_event` raise `MalformedHandoff` (a `MailroomError`), never a bare `KeyError`, `TypeError` or `ValueError`; so do a receiver that is not a node name or `END` (free text, `START`, 65 characters), a route kind outside `ROUTE_VIA`, a rule that is not a non-negative int exactly when the route kind is `rule` (text, a bool, -1, a rule on a default route, a rule route without one), a string `requested_fields`, and a payload carrying `sender`, `attempt` or `blobs`; the error echoes no payload key or value and chains no exception |
| Absent confidence is not 0.0 (HF-006) | same file: the runner keeps 0.0 and `None` apart; an envelope written as an event reads back equal, `None` and 0.0 included (`hypothesis`, 60 examples) |
| A partial update changes only what it sets | same file, `hypothesis`: applying a `StateUpdate` replaces exactly the keys it set, a key set to `None` clears; an update cannot name the runner's `attempts`, `doc_id` or `blobs`; the runner stamps the sender, its attempt and the state's class |
| Nodes load through `mailroom.nodes` and the registry closes on bind (G3) | `test_node_registry.py`: nodes published under the real group by an installed-looking distribution load and run a document that verifies; after `bind` a registration and a plug-in load are refused; a taken name is refused, never replaced; a missing node and a factory that builds no node are named |
| No engine source passes `replace=True` (G3) | same file: an `ast` scan of `packages/engine/src/` finds none, and a planted call is found (positive control) |

## Mutation check (E3)

Run on 2026-12-08 with the worktree's `.venv`, one mutation at a time, each restored with
`git checkout` before the next (a scratch script; the tree was clean afterwards). Baseline:
`.venv/bin/python -m pytest packages/engine/tests -q -n auto` gave `185 passed`.

| Mutation | Test that turned red |
|:---|:---|
| `routing_fields()` drops `score` | `test_routing_fields_are_exactly_the_e2_catalog_with_its_kinds` |
| The token pattern admits any text | `test_free_text_is_refused_in_every_string_field[verdict]` (first of the table) |
| No event for the edge into `END` | `test_each_edge_writes_exactly_one_handoff_event_and_the_run_verifies` |
| An absent confidence becomes 0.0 (HF-006) | `test_the_runner_stamps_sender_attempt_and_class` |
| A partial update applies every key | `test_a_partial_update_changes_exactly_the_keys_it_sets` |
| `bind` does not freeze the registry (G3) | `test_binding_a_policy_closes_the_registry` |
| The runner always takes a route's default instead of `decide` | `test_each_edge_writes_exactly_one_handoff_event_and_the_run_verifies` |
| No flush when a walk raises | `test_rounds_exhausted_stops_a_loop_with_every_edge_walked_on_disk` |
| The payload carries the document's text | `test_a_sentinel_in_the_document_never_reaches_an_event` |
| The rounds check is off by one | `test_rounds_exhausted_stops_a_loop_with_every_edge_walked_on_disk` |
| The index is never updated | `test_the_index_follows_the_flushed_events` |
| `NodeRegistry.register` passes `replace=True` | `test_no_engine_source_passes_replace_true` and `test_a_taken_name_is_refused_rather_than_replaced` |
| The entry-point group is renamed | `test_nodes_published_under_mailroom_nodes_load_and_run_a_document` |
| The runner does not stamp the sender's attempt | `test_a_review_route_records_its_cause_and_the_sender_attempts` |

After `develop` (E2's final code, #122) was merged into the E3 branch (2026-12-09, baseline
`241 passed` under `-n auto`), five mutations were run again on the merged code, each restored
with `git checkout` before the next, and each turned its test red: `routing_fields()` drops
`score`, the rounds check is off by one, `bind` does not freeze, the index is never updated,
and the sender's pattern is widened past E2's `NODE_NAME`
(`test_a_sender_is_exactly_a_policy_node_name_or_start`, falsified by `1sort`).

After the pre-PR review (2026-12-09), the plumbing a node's report travels through was
mutated, one change at a time, each restored with `git checkout` before the next; before the
plumbing test existed all five survived the full suite. Baseline `248 passed` under `-n auto`.

| Mutation | Test that turned red |
|:---|:---|
| `Handoff.from_result` sets `violations=()` | `test_a_nodes_report_reaches_the_next_event_the_receiver_and_the_final_state` |
| `Handoff.from_result` drops `requested_fields` | same |
| `Handoff.from_result` sets `doc_subclass=None` | same |
| `DocState.after_run` does not accumulate `blobs` | same |
| `run_document` returns an empty final state | same, and `test_a_node_cannot_reset_its_own_attempt_count` |

After the second pre-PR review (2026-12-09), each fix's test was shown red on the code before
the fix, then these mutations were run on the fixed code, one at a time, each restored with
`git checkout` before the next (a scratch script; the tree was clean afterwards). Baseline
`291 passed` under `-n auto`.

| Mutation | Test that turned red |
|:---|:---|
| The scrub keeps every `loc` part | `test_a_refusal_echoes_no_refused_key_or_value[extra_keyword]` |
| `handoff_from_event` chains the error (`from exc`) | `test_a_malformed_stored_event_is_refused_with_a_named_error[extra_text_key]` |
| The receiver check is removed | same test, `[receiver_free_text]` |
| The payload's `sender`, `attempt` and `blobs` are not refused | same test, `[payload_sender]` |
| `revalidate_instances` is off | `test_text_in_an_unvalidated_violation_is_refused_before_any_write` |
| `_Frozen.__init__` is not flagged as a base init | `test_every_model_loads_its_own_json` and `test_a_nodes_report_reaches_the_next_event_the_receiver_and_the_final_state` |
| `Attempts` does not check its keys | `test_attempts_hold_only_node_names_and_counts_of_at_least_zero[text_key]` |
| The sender has no length cap | `test_a_token_is_at_most_the_cap_long[sender]` |

## Gaps left for later steps

- The policy layer (E2) and the handoff layer (E3) exist; every planned row above is unproven
  until its step lands. E3's nodes are synthetic; no real node exists before E6.
- The envelope refuses anything that is not a short token (spaces, capitals, punctuation, more
  than 64 characters) but not a copied token: a node could still put one lower-case word of a
  document into a token field. Closed vocabularies for the verdict,
  decision and failure tokens (dictionaries) would close that; until then the E3 leak test uses
  a sentinel that is not token-shaped.
- When a walk exhausts its `document.rounds` budget the runner stops with `RoundsExhausted`
  after the handoff to the next node is written, and writes no `error` event: where such a
  document goes (HF-018 sends it to review) is policy work for E7, and the error taxonomy is
  E4's.
- The order "flush, then index" is held by code and by the index test's end state; a crash
  between the two is not injected here (the record's own fault tests cover the index rebuild).
- The G1 and G2 check is an accident guard, not a security boundary: dynamic loading of a
  mock library and mutation through a star import are documented coverage limits of
  `scripts/check_no_patch_layer.py`.
- The router replay depends on the stored runs named in the plan (E7); until they are
  imported, the replay test has no corpus.
