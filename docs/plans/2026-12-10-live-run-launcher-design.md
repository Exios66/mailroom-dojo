# Live-run launcher: the `mailroom run` command, bridge first

**Decision records:** [ADR-0029](../adr/0029-live-runs-start-through-a-sandbox-bridge-before-the-engine.md) (proposed with this design: live runs start through a temporary sandbox bridge before the engine runs documents), [ADR-0025](../adr/0025-one-command-surface-for-the-launcher-cli-tui-and-agents.md) (the command surface this design fills in)

Date: 2026-12-10. Status: **Approved route** (the owner chose "bridge first, then native" on
2026-12-10); the build steps below are open. Serves R5 (providers), R7 (CLI) and R10 (decision
experiments) of `docs/specs/2026-11-18-lean-rewrite-design.md`. Package: `packages/launcher/`
(`mailroom_launcher`, planned, project 6). Tracker: #75 (steps C1 to C6). Nothing is built yet.

## Summary

The owner wants live experiments launched from this workspace the way `local-mailroom-sandbox`
launches them today: a run spec in YAML, preflight with launch freshness, a spend gate signed with
a person's initials and capped in dollars and wall time, OpenRouter as the provider, resume and
cancel from a checkpoint, a paired report between two arms, and the core field lists (v2).

The engine runs no document yet (only E2, the policy compiler, is on `develop`), so the launcher
gets two backends behind one command and one run spec:

1. **`sandbox-bridge`, first.** The launcher drives a pinned `local-mailroom-sandbox` checkout as a
   subprocess on the operator's machine, then imports the finished run folder into a record with
   `import_sandbox_run` (ADR-0006), and the Dojo scores it. Nothing of the sandbox is copied into
   this repository or patched from it.
2. **`native`, later.** The engine graph runs in-process (engine E3 to E7), with the OpenRouter
   adapter in the launcher (engine plan, open question 5). Same spec, same commands, same gate.
   The bridge is retired once native runs pass the engine's router replay gate (E7).

## What exists today

| Capability | Sandbox (`jjb-staging` `b3c8e39`, read 2026-12-09) | This workspace (`develop` `fd06cb7`) |
|:--|:--|:--|
| Run spec | `sandbox.run/v1` YAML under `config/runs/`, parsed by `src/mailroom_sandbox/job/spec.py` | none |
| Preflight and lock | `job/preflight.py`: model, reviewer, route, price, key, held-out and hotfix checks; writes `spec.lock.json` | none |
| Launch freshness | `job/launch_gate.py`: newest staged overlay, clean tree, checkout contains `origin/main` (`code_freshness`) | none |
| Spend gate | `job/spend.py`: initials receipt, wall cap, GPU cap, OpenRouter cap and key headroom | price sheet v2 and backend profiles (`config/prices/token-prices.v2.yaml`, `config/backends/`, #124) |
| Execute, resume, cancel | `job/runner.py`, `job/checkpoint.py` (`RunStore`, torn-tail repair) | engine E2 only; E3 (typed handoffs) in progress (#129) |
| Pair report | `job/pair_report.py` (`core ARM_A ARM_B`) | `mailroom_dojo.statistics.paired`, no command |
| Record | run folders and an experiment log | the append-only record; `mailroom_record.importer.sandbox_run` imports a sandbox run folder |
| Core field lists | `job.core_fields: v2` (`config/extraction/core_fields_v2.json`) | core schemas under `config/clients/mailroom-dataset/extraction-schema/` |

## Design

### The run spec: `mailroom.run/v1`

A YAML file under `config/runs/` (planned), loaded and hashed through `mailroom_common.config`
and written into the run header. It names a backend, a policy and the agent-to-model map; no
agent, prompt or policy names a model (R5). The smoke spec the owner's run rule requires (every
experiment first runs as a `qwen/qwen3.7-flash` smoke test of the full pipeline, with
`openai/gpt-6-luna-decisions` as the decision reviewer, the rc.19 labels and core fields v2):

```yaml
schema: mailroom.run/v1
run_id: core-v2-smoke-dev
backend: sandbox-bridge          # later: native
policy: legacy
agents:                          # the agent-to-model map (R5)
  default: {provider: openrouter, model: qwen/qwen3.7-flash}
  reviewer: {provider: openrouter, model: openai/gpt-6-luna-decisions, backend: decisions}
labels: {snapshot: 9.3.1-rc.19}
extraction: {core_fields: v2}
draw: {split: dev, ids: <committed id list>}   # heldout and heldout-retired are refused
caps: {max_wall_seconds: 3600, api_cost_usd: 3.0}
bridge:                          # sandbox-bridge only
  sandbox_commit: <pinned sha>
  base_spec: config/runs/core-only-step1-dev.yaml   # a path in the sandbox checkout
```

For the bridge, the dojo spec owns what this workspace decides (run id, agent-to-model map,
labels, core field version, draw, caps). Everything else the sandbox's pipeline needs (confidence
bars, governor budgets, prompts) comes from the named sandbox base spec at the pinned commit. The
launcher writes the merged `sandbox.run/v1` spec into the run store, and preflight refuses a base
spec that names a model the dojo spec does not route.

### Commands (ADR-0025's `run` group, plus one `score` command)

