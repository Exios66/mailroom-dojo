# mailroom-engine

The Mailroom engine (`mailroom_engine`, project 5, plan
`docs/plans/2026-12-02-engine-plan.md`): a multi-agent graph whose shape lives in one policy file (ADR-0013),
which names its thresholds and budgets by id in the threshold registry (decided by the owner on 2026-12-04, integration Q1; the registry file arrives after PR #61 merges:
`docs/plans/2026-12-03-design-integration.md`), nodes that pass typed handoffs, one provider-free model
client, and the run record as its only state. It imports `mailroom_common`,
`mailroom_dictionaries` and `mailroom_record` and nothing else of the workspace, and it has no
patch layer (ADR-0014).

Status: step E3, node registry and typed handoffs, on top of step E2's policy schema and
compiler. A policy under `config/policies/` loads, validates, compiles against the threshold
registry, the toggle registry and the review causes, and hashes; one condition evaluator routes
a handoff through it; `mailroom-engine graph` draws it. Nodes load by name through the
`mailroom.nodes` entry-point group, pass a typed handoff whose string fields admit only short
tokens (no spaces, capitals or punctuation, at most 64 characters; a lower-case word copied from
a document would still pass, a known gap that closed vocabularies would close), and the runner
writes one `handoff` event per edge through `mailroom_record`. The `legacy` policy is a
skeleton (the vendored route table only); its rules are step E7. No real node, model client or
queue exists yet (steps E4 to E10).

## Modules

| Module | What it owns |
|:--|:--|
| `mailroom_engine.policy.schema` | The policy file's schema `mailroom.policy/v1`: closed keys, no provider or model key (R5, G9), no numeric literal (G11) |
| `mailroom_engine.policy.conditions` | The closed condition language over typed handoff fields (`HANDOFF_FIELDS`, the E2 catalog that E3's handoff must match) and its one evaluator |
| `mailroom_engine.policy.compiler` | `load_policy`, `compile_policy` (every cross-reference checked, every problem named by path and token), `CompiledPolicy` with its `policy_hash`, and `decide`, the one router (G4) |
| `mailroom_engine.policy.toggles` | The toggle registry `config/policies/toggles.yaml` and its guardrails G5 to G7 on an injected clock |
| `mailroom_engine.policy.drawing` | The Mermaid flowchart of a compiled policy |
| `mailroom_engine.handoff` | The typed `Handoff` envelope (sender, `confidence: float \| None`, blob refs, the request to the receiver, the requested-field list, violations as field and rule tokens) whose routing fields equal `HANDOFF_FIELDS`; `NodeResult`; the partial `StateUpdate` of a `DocState` (its `attempts` read-only); `handoff_from_event`, which raises `MalformedHandoff` (an `IntegrityError`) for a stored event that is not a well-formed handoff |
| `mailroom_engine.nodes` | The `Node` Protocol, `NodeContext` (blob reads and writes in the run's blob store) and `NodeRegistry`: factories by name, plug-ins through the `mailroom.nodes` entry-point group, frozen when a policy is bound (G3) |
| `mailroom_engine.runner` | `GraphRunner`: walks a document from `START` to `END`, `decide` picking each receiver, one `handoff` event per edge through the record's writer, flushed before the optional index; the policy's `document.rounds` budget caps a walk (`RoundsExhausted`) |
| `mailroom_engine.cli` | `mailroom-engine graph --policy <name>` and `mailroom-engine check --policy <name>` |

`scripts/capture_vendored_routes.py` captures the vendored llm-mailroom route table from a
sandbox checkout with `ast` (never importing it) into `tests/fixtures/vendored_route_topology.json`,
which `tests/test_legacy_topology.py` compares with the `legacy` skeleton. Run it by hand, never in
CI; its docstring has the command.

## Install and test

From the workspace root (`make install` installs every package; this installs only the engine
and what it needs, editable, because the workspace packages are not published on PyPI):

```bash
python3 -m venv .venv && .venv/bin/pip install -e packages/common -e packages/dictionaries -e packages/record -e "packages/engine[dev]"
.venv/bin/python -m pytest packages/engine/tests -q
.venv/bin/mailroom-engine graph --policy legacy      # from the workspace root
```

The test strategy is `docs/test-strategy-engine.md`: the tests that exist at E1 to E3, with
their mutation checks, and the planned failure matrix for the model client, replay, the nodes,
the queue and the API.

## Rules worth knowing

- **Boundaries.** `tests/test_boundaries.py` fails on any import of `mailroom_dojo`,
  `mailroom_labels`, `mailroom_desk` or `mailroom_launcher` (dynamic imports included), and
  `scripts/check_boundaries.py` (`make boundaries`) holds the engine's row in the workspace
  table.
- **No patch layer.** `scripts/check_no_patch_layer.py` (`make no-patch-layer`) scans every
  package's `src/` for runtime monkeypatching (G1) and for modules named like a hotfix or a
  patch (G2). An engine finding is never allowlisted: fix the node that owns the behaviour,
  with a test.
- **Tuning is configuration.** Classes, thresholds, routes, prompts and models live in
  `config/`, never in this package's code. A policy names registry ids, never numbers, and
  never a provider or a model.
- **Routing is data** (G4). Every conditional edge is decided by `decide` from the policy's
  ordered rules; there is no function that registers a route or a rule.
