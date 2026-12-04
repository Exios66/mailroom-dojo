# ADR-0013: The policy file is the graph

**Status:** Proposed
**Date:** 2026-12-02
**Deciders:** JJB (request: build the new engine in this workspace, with routing, thresholds and
experiments as configuration, so the old stack's pile of runtime fixes cannot grow back)
**Design:** [`2026-12-02-engine-plan.md`](../plans/2026-12-02-engine-plan.md)
**Related:** [`2026-12-03-design-integration.md`](../plans/2026-12-03-design-integration.md) (section 2: policies name registry ids), [`2026-12-03-threshold-method-design.md`](../plans/2026-12-03-threshold-method-design.md)

**Update 2026-12-03 (proposed, for the owner):** under the threshold method, the policy keeps
naming every threshold, cap and budget but by its registry id in `config/thresholds.yaml`
(planned), never by value; the arm's identity is the policy, registry and fitted-file hashes
together. See `docs/plans/2026-12-03-design-integration.md`, section 2. On 2026-12-04 the
arm identity was folded into the Decision ("The hashes are the identity"), Option A and the
Consequences below; the registry-id part of this update is not folded in yet.

**Update 2026-12-04:** the owner decided the integration's Q1 on 2026-12-04 as proposed, so the
registry-id part above is decided too (this record's own status is unchanged). The registry is
`config/thresholds.yaml` with its loader in `mailroom_common.thresholds` (after PR #61 merges).

## Context

The old pipeline declares its graph in Python: a table of conditional routes and plain edges in
the vendored llm-mailroom code, a Python router function per decision point, and a runtime rule
registry (`add_route_rule`) that other code can add to after import. Thresholds sit partly in the
taxonomy overlay and partly in run configs. Changing a route meant changing code, and the
sandbox changed it by wrapping the router functions at run time: six hotfixes target
`routing.after_arbiter` alone. What ran was the vendored code plus whichever wrappers were
installed, so no single file said what the graph was, and two runs could route differently
with the same configuration.

The design (`docs/specs/2026-11-18-lean-rewrite-design.md`, "The engine", R10) asks for one
named, versioned file per experiment arm whose hash is stored on every run, drawn as a picture
and compiled into the running graph from the same bytes. The engine plan
(`docs/plans/2026-12-02-engine-plan.md`, guardrails G4, G5 and G9) turns that into rules.

## Decision

- **One policy file is the whole graph.** A policy under `config/policies/` (planned, E2) names
  the nodes, the edges, each conditional edge's rules, the thresholds, the decision slots with
  their caps, and the retry and per-document budgets. The engine compiles it at load; the
  compiled graph has no edge the file does not name. `legacy` reproduces today's routing; each
  experiment arm is another policy.
- **Routing is data, evaluated by one evaluator.** A conditional edge is an ordered list of rules
  over typed handoff fields with a closed operator set, first match wins, with a required
  default. There is no Python router per node and no runtime rule registry; the compiler refuses
  an unknown field, operator, node or cause, and an unknown key anywhere in the file (G4, G9).
- **A policy cannot reach past routing.** It cannot change schemas or prompts, and it names no
  provider and no model: the agent-to-model map lives in the run spec and client profile (R5).
- **The hashes are the identity.** An experiment arm is identified by three hashes together:
  the policy's canonical hash, the threshold registry's and the fitted-threshold file's. All
  three are stored on the run: `Run.policy_name` and `Run.policy_hash`, plus the planned
  `thresholds_registry_hash` and `thresholds_fitted_hash` header fields (the fitted hash is
  null for an unfitted run, and both are null for an imported run; design integration notes,
  section 5). So a run is reproducible from the record and those files, and two arms differ
  exactly by them: two arms that differ only by a refit differ by the fitted hash.
- **Switches are declared.** Any key that turns a behaviour on or off is registered in
  `config/policies/toggles.yaml` (planned, E2) with an owner, a test and an expiry (G5 to G7;
  ADR-0014).
- **Draw from the same file.** `mailroom-engine graph --policy <name>` (planned, E2) draws the
  graph from the policy the run would compile, so the picture cannot drift from the code.
- **The executor is behind the compiler.** The policy compiles into a LangGraph graph today; the
  engine owns the graph definition, so the executor can change without touching a policy.

## Options considered

### A. A closed policy file compiled into the graph (chosen)
**Pros:** the policy, with the registry and fitted files it names, says what runs, and their
three hashes name the arm; a new route is a reviewed data change
with a compile-time check; router replay can re-run any stored run against any policy.
**Cons:** the rule language must stay small, so an unusual condition needs a new typed handoff
field or operator (a code change with a test) rather than a quick expression.

### B. Python routers per node, thresholds from configuration (today's shape)
**Pros:** any condition is easy to write. **Cons:** the graph is spread over code and config;
changing a route is a code change, and the cheapest way to change code that is vendored was a
runtime wrapper, which is how the hotfix pile grew.

### C. A runtime rule registry (`add_route_rule`)
**Pros:** experiments can add routes without editing the router. **Cons:** what is registered
depends on import and install order, is invisible in the run's configuration, and cannot be
hashed into the run.

### D. An open expression language in the policy (Python expressions evaluated at run time)
**Pros:** flexible. **Cons:** code hidden in configuration; neither closed nor checkable at
compile time; a policy could do anything a patch could.

## Consequences

- Easier: an experiment arm is one policy file plus the registry and fitted files it names, and
  their three hashes; the Dojo compares arms by those hashes, not by the policy hash alone;
  router replay feeds stored step outputs to any policy with no model call.
- Harder: every routing input must be a typed handoff field, so the E2 to E6 nodes have to emit
  what the rules read; a condition the operator set cannot express needs a reviewed change.
- The `legacy` policy (planned, E7) must match the vendored route table and the always-on and
  overlay hotfixes, proven by router replay over the stored runs.
- Revisit when: the operator set needs a construct (for example arithmetic over two fields) that
  more than one policy wants; it is added to the evaluator with tests, never as free code.

## Action items

1. [ ] E2: the policy schema, the compiler and the condition evaluator, with compile-time
   refusal tests and the comparison against the vendored route table.
2. [ ] E2: `config/policies/toggles.yaml` (planned) and its registry tests (G5 to G7).
3. [ ] E7: `legacy` and `legacy-rc18`, proven by router replay.
