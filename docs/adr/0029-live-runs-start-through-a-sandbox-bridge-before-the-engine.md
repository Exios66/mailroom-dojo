# ADR-0029: Live runs start through a sandbox bridge before the engine runs documents

**Status:** Proposed (the owner chose this route on 2026-12-10; the record awaits acceptance with its PR)
**Date:** 2026-12-10
**Deciders:** the owner (route chosen 2026-12-10 between "bridge first, then native", "native engine only" and "CLI and gates only for now")
**Design:** [`2026-12-10-live-run-launcher-design.md`](../plans/2026-12-10-live-run-launcher-design.md)
**Related:** [ADR-0025](0025-one-command-surface-for-the-launcher-cli-tui-and-agents.md) (the command surface; its context names "the run driver waits for the engine"), [ADR-0006](0006-importing-sandbox-runs.md) (how a sandbox run folder becomes a record), [ADR-0013](0013-the-policy-file-is-the-graph.md) and [ADR-0014](0014-no-patch-layer.md) (the engine the native backend runs), [`2026-11-18-workspace-port-design.md`](../plans/2026-11-18-workspace-port-design.md) (owner decision 5 of 2026-11-18, amended here), [`2026-12-02-engine-plan.md`](../plans/2026-12-02-engine-plan.md) (section 3: the launcher after E10)

## Context

The owner wants live experiments launched from this workspace: a run spec, preflight with launch
freshness, a spend gate with initials and caps, OpenRouter, resume and cancel, paired reports,
and the core field lists. Owner decision 5 of 2026-11-18 put the run driver after the engine, and
the engine plan starts the launcher after E10. On 2026-12-10 the engine has its policy compiler
(E2) on `develop` and typed handoffs (E3) in progress; the engine plan proposes a time box of 20
working days to the E7 router replay gate (its open question 6, not yet set by the owner). Until then every live run happens in
`local-mailroom-sandbox`, with its own spec, gate and reports, and this workspace only scores
imported runs.

Decision 5 also chose "no legacy driver for llm-mailroom 0.30" over its alternative, a temporary
legacy driver backend (`2026-11-18-launcher-inventory.md`, finding 4, option a). The reason then
was that the sandbox drives the pipeline by importing a vendored llm-mailroom, which this
workspace forbids.

## Decision

1. **The launcher is built now**, with the `mailroom run` commands, the `mailroom.run/v1` spec,
   preflight and the spend gate, ahead of the engine. This amends owner decision 5 of 2026-11-18
   for the launcher's run commands only, and reverses its "no legacy driver" clause for one
   temporary backend.
2. **Its first backend, `sandbox-bridge`, is temporary.** It drives a `local-mailroom-sandbox`
   checkout pinned by commit as a subprocess on the operator's machine, and imports the finished
   folder with `import_sandbox_run` (ADR-0006). It reaches the sandbox only through its command
   line and run folder, never by importing it, so the reason behind "no legacy driver" (no
   vendored llm-mailroom in this workspace) still holds. Nothing of the sandbox is copied into
   this repository or patched from it; its keys stay in the operator's local environment.
3. **The `native` backend replaces it** behind the same spec and commands once the engine passes
   E7's router replay. Then the bridge is removed, in its own PR.
4. **Bridged runs are imported runs.** They carry `origin="imported_sandbox"` and
   `policy_name="legacy"` with no policy hash. Keeping them out of one headline with native runs
   is proposed to the Dojo's run comparison (#51, tracker #52); this record does not build it.

## Options considered

- **Bridge first, then native (chosen).** This is the inventory's option a (a temporary legacy
  driver), reached through the sandbox's command line. Live runs from this workspace after about five launcher
  PRs; the command surface and the spec are the ones the native backend will use.
- **Native engine only.** No temporary code, but about twelve to fifteen PRs before the first
  live run from this workspace.
- **Commands and gates only, no execution.** Cheapest, but live runs stay in the sandbox until the
  engine lands.

## Consequences

- The launcher depends on a pinned sandbox checkout until the native backend lands; a sandbox
  change reaches a run only through a new `sandbox_commit` in its spec. The sandbox's own launch
  gate refuses a paid run from a checkout lacking its `origin/main`, and the bridge never sets
  that gate's opt-out, so the pin is bumped whenever the sandbox's `main` moves.
- Two price sheets exist while bridged; preflight refuses a run whose sandbox price row disagrees
  with price sheet v2.
- The launcher's boundary test must allow no import of `mailroom_sandbox`: the bridge talks to it
  only through its command line and its run folder.
- When the native backend lands, the bridge's code, tests and docs are deleted and this record is
  marked superseded for its decision 2.