| Command | Effect class | What it does |
|:--|:--|:--|
| `mailroom run spec check <file>` | `read` | validates the spec and prints its hash |
| `mailroom run preflight <file> [--live]` | `write-local` | runs every check and writes the lock; `--live` also probes the provider key and prices |
| `mailroom run estimate <file>` | `read` | the expected cost from price sheet v2 and the draw size |
| `mailroom run start <file> --initials <XX>` | `spend` | the spend gate, then execution |
| `mailroom run status <run_id>` / `run list` | `read` | progress, spend so far, state |
| `mailroom run resume <run_id> --initials <XX>` | `spend` | continues from the checkpoint under the original lock |
| `mailroom run cancel <run_id>` | `write-local` | stops after the current document and checkpoints |
| `mailroom score pair <run_a> <run_b>` | `read` | the paired comparison, a call into the Dojo |

Agents may run `read` and `write-local` commands (ADR-0025, owner decision 3) but never sign a
`spend` command.

### Preflight

- The spec is valid; the policy compiles (engine E2); every agent is routed.
- Labels: the snapshot is the newest pinned cut, as the sandbox's launch gate requires.
- Draw: never from `heldout` or `heldout-retired` (`.claude/rules/label-work.md`).
- Core fields: the named version exists and is frozen by its sha.
- Prices: every model in the spec has a row in price sheet v2; the estimate is under the cap. For
  the bridge, the sandbox's `config/api_prices.yaml` row must agree with it.
- Caps: `max_wall_seconds` and `api_cost_usd` are set on every paid run.
- `code_freshness`: a clean tree whose checkout contains `origin/staging` (`develop` holds
  unpromoted work); for the bridge, the sandbox checkout is clean and at `sandbox_commit`.
- Key: `OPENROUTER_API_KEY` is present in the environment; it is never printed or stored.

### Spend gate

`start` and `resume` refuse without initials (two to six capital letters). The receipt (initials,
time, lock hash, caps) is the run header's `signed_by`. The native backend checks the record's
running total against `api_cost_usd` before each model call and the wall clock against
`max_wall_seconds`; reaching either checkpoints and stops. The bridge passes both caps to the
sandbox, whose own gate enforces them, and records the sandbox's receipt.

### Resume, cancel and checkpoints

The bridge relies on the sandbox's `RunStore` checkpoint and imports the folder when the run
finishes or is cancelled. The native backend resumes from the record (`doc_head_seqs`), skipping
every step whose result is recorded.

### Pair report

`mailroom score pair` reads two records, checks that their locks match apart from the declared
arm difference (as the sandbox's `spec_mismatch` does), and prints per-class and per-field paired
deltas with bootstrap intervals from `mailroom_dojo.statistics.paired`: gold and ground truth in
the headline, silver in its own rows, imported and native runs never pooled.

## Build steps

Each is one PR into `develop` with its own fresh review; tests use mocks, the fake backend and a
fake `sandbox` executable, never the network or a real model.

| Step | #75 step | Builds | Waits for | Proof gate |
|:--|:--|:--|:--|:--|
| LR0 | none (docs) | this design, ADR-0029, the README rows | the owner's route (given) | every path and command named exists or is marked planned |
| LR1 | C1 | `packages/launcher/` scaffold; the `mailroom` Typer entry point mounting `record`, `labels` and `dojo`; the command registry with effect classes and the `--json` envelope; boundary test | LR0 | boundary test green; a command without an effect class is refused (mutation shown) |
| LR2 | C3 (part 1) | `mailroom.run/v1` schema, loader and hash; `run spec check`; the smoke spec | LR1 | valid specs hash stably (property test); a model named outside the agent map is refused |
| LR3 | C3 (part 2) | preflight and lock (the checks above); `run estimate` | LR2 | one test per refusal, each shown red by a planted fault |
| LR4 | C3 (part 3) | spend gate and run store: `start`, `status`, `list`, `cancel`, `resume`, on the fake backend | LR3 | a mock run records, seals and verifies; a cap reached mid-run checkpoints; a killed process resumes without repeating a document |
| LR5 | C4 (bridge) | the `sandbox-bridge` backend: spec merge, subprocess driver, status tail, import and seal | LR4 | tests against a fake `sandbox` executable; the merged spec equals the sandbox's step-1 spec field by field |
| LR6 | C2 (part) | `score pair` in the Dojo and `mailroom score pair` | LR4 | paired deltas equal the sandbox's `pair_report` on a committed synthetic pair |

**First live run:** after LR5, the owner runs `mailroom run preflight --live` and `mailroom run
start --initials <XX>` on their own machine for the smoke spec; keys stay in the local environment
and no agent starts a paid run.

**Native track:** engine E3 to E7 as the engine plan orders them, then the OpenRouter adapter in
the launcher (C4, built against E4's conformance kit with recorded fixtures) and the `native`
backend.

## Open questions and risks

- **Which branch experiments run from.** Recommended above: `code_freshness` requires the
  checkout to contain `origin/staging`. The owner may pick `develop` instead.
- **The bridge pin.** A sandbox change needs a spec bump (`sandbox_commit`), which keeps runs
  reproducible but adds a step.
- **Two price sheets.** The sandbox caps on its own sheet; preflight refuses a mismatch with price
  sheet v2 rather than trusting either.
- **Scores while bridged.** Imported runs carry `policy_name=legacy` with no policy hash, and the
  Dojo reports them as imported; bridged and native runs are never pooled in one headline.
- **Parallel work.** Engine E3 is in progress (#129); the launcher only reads the engine's public
  API, so the two tracks do not share files beyond the README map and the changelog.
