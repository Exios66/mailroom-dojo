# ADR-0025: One command surface for the launcher's CLI, its TUI and agents

**Status:** Accepted (the owner accepted the four recommendations under "Owner decisions" on 2026-12-05)
**Date:** 2026-12-05
**Deciders:** JJB (request of 2026-12-05: a refined and improved sandbox CLI and TUI in this
workspace, adapted from the `local-mailroom-sandbox` one, for experimental runs, launch, agent
interfacing and the full assistive command set; the owner's answers of 2026-12-05 are under
"Owner decisions").
**Design:** [`2026-12-02-launcher-operator-tools-plan.md`](../plans/2026-12-02-launcher-operator-tools-plan.md) (the operator viewers and their build order)
**Related:** [the master design](../specs/2026-11-18-lean-rewrite-design.md) (R5 providers, R7 CLI and TUI, R9 one-way dependencies); [`2026-11-18-launcher-inventory.md`](../plans/2026-11-18-launcher-inventory.md) (section 3.4, the fate of each sandbox command group; chunks L1 to L9); [`2026-11-18-workspace-port-design.md`](../plans/2026-11-18-workspace-port-design.md) (owner decision 5: the run driver waits for the engine); [`2026-12-04-mailroom-mcp-gateway-design.md`](../plans/2026-12-04-mailroom-mcp-gateway-design.md) (section 5: the gateway, the CLI and the TUI call the same package APIs); [ADR-0006](0006-importing-sandbox-runs.md); [ADR-0007](0007-shared-leaf-packages.md); [ADR-0013](0013-the-policy-file-is-the-graph.md); [ADR-0021](0021-development-staging-main-promotion.md). Issue #75 carries the build steps; the MCP gateway tracker #37 links to it.

## Context

The master design's R7 moves the sandbox's operator CLI, its TUI and the floor replay into this
workspace, in the launcher package (`packages/launcher/`, planned, project 6). Two documents
already cover parts of that move. The launcher inventory (2026-11-18, section 3.4) gives every
sandbox command group a fate: keep, hand to the Dojo, hand to the engine or the desk, or retire.
The operator tools plan (2026-12-02) orders the port of the viewers: the watcher, the board, the
floor with recorded replay, the shell and the console renderer (steps L-ops-0 to L-ops-7). The
MCP gateway design (2026-12-04) adds a third caller: agents reaching the pipeline, the Dojo and
the archive through MCP tools, several of which (`run_preflight`, `run_start`, `run_resume`)
are launcher actions.

What none of them decides is the shape of the command surface itself. The sandbox's surface,
read on 2026-12-05 at `local-mailroom-sandbox` `efb11c5`, shows what goes wrong without that
decision:

- **One very large parser.** `sandbox` has 46 command groups, 145 parser nodes and 118 leaves
  (its generated `docs/cli-reference.md`). Most are built in one 5,016-line argparse module,
  `src/mailroom_sandbox/cli.py`, with further groups registered from other modules. Command
  logic and argument parsing sit side by side, so the same action reached from the TUI shell, the
  web watcher's command list or a script is not guaranteed to behave the same.
- **Side effects are guessed, not declared.** The generated reference prints a "Scope" line for
  every node, worked out from the command's path. For 46 of the 145 nodes the line is "Inspect
  help and implementation for side effects": nothing in the code says whether those commands
  read, write, spend or deploy. Which commands are paid lives in the sandbox's prose (its
  `CLAUDE.md`) and its hand-kept agent permission lists (its `.claude/settings.json`), apart
  from the code.
- **Models chosen outside the run spec.** The global flags `--model`, `--prompt` and
  `--agent-model` override any agent's model or prompt for one invocation. This workspace's
  rule is that no agent, prompt or policy names a model; the agent-to-model map lives in the
  run spec and the client profile (R5), and everything that tunes a run is hashed into it.
  (The sandbox's own `autoresearch` group already refuses these flags for that reason.)
- **Agents scrape human output.** Some commands have a `--json` flag (45 lines of the
  reference name it), but there is no common shape, no version on it, and no common exit code
  meaning
  "a person has to do this".

This workspace already has three package command lines, each built its own way:
`mailroom-record` and `mailroom-labels` use Typer, and `mailroom-dojo` uses argparse. All three
use exit 0 for done, 1 for a failed check or a refused operation, and 2 for a usage error;
`mailroom-record` adds 141 for a closed pipe and offers `--json` on every command. Only the
launcher may import every package (`AGENTS.md`, "Package boundaries"), so it is the one place
that can offer a single command over all of them.

Constraints that bind any option: no real model call in any test; paid runs, real model calls
and hosted writes need the owner's go-ahead, and a paid run starts only through the spend gate
with a person's initials; secrets stay in environment variables; the run driver waits for the
engine (owner decision 5 of 2026-11-18), so until then the launcher works over imported runs.

## Decision

1. **One entry point, `mailroom`, owned by the launcher.** It mounts each package's own command
   group under one name (`mailroom record …`, `mailroom labels …`, `mailroom dojo …`, and later
   `mailroom engine …` and `mailroom desk …`) and adds the launcher's own groups. The package
   entry points (`mailroom-record`, `mailroom-labels`, `mailroom-dojo`) stay, unchanged, so
   nothing that calls them today breaks and each package stays usable without the launcher. The
   launcher's own groups follow the fates in the launcher inventory, section 3.4, grouped by the
   job they serve:

   | Group | Job | Sandbox origin |
   |:--|:--|:--|
   | `run` | run spec, preflight, spend estimate, start, status, resume, cancel, list | `run`, and `eval`, `pilot`, `hf-pilot`, `matrix` as run-spec presets; `metrics estimate-suite` as the spend estimate |
   | `experiment` | designs, create, review, preflight, launch, report | `experiment`, `autoresearch` |
   | `backend` | doctor, Compose up and down, local model weights, Modal and vLLM helpers, tunnels | `doctor`, `up`, `down`, `health`, `pull-models`, `modal`, `vllm`, `tunnel`, `profiles`, `modal-matrix` |
   | `data` | dataset pull, sample, prepare (read-only toward the Hub) | `datasets`, `hf` |
   | `config` | read views of prompt sets, the agent-to-model map, policies and contracts | `prompts`, `agents`, `cutover` |
   | `score` | scorecards, comparisons, field and calibration reports, thresholds, measures, rescoring and reports, each a call into the Dojo (decision 9) | `scorecard`, `metrics` read views, `rescore`, `report`, `pain-points` |
   | `contracts` | the stage contract check of a stored run (decision 9) | none (new) |
   | `gateway` | serve, deploy and list the MCP gateway's tools (decision 9) | none (new) |
   | `view` | watch, board, floor, beacon, the interactive shell | `watch`, `web`, `dev`, `board`, `floor`, `beacon`, `tui` |
   | `commands` | the registry itself: list, show, check (decision 2) | `scripts/check_cli_surface.py` |

   Every one of the sandbox's 46 groups has one of these fates; the inventory's section 3.4
   covers 40 of them (`beacon` as `beacon update`, `deps` as the snapshots group), and the
   other six (`report`, `pain-points`, `rescore`, `splits`,
   `schemas`, `circleci`) are given a fate here:
   - **To another package's mounted group, never re-implemented:** `metrics` (apart from
     `estimate-suite`, above), `scorecard`, `rescore`, `report` and `pain-points` to the Dojo,
     which is the one place a run is scored and reported (reached through the mounted `dojo`
     group or the launcher's `score` group of thin calls, decision 9); `splits` and `schemas` to the labels
     package, which owns the split assignments and the schema lineages; `review` to the desk;
     `pipeline` to the engine.
   - **Retired, not ported:** `traces`, `api`, `subagents`, `fetch-deps`, the snapshot group
     (`deps`), `modernbert` (as the inventory says) and `circleci` (developer tooling for the
     sandbox's own CI, not an operator command).
   - **Still open:** `runbook` (the inventory leaves it open: keep a reader only if runbooks
     stay).

   The surface check (decision 7) lists each move and retirement with its reason.

2. **A command registry, with a declared effect class for every command.** Each command is
   registered with its name, its group, a one-line purpose, its output schema and exactly one
   effect class:

   | Effect class | Means | Who may run it |
   |:--|:--|:--|
   | `read` | reads the record, configuration or local files; writes nothing | anyone, agents included |
   | `network-read` | reads a public service (the Hub, a price catalogue); writes nothing outside a cache | anyone; tests use recorded fixtures, never the network |
   | `write-local` | writes the local store, a report or a cache; no money, nothing hosted | anyone, agents included, inside the store root given |
   | `spend` | can start model calls or GPU time that cost money | only through the spend gate (decision 5) |
   | `write-config` | rewrites tracked configuration that is hashed into runs (`config/`, `labels/`), such as the fitted thresholds | only a person, as any configuration change; agents never |
   | `hosted-write` | writes to a hosted service (deploys, trace sinks, dataset uploads) | only with the owner's go-ahead for that run (decision 5) |
   | `destructive` | removes data or stops a service others use (prune, dispose, erase, stop) | only a person, naming the target (decision 5) |

   The registry is plain data: a versioned file under `config/commands/` (planned; it gets a
   line in the layout map when it is created), loaded and checked by the launcher's tests. The command line, the TUI
   shell and the MCP gateway all read it, so the same command is gated the same way wherever
   it is called from, and a new caller cannot forget a gate. The agent permission lists in
   this workspace's `.claude/settings.json` that cover the launcher are generated from it (every `write-config`,
   `spend`, `hosted-write` and `destructive` command is denied or asked for), and a governance test
   fails when the two differ.

3. **Commands are thin; logic lives in the packages.** A command parses its arguments, calls
   one public function of a package (or of the launcher's own service layer for composed
   actions such as preflight), and renders the result. The gateway's tools and the TUI's
   panels call the same function. No command computes a score (the Dojo is the one place a
   run is scored), touches the record except through `mailroom_record`, or reads a model name
   from anywhere but the run spec and client profile. Typer renders the parser, as in the
   record and labels packages; the registry, not the framework, is the source of truth, so
   `mailroom-dojo`'s argparse commands are mounted through a small adapter rather than
   rewritten.

4. **One machine interface for agents.** Every command takes `--json`. Its output is one
   envelope, versioned `mailroom.cli/v1`: the command, `ok`, the data in the command's
   registered schema, an `errors` list, the effect class, and the ids and hashes of
   what was read (run, snapshot, schema, policy, run spec). Exit codes extend the packages'
   existing table without changing it: 0 done, 1 a check failed or an operation failed, 2 a
   usage error, 3 refused by a gate (a person has to act: sign, confirm or approve), 141 the
   reader went away. Each `errors` row has a `kind` from a closed list: `contract` rows carry
   the failure's class (`integrity` or `output`), stage and reason token, as the MCP gateway
   design classifies them; `gate` rows name the gate that refused (spend, hosted write,
   destructive) and what a person must do; `backend`, `usage` and `internal` rows carry a
   reason token and a stage only when one truly applies, never an invented one. Text output for people is a rendering of the same result and never
   carries document text, secrets or local paths beyond the store root given. Agents use
   `--json` or the gateway; they never parse the text output.

5. **Spend, hosted writes and destructive actions stay gated by a person.**
   - `spend` commands run only after a preflight whose receipt matches the run spec's hash,
     then a start signed with a person's initials (2 to 6 capital letters, as in the sandbox),
     recorded as the run's signer. A command-line call from a session that is not a terminal
     and carries no initials exits 3 (launcher inventory, chunk L6). Through the MCP gateway,
     `run_start` and `run_resume` pass the same gate with the human confirmation and initials
     the gateway collects from a person (MCP gateway design, section 4.2; PR #17, section 7);
     the gateway never supplies initials itself. Agents may run every preflight; they never
     sign. Spend caps and the
     price sheet come from configuration (launcher chunk L6 and Dojo D5), never a parser
     default.
   - `hosted-write` commands need the owner's go-ahead and `--confirm <service>` naming the
     target; tests use fakes, never the service.
   - `destructive` commands need the target's id typed back and are not exposed as gateway
     tools.

6. **No model, prompt or provider flags outside the run spec.** The sandbox's global
   `--model`, `--prompt` and `--agent-model` flags are not ported. A one-off change is made by
   `mailroom run spec derive <base> --set <key>=<value>`, where the keys are the run spec's own
   agent-to-alias and prompt-set fields (their names are settled by launcher chunk L1), which writes a new run spec whose parent and hash are recorded in the run.
   Model aliases resolve through the client profile, so no command names a provider or a
   model. The backend (an HTTP API, OpenRouter, Docker Compose, Modal with vLLM, a local
   server, or another
   configured provider) is the run spec's backend alias, the same for every command and every
   gateway tool.

7. **The surface is checked.** `mailroom commands check` (also run by `make check` once the
   launcher exists) fails when a registered command has no effect class, no output schema, no
   test, or no line in the generated reference, and when any sandbox command group in the
   sandbox's own generated reference (`docs/cli-reference.md` at a pinned sandbox commit, read
   from a committed copy of its group list) has neither a new home nor a listed retirement. The reference
   (`packages/launcher/docs/cli-reference.md`, planned) is generated from the registry and
   says, for each command, the effect class declared in code instead of a guess.

8. **The TUI is a view over the same registry and the record.** The interactive shell builds
   its menus from the registry, dispatches commands in process and never starts a system shell
   (as the sandbox's `tui/shell.py` already does); it shows each command's effect class and
   routes gated commands to the same refusal. The watcher, board and floor follow the
   operator tools plan (L-ops-1 to L-ops-7): they read the record and the Dojo's tables, never
   run folders, and share one loopback server. R7 makes the `mailroom-reloaded` TUI the
   starting point, extended with every native sandbox feature, and the launcher inventory
   (section 3.4) makes its browser terminal the shell for the browser surfaces; whether that
   still holds is the operator tools plan's open question 1, which this record leaves to it.
   The registry is what any such shell's command modules list.

9. **The CLI integrates with the Dojo and the MCP gateway through the same registry**
   (owner requirement of 2026-12-05).
   - **The Dojo scores; the CLI only asks it.** Every score, comparison, measure or report a
     command shows comes from a Dojo public function. Old-stack runs imported as records
     (ADR-0006) are scored by that same path, with the Dojo's refactored scoring, so the
     gateway's backward compatibility with old sandbox runs holds on the command line too.
     Every `score` command that reads documents (`run`, `compare`, `field`, `rescore`)
     passes the stage contract checker (`mailroom_common.contracts`) to the Dojo as its
     optional checker argument, with the policy the gateway design names: exclude and count
     (`integrity` failures leave a document out of the headline and are counted beside it by
     class, stage and reason; bad model output stays in and scores 0), or refuse the run above
     a configured fraction. A comparison leaves out of both runs a document either run
     excluded. A scorecard printed without the checker says "contracts not checked".
   - **Each gateway tool is a registry command, and neither package imports the other.** The
     registry file (decision 2) marks the commands that are also gateway tools. The gateway
     (one layered server, wherever PR #17 places it; `packages/gateway/` is recommended there)
     reads that file as data and calls the same package functions; the launcher starts the
     gateway through the gateway's own entry point (`mailroom gateway serve`), so no import
     cycle arises and the launcher stays the only package that imports the others. A tool and
     its command share their input and output schema and their effect class. The surface
     check (decision 7) fails when the two disagree, and lists as pending any gateway tool
     whose owning package has no command group yet. This adds one dependency to the gateway
     design: its M3 (#40) needs the registry file from step C1 of #75 (to be recorded on #37
     when C1 is claimed).
   - **Gating lines up.** `read` and `network-read` tools are open to the callers the
     gateway's team table allows. `write-local` tools write only what the gateway design
     names: a scratch store (the restore drill) and, for the review write tools
     (`review_resolve`, `review_release`, `review_escalate`, `review_defer`), desk decisions
     on the local record (ADR-0008), each behind PR #17's confirmation step. `spend` tools
     (`run_start`, `run_resume`, `classify_document`) pass the spend gate with the human
     confirmation and initials the gateway collects (decision 5); that confirmation goes to a
     person on a channel the calling agent cannot answer, so an agent that started a local
     gateway still cannot approve its own spend. `write-config`, `hosted-write` and `destructive` commands are
     never gateway tools.

   | Command (planned) | Calls | Gateway tool | Effect class |
   |:--|:--|:--|:--|
   | `mailroom run list` | `mailroom_record` index | `runs_list` | `read` |
   | `mailroom run status <run>` | record index and seals | `run_status` | `read` |
   | `mailroom run trace <run> <doc>` | `mailroom_record` replay | `document_trace` | `read` |
   | `mailroom run preflight <spec>` | launcher preflight, including `mailroom-dojo fit --check`; it writes nothing and returns a receipt hash that `run start` recomputes and compares | `run_preflight` | `read` |
   | `mailroom run start <spec>`, `mailroom run resume <run>` | launcher spend gate, then the engine | `run_start`, `run_resume` | `spend` |
   | `mailroom run classify <spec> <doc>` | launcher spend gate, then the engine on one document | `classify_document` | `spend` |
   | `mailroom score run <run>` | Dojo `score_run` (#48), with the contract checker | `score_run` | `read` |
   | `mailroom score compare <a> <b>` | the Dojo's paired comparison (#51), with the contract checker | `score_compare` | `read` |
   | `mailroom score field <run> <class> <field>` | the Dojo's field report, with the contract checker | `field_report` | `read` |
   | `mailroom score calibration <run> <point>` | the Dojo's reliability report from the threshold method's fit rows | `calibration_report` | `read` |
   | `mailroom score threshold <id>` | the threshold registry (`mailroom_common.thresholds`) and the fitted file | `threshold_lookup` | `read` |
   | `mailroom score measures` | the Dojo's measure catalogue | `measures_list` | `read` |
   | `mailroom score rescore <run> --snapshot <id>` | `score_run` against another label snapshot, no model call | none (same data as `score_run`) | `read` |
   | `mailroom score report <run>` | the Dojo's report command (planned) | none (a file writer) | `write-local` |
   | `mailroom contracts check <run>`, `mailroom contracts list` | `mailroom_common.contracts`, as `scripts/check_stage_contracts.py` does | `contracts_check_run`, `contracts_list` | `read` |
   | `mailroom labels snapshot`, `mailroom labels contract <class> <field>` (mounted `labels` group) | the labels package | `labels_snapshot`, `field_contract` | `read` |
   | `mailroom dojo fit --check` | the mounted `mailroom-dojo fit --check` (writes nothing) | none | `read` |
   | `mailroom dojo fit` | the mounted `mailroom-dojo fit` | none | `write-config` (it rewrites `config/thresholds-fitted.yaml` by default, outside any store root): a person runs it |
   | `mailroom gateway serve` | the gateway's own entry point, on loopback over a local record | none | `write-local` |
   | `mailroom gateway deploy` | the gateway on Compose or Modal (M5, #42) | none | `hosted-write` |
   | `mailroom gateway tools` | the registry's gateway view | none | `read` |

   The review tools (`review_*`) and the archive tools (`archive_*`, `delivery_status`) map
   onto the desk's and the archive's mounted groups when those exist, listed as pending until
   then. The `score` group is a launcher group of thin calls into the Dojo; `mailroom dojo`
   stays the Dojo's own mounted command line.

## Options considered

### Option A: one registry-driven `mailroom` command over thin package calls (chosen)

| Dimension | Assessment |
|:--|:--|
| Complexity | Medium: a registry, an envelope and one adapter for argparse commands |
| Cost | Low to run; the build is spread over issue #75's steps |
| Scalability | New commands and new callers (gateway, TUI) reuse the registry and its gates |
| Team familiarity | High: Typer and the exit-code table are already used here |

**Pros:** one place says what each command does to the world; the CLI, the shell and the
gateway cannot drift apart on gating; agents get a stable machine interface; a run's model
choice is always in its hashed spec. **Cons:** a registry entry for every command is extra
work; mounting an argparse package under Typer needs an adapter; the umbrella name must be
learned alongside the package names.

### Option B: port the sandbox's argparse CLI as it is, then refactor

| Dimension | Assessment |
|:--|:--|
| Complexity | Low at first, high later: one large parser with logic inside commands |
| Cost | Fastest first port |
| Scalability | Poor: every new caller re-implements gating; scope stays guessed |
| Team familiarity | High for people who know the sandbox |

**Pros:** familiar commands on day one; the shell ports unchanged. **Cons:** carries over the
problems listed in the context (guessed side effects, model flags outside the spec, logic in
commands); conflicts with the boundary rule that only package APIs hold logic; the gateway
would need its own gating.

### Option C: separate command lines per package and none in the launcher

| Dimension | Assessment |
|:--|:--|
| Complexity | Low per package |
| Cost | Low |
| Scalability | Poor for operators: no single place to launch a run and watch it |
| Team familiarity | Medium |

**Pros:** no new package surface; each package owns its commands. **Cons:** launch, preflight
and the spend gate compose several packages, and only the launcher may import them all, so
they have no home; agents would need to learn five command lines; no shared gate.

### Option D: the MCP gateway as the only interface, no launcher CLI

| Dimension | Assessment |
|:--|:--|
| Complexity | Medium |
| Cost | Needs the gateway running for every operator action |
| Scalability | Good for agents, poor for people at a terminal and for scripts and CI |
| Team familiarity | Low |

**Pros:** one interface for agents. **Cons:** R7 asks for a CLI and a TUI; a local operator
would need a server to run a preflight; CI and gate scripts want a command, not a protocol.

## Trade-off analysis

The real choice is between A and B. B is quicker to a first working command but keeps the
sandbox's two costliest faults: nothing in code says which commands spend or deploy, and models
can be chosen outside the run spec, which breaks the guarantee that a stored run says exactly
how it ran. A costs a registry entry per command and an adapter, and in return gives one gate
for every caller and a machine interface agents can rely on. Since the gateway is being built
anyway (#37) and would otherwise need its own gating, A also saves work there. C and D each
drop a caller R7 or the gateway design needs.

Typer over argparse: two of the three package command lines already use Typer, and the
registry makes the framework a rendering detail, so the choice is reversible. The sandbox shell
walks an argparse tree; the new shell walks the registry instead, which works with either.

## Consequences

- **Easier:** telling what a command does before running it; gating paid and hosted actions the
  same way in the CLI, the shell and the gateway; giving agents a stable interface; keeping the
  agent permission lists true; checking that no sandbox capability is lost silently.
- **Harder:** every command needs a registry entry, an output schema and a test before it lands;
  ad hoc model swaps need a derived run spec (one more command, but the run records it).
- **Changes for people used to the sandbox:** `sandbox run start --model X` becomes
  `mailroom run spec derive` then `mailroom run start`; `sandbox watch` becomes
  `mailroom view watch`; the sandbox's `--ledger` and `--cap-usd` watcher flags go (caps come
  from the run spec, operator tools plan P8).
- **Revisit:** the group names once the first two groups exist; whether `--json` envelopes
  need a v2 once the gateway's tool schemas settle (M3, #40); exit code 3's adoption by the
  package command lines (they keep their current codes until then).
- **Cross-repo:** none for now. The sandbox, `llm-mailroom` and `llm-dojo-scoring` keep their
  command lines until cutover; this record only describes what replaces the sandbox's here.

## Owner decisions

The owner accepted the recommended option of each question on 2026-12-05; the alternatives are
kept for the record.

1. **Entry point name.** Decided: `mailroom` (short, one name for everything), with the
   package entry points kept. Alternative: `mailroom-launcher`, as the operator tools plan
   wrote it.
2. **Typer for the launcher.** Decided: yes, as `record` and `labels` already do, with
   `mailroom-dojo` mounted through an adapter. Alternative: argparse everywhere (the sandbox's
   and the Dojo's choice).
3. **Agents and `write-local`.** Decided: agents may run `write-local` commands inside the
   store root they are given. Alternative: agents get `read` only, and every write waits for a
   person.
4. **Dropping the model flags.** Decided: drop `--model`, `--prompt` and `--agent-model`;
   use `run spec derive`. Alternative: keep them for mock runs only, recorded as a derived spec.

## Action items

Issue #75 tracks these as steps C1 to C6.

1. [ ] C1: launcher scaffold, the `mailroom` entry point, the registry with effect classes, the
   `mailroom.cli/v1` envelope, the surface check, and the mounted package command lines.
2. [ ] C2: the read commands (runs, status, trace) and the `score` and `contracts` groups on
   the service layer the gateway's M3 (#40) also calls, with the gateway's tool list built
   from the registry; scorecards wait on `score_run` (#48).
3. [ ] C3: run spec, `run spec derive`, preflight and the spend gate (launcher L1 and L6).
4. [ ] C4: backends through the run spec's alias: OpenRouter, Docker Compose, Modal with vLLM,
   local (launcher L2), each proven by a mock run with no spend.
5. [ ] C5: the shell and the viewers (operator tools plan, L-ops-1 to L-ops-7).
6. [ ] C6: experiments and autoresearch (launcher L8), after the Dojo's comparison work (#51).
7. [ ] Generate the launcher's agent permission lists from the registry, with the governance
   test, in C1.
