# Launcher operator tools: refreshed inventory and port plan

**Decision records:** [ADR-0025](../adr/0025-one-command-surface-for-the-launcher-cli-tui-and-agents.md) (accepted 2026-12-05: one `mailroom` command over a registry of declared effects, shared by the CLI, the TUI shell and the MCP gateway).

Date: 2026-12-02. Serves R7 (and R8, R9) of `docs/specs/2026-11-18-lean-rewrite-design.md`.
Package: `packages/launcher/` (`mailroom_launcher`, planned, project 6). Docs only: nothing in
any repository was changed to write it, and nothing here is built yet.

The owner wants every custom operator tool built in the sandbox (the TUI, the floor viewer with
recorded replay, the logger and the run watcher) carried into the launcher and improved there,
after the engine. This plan refreshes the operator-surface part of
`2026-11-18-launcher-inventory.md` (which read the sandbox at `93f298c`) against the sandbox
today, and orders the port as launcher steps after the engine's E10
(`2026-12-02-engine-plan.md`, section 3). Where the two differ on operator surfaces, this plan
wins; the old inventory's chunks L3 (CLI and TUI) and L4 (floor) are refined into the L-ops steps
of section 5. Everything under "Improvement candidates" is a proposal for the owner to pick from.

**Update 2026-12-04 (scoring requirements since this plan):** wherever the floor or the watcher
shows a headline score, it shows the Dojo's per-tier numbers (gold and ground truth in the headline,
silver in its own row, never pooled; G3, on `main`) and, beside it, the count of documents an
`integrity` contract failure left out, with failures grouped by class, stage and reason (MCP
gateway design, on `main`). Review counts are shown per cause, class and subclass, because the
owner's targets are the cost at about 20 million documents and a small review backlog
(`docs/plans/2026-12-03-design-integration.md`, section 11). A run's preflight refuses a draw from
`heldout` or `heldout-retired` unless the owner has called a milestone check
(`.claude/rules/label-work.md`; the preflight check itself is inferred, no plan names it yet).

## Sources and method

| Source | State read |
|---|---|
| `local-mailroom-sandbox` | commit `d6d3b61` (the sandbox's staging line plus one local commit), clean tree; `vendor/` ignored |
| `mailroom-dojo` | `packages/record/` and `packages/desk/` as on this branch; the engine plan; the 2026-11-18 inventory |
| `mailroom-reloaded` | not available to this pass: rows that need it say "needs mailroom-reloaded" |

- Lines are physical lines per file (`len(text.splitlines())`), counted by one scratch script over
  the sandbox checkout (working script, not committed, like the 2026-11-18 inventory's). The same
  script took "old" counts from the 2026-11-18 inventory's tables.
- "What it does" is the module docstring's first line, shortened. "Reads today" comes from the
  file names, environment variables, subprocess calls and sandbox imports found in each module,
  checked against `docs/floor.md` and `docs/pretty-logging/` in the sandbox.
- Sandbox paths are relative to the sandbox repository; `ms/` stands for its
  `src/mailroom_sandbox/`. Workspace paths under `packages/launcher/` and `config/launcher/` are
  planned. Bare file names (`items.jsonl`, `checkpoint.json`, `services.json`, …) are files the
  sandbox writes at run time inside a run folder or beacon folder, not repository paths;
  `build_graph.py` is the sandbox's vendored `vendor/llm-mailroom/src/graph/build_graph.py`.
- The sandbox's git history was not read (the worktree guard refuses git in another checkout), so
  "unchanged" below means the same line count, not proven-identical content.

## 1. Operator-surface module table

Verdicts: **port as is** (copy, rename imports, keep its tests), **port and adapt** (keep the
logic, change what it reads or where it lives), **rewrite** (keep the behaviour and its tests as a
specification, write new code over the record), **drop** (with the reason).

Record API names below are `mailroom_record`'s public surface (`__all__`): `EventLog`
(`read_run`, `iter_events`, `scan(spans=...)`, `doc_head_seqs`), `Index` (`runs`, `documents`,
`review_queue`), `BlobStore.get`, `replay_timeline`, `trace_run`, `trace_doc`, `verify_run`,
`import_sandbox_run`. Gaps `RG1` to `RG14` are section 3.

### 1.1 Sandbox modules

| Module | Lines | What it does | Reads today | Must read in the launcher | Verdict | Sandbox tests |
|---|---:|---|---|---|---|---|
| `ms/tui/__init__.py` | 15 | Package doc and the pin of `pretty_log.py`, a verbatim copy of a mailroom-ml file | nothing | nothing | port as is (the pin question is open question 3) | `test_watch.py` (`test_vendored_pretty_log_is_pinned`) |
| `ms/tui/pretty_log.py` | 2,367 | Retro terminal theme primitives (colours, owl, banners, bars, metrics) plus a mailroom-ml training monitor | stdout only; the training-monitor part reads `train_steps.jsonl`, `test_steps.jsonl`, `summary.json` | nothing for the theme; the training monitor has no launcher use | port and adapt: keep the theme, drop the training monitor (60 of its 89 top-level functions, 1,687 lines, are not reached from any sandbox module by a static call-graph walk; the other 29 are) | `test_pretty_log_formatting.py` (403), `test_watch.py`, `test_regression_guards.py` |
| `ms/tui/floor_app.py` | 760 | `sandbox floor`: resident floor viewer; background digest refresher, loopback HTTP server, run registry, recorded-replay driver, document-text endpoint | run folders under `<base>/runtime/runs/` and `<base>/run-history/` (`items.jsonl`, `nodes.jsonl`, `checkpoint.json`, `spec.lock.json`, `prompt.lock.json`, `dataset.jsonl`, `reads.jsonl`, `prompts.jsonl`, `doc_texts/`); `floor-runs.json` registry of absolute folder paths; `replay.jsonl` | `Index.runs`, `Index.documents`, `Index.review_queue`; `EventLog.iter_events` and a live read (RG6); `replay_timeline`; `BlobStore.get` for the document text (RG7); graph from the run's policy (RG9); scores from the Dojo (section 3, last row) | rewrite | `test_floor_app.py` (1,942), `test_read_ranges.py` (897), `test_regression_guards.py` |
| `ms/tui/floor_replay.py` | 466 | `build_timeline`: provider-agnostic replay of a recorded run folder; `prepare_recorded_replay` copies it into an app-owned replay run | `spec.lock.json`, `checkpoint.json`, `nodes.jsonl`, `items.jsonl` (size checks on `prompt.lock.json`, `dataset.jsonl`) | `replay_timeline(log, run_id)`, which exists and is tested for parity with this function | drop: replaced by `mailroom_record.replay_timeline`; its contract stays the reference for the differential test | `test_floor_app.py`; workspace `packages/record/tests/test_replay.py` (parity, runs when `MAILROOM_SANDBOX_CHECKOUT` is set) |
| `ms/tui/board.py` | 447 | `sandbox board`: one display of every `mailroom.beacon/v1` job, browser (SSE) or terminal | beacon heartbeat files (`MAILROOM_BEACON_DIR`, else a folder in the user's home directory); `services.json` | the same beacon files (they are a cross-package protocol, not run data) | port and adapt: serve from the one launcher server (proposal P1) | `test_board.py` (295), `test_observer_audit.py` (67), `test_observer_browser.py` (347, opt-in Chromium) |
| `ms/tui/web.py` | 996 | `sandbox watch --web`: the tray watcher in a loopback browser page over SSE, with a command list from the shell catalog | `watch.compose_watch_state` (so everything `watch.py` reads), `services.json` | the run view of step L-ops-2 | port and adapt: base it on the mailroom-reloaded browser terminal if the owner confirms (needs mailroom-reloaded) | `test_watch_web.py` (455), `test_watch_parity.py` (164), `test_observer_browser.py` |
| `ms/tui/tray_context.py` | 515 | Job-aware labels for the watcher: subtitle, route, lifecycle, panel titles, prompt identity, campaign | `spec.lock.json`, the SAND-032 driver `.times` stamps, run-store events, the experiments campaign | `EventLog.read_run` (the `Run` header: backend, policy, prompt set and hashes, agent models, caps); run lifecycle (RG5); the launcher run spec (L1, planned) | rewrite: most of it decodes sandbox-specific locks and study stamps | `test_tray_context.py` (241) |
| `ms/tui/shell.py` | 432 | `sandbox tui`: interactive local CLI with nested menus, completion and history that dispatches the parser, never a system shell | stdin; the argparse tree | the launcher's parser | port as is (the catalog is built from whatever parser it is given) | `test_operator_shell.py` (73), `test_operator_pty.py` (201) |
| `ms/tui/session.py` | 243 | Themed, tail-friendly stderr lines for long CLI jobs | run-store events passed in by the caller | record events passed in by the caller | port and adapt: merge with `console_log.py` into one renderer (P6) | `test_mailroom_session.py` (78) |
| `ms/tui/watchdog.py` | 283 | Pure alert rules for the watcher (AUTH, BURST, ERRORS, LENGTH, STALL, SPEND, ENGINE, LOGS, FAILED), rate, ETA and spend projection | what the watcher hands it: items, checkpoint state, spend, the Modal log tail | outcomes from the run view (RG3), terminal state (RG4), running cost (RG11), liveness (RG10), a backend log tail adapter | port and adapt: inputs change, thresholds move to config (P13) | `test_watchdog.py` (155) |
| `ms/tui/beacon.py` | 140 | `mailroom.beacon/v1` heartbeat writer and reader, stdlib only, meant to be copied into any family package | its beacon folder | the same | port as is (a shared protocol; keep the version line) | `test_beacon.py` (93) |
| `ms/tui/demo.py` | 210 | Synthetic looping run for `sandbox dev` and `watch --web --demo` | writes imitation SAND-032 files: `.times` stamps, run-store items, `.serving.json`, `spend.json`, Modal-style log lines, an `experiment.yaml` campaign | a synthetic record written through the engine's fake backend (engine E4, planned) | rewrite (P15) | `test_watch_demo.py` (89) |
| `ms/tui/services_panel.py` | 27 | Service status strip (CSS, JS, HTML) shared by board and watcher | published snapshot only | the same | port as is | `test_services_panel.py` (177) |
| `ms/tui/services_snapshot.py` | 71 | `mailroom.services/v1`: the last `sandbox doctor` result, published for the board, flagged stale after a limit | `services.json` beside the beacons | the same, written by the launcher's doctor (L2, planned) | port as is | `test_services_panel.py`, `test_cli_doctor.py`, `test_services_poll.py` |
| `ms/watch.py` | 1,136 | `sandbox watch`: terminal tray (in-tray cursor and total, delivered and returned, latency p50 and p95, mean score; spend against the cap; the Modal dispatch log) | `RunStore` (`checkpoint.json`, `items.jsonl`, `events.jsonl`, `spec.lock.json`), `.serving.json`, `vllm_metrics_after.json`, the spend ledger JSON (`--ledger`), `modal app logs <app>` as a subprocess, `job.metrics` | the run view (L-ops-2): `Index.documents`, item outcomes (RG3), state, cursor, total (RG4), running cost (RG11), `serving` events; a backend log adapter instead of the Modal subprocess | port and adapt: the render functions are pure and keep their tests; the readers are replaced | `test_watch.py` (404) |
| `ms/watch_target.py` | 268 | Resolves what `sandbox watch` and `sandbox web` follow: a run id, a run YAML, the SAND-032 current-run marker, else the most recently active run | run folders (`checkpoint.json`, `events.jsonl`, `items.jsonl`, `nodes.jsonl`, `spec.lock.json`), the marker file, an `experiment.yaml` beside it | `Index.runs()` (newest `created_at`) and run lifecycle (RG5); the launcher run spec | rewrite (P9) | `test_watch_target.py` (516) |
| `ms/console_log.py` | 598 | Human console logging for the CLI on stderr: one line format for the sandbox's loggers, the vendored pipeline's structlog events and run-store lifecycle events; verbosity levels, colour rules, spend checkpoints | stdlib log records; bridged structlog events; run-store events; `NO_COLOR`, `SANDBOX_PLAIN_LOGS`, `SANDBOX_LOG_VERBOSITY`, `LOG_FORMAT` | `mailroom_common.logging` records and record events; the structlog bridge goes (the engine does not use the vendored pipeline) | port and adapt (P6) | `test_console_log.py` (393) |
| `ms/api_floor.py` | 168 | Writes a `sandbox api eval` report as a run folder the floor can open | the eval report; writes `items.jsonl`, `nodes.jsonl`, `dataset.jsonl`, `checkpoint.json`, `spec.lock.json` | nothing | drop: every engine API run is a record, so the floor opens it directly (same verdict as 2026-11-18) | `test_api_floor.py` (93) |
| `scripts/floor_browser.py` | 237 | Serves the floor for browser debugging from the committed replay sample or a finished run; refuses `--live`, `--real`, `--submit`, `--initials` | `data/fixtures/floor/replay/`, copied into a gitignored scratch base | a committed synthetic record fixture | port and adapt (L-ops-7) | `test_floor_browser.py` (169) |
| `scripts/sand032/capture_watch_screenshots.py` | 602 | Deterministic SVG and ANSI screenshots of the watcher and board for the docs | pure render functions over a fake snapshot; writes `docs/assets/watch/` and `manifest.json` | the same render functions over a synthetic record | port and adapt (synthetic data only) | `test_watch_screenshots.py` (87) |
| `ms/services/beacon.py` | 24 | Publishes a service command as a beacon job | beacon folder | the same | port as is | `test_service_jobs.py` |
| `ms/services/poll.py` | 54 | Opt-in periodic doctor snapshots for the board | `services.doctor`, `runtime` | the launcher doctor (L2, planned) | port and adapt | `test_services_poll.py` (67) |
| `ms/ports.py` | 10 | Default floor port (8769) | nothing | `config/launcher/` (planned) | drop: ports are configuration (the other defaults, 8765 and 8767, are constants in `tui/web.py` and `tui/board.py`) | none named |
| `ms/job/read_ranges.py` | 638 | Records, per LLM or decision call, which character ranges of the working text the request contained (offsets only); call observers installed around the vendored pipeline | the outgoing request and the working text; writes `reads.jsonl`, `doc_texts/` | written by the engine's model client on each `model_call` event (RG7) | rewrite, in the engine rather than the launcher (the floor only reads it) | `test_read_ranges.py` (897), `test_read_ranges_invariance.py` (147) |
| `ms/job/node_trace.py` | 362 | Writes the `nodes.jsonl` start and finish rows the floor and the importer read | LangChain node callbacks | nothing: the engine writes node events itself (RG1, RG2) | drop from the operator port (its summaries go to Dojo D5, as decided 2026-11-18) | `test_node_trace.py` (449) |
| `reports/dashboard/build_floor_digest.py` | 2,410 | Builds the floor digest of all runs: graph by AST from the vendored `build_graph.py`, per-run conditions and scores, document rows with `debug` (hops, loops, modes, reads), node outcomes, stall marks | every run folder file above; the vendored graph source (`FLOOR_DIGEST_GRAPH` overrides); item `score.field_scores` | index and events for runs, documents and paths; the policy graph (RG9); Dojo measures for scores; read-range events (RG7) | rewrite: it scores (accuracy, extraction means) and parses a vendored graph, both of which move elsewhere in the workspace | `test_floor_digest.py` (338) and its self-test script |
| `reports/dashboard/selftest_floor_digest.py` | 1,832 | Deterministic gate for the digest builder (plain asserts) | fixture folders | - | rewrite as pytest tests of the new digest | itself |
| `reports/dashboard/floor.template.html` | 1,445 | The floor page: graph, RUNS rail, analysis panel (SCORES vs GT, DOCUMENTS, NODES, DEBUG), document panel, export and import | `floor_digest.json`/`.js`, `/api/floor/doc`, `/api/floor/register` | a versioned digest contract from the launcher server | port and adapt: keep the page, version the digest it reads | `test_floor_app.py` (serves it; no default-suite browser render) |

### 1.2 mailroom-reloaded rows (needs mailroom-reloaded)

The design says the TUI starts from the mailroom-reloaded TUI enhancements. Counts below are the
2026-11-18 inventory's (reloaded `2b79c28`), not re-counted.

| Source | Lines (2026-11-18) | Role | Verdict |
|---|---:|---|---|
| `src/mailroom_reloaded/api/tui/` (browser terminal, ES modules, no build step) | 5,714 (JS, CSS, HTML) | the base shell for the browser surfaces | needs mailroom-reloaded |
| `src/mailroom_reloaded/schemas/replay.py` (`replay/v1`) | 216 | richer replay payload (stations, segments with attempts and retries, generations with TTFT and `schema_valid`, rollups) | needs mailroom-reloaded: decide whether `replay_timeline` grows to carry it or the launcher adapts (RG14) |
| `src/mailroom_reloaded/obs/replay/sessions.py` | 308 | replay sessions for the viewer | needs mailroom-reloaded |
| `src/mailroom_reloaded/api/routes/ready.py` | 305 | readiness routes the TUI reads | needs mailroom-reloaded |
| reloaded JS tests (`tests/tui/js/*.test.mjs`) | 23 files | the TUI's own tests on Node's runner | needs mailroom-reloaded; CI needs Node (2026-11-18 finding 8) |

### 1.3 Totals by verdict (sandbox rows only)

| Verdict | Modules | Lines |
|---|---:|---:|
| port as is | 6 | 709 |
| port and adapt | 11 | 8,408 |
| rewrite | 7 | 6,633 |
| drop | 4 | 1,006 |
| **total** | 28 | 16,756 |

### 1.4 Commands that launch them

| Sandbox command (`ms/cli.py`) | Module | Launcher command |
|---|---|---|
| `sandbox watch [TARGET] [--web] [--once] [--ledger] [--cap-usd] [--no-logs]` | `watch.py`, `tui/web.py` | `mailroom-launcher watch` (planned); `--ledger` and `--cap-usd` go (P8) |
| `sandbox web`, `sandbox dev [--pipeline]` | `tui/web.py`, `tui/demo.py` | aliases of `watch --web` and its demo (planned) |
| `sandbox board [--tui] [--probe-interval] [--live]` | `tui/board.py` | `mailroom-launcher board` (planned); `--live` keeps its warning that a probe can wake a billed GPU |
| `sandbox floor [TARGET] [--register-run] [--replay] [--replay-run] [--replay-speed]` | `tui/floor_app.py` | `mailroom-launcher floor` (planned); `--register-run` becomes an import (P11) |
| `sandbox tui` | `tui/shell.py` | `mailroom-launcher tui` (planned) |
| `sandbox beacon update` | `tui/beacon.py` | `mailroom-launcher beacon` (planned) |
| `-q`, `-v`, `-vv` on every command | `console_log.py` | the same flags (planned) |

## 2. Delta against the 2026-11-18 inventory

### 2.1 Modules

| Change since `93f298c` | Module | Old lines | Lines now |
|---|---|---:|---:|
| added (not in the old inventory) | `ms/console_log.py` | - | 598 |
| added | `scripts/floor_browser.py` | - | 237 |
| added | `ms/job/read_ranges.py` (floor read ranges) | - | 638 |
| grown | `reports/dashboard/build_floor_digest.py` | 1,067 | 2,410 |
| grown | `reports/dashboard/selftest_floor_digest.py` | 744 | 1,832 |
| grown | `reports/dashboard/floor.template.html` | 529 | 1,445 |
| grown | `ms/tui/floor_app.py` | 484 | 760 |
| grown | `ms/job/node_trace.py` | 326 | 362 |
| grown | `ms/tui/session.py` | 220 | 243 |
| same line count | `tui/pretty_log.py`, `floor_replay.py`, `board.py`, `web.py`, `tray_context.py`, `shell.py`, `watchdog.py`, `beacon.py`, `demo.py`, `services_panel.py`, `services_snapshot.py`, `__init__.py`; `watch.py`, `watch_target.py`, `api_floor.py`, `ports.py`, `services/beacon.py`, `services/poll.py`, `scripts/sand032/capture_watch_screenshots.py` | | |
| removed | none of the operator modules | | |

The 28 sandbox rows now total 16,756 lines, 1,473 of them in the three modules added since
`93f298c` (`console_log.py`, `scripts/floor_browser.py`, `job/read_ranges.py`). Most of the growth
of the older rows is in the floor: `build_floor_digest.py` 1,067 to 2,410, `selftest_floor_digest.py`
744 to 1,832, `floor.template.html` 529 to 1,445 and `floor_app.py` 484 to 760. (The 2026-11-18
inventory groups some rows and counts the page apart, so a like-for-like total over the shared
rows is not given.) New run-folder files the floor
reads: `reads.jsonl`, `doc_texts/` (with `doc_texts/index.jsonl`), `prompts.jsonl`, and
`score.field_scores` inside `items.jsonl`. The record importer reads none of them (RG7, RG8).

### 2.2 Floor and TUI features since 2026-11-18 not covered by the old inventory

From the sandbox CHANGELOG's Unreleased section (248 entries, 36 match operator-surface words;
these are the ones about the tools themselves) and `docs/floor.md`:

1. **RUNS rail order, time window, version tags and headline scores.** Most recent first, `?order=`
   and `?since=`; each card shows when it ran (`started_utc` from the first `start` or `resume`
   event, else lock time, else last activity), `acc`, `ext`, `hub` scores, and tags for spec hash,
   sandbox version and commit (dirty mark), dependency versions, hotfix counts, prompt keys.
2. **Document block: what a score stands on.** Subclass, reviewer answer or failure, raw Dojo score
   beside the headline, false-positive fields, schema-extension fields, provider-reported cost;
   "labels the headline did not score" from stored `field_scores`.
3. **Prompts actually sent.** `prompts.jsonl`: each distinct system prompt, schema, question set,
   handoff and user message once by sha256, then one row per call; the node card lists them.
4. **DEBUG document panel (read ranges).** Working text beside per-agent, per-call read bands,
   field flags (`not read`, `misrouted`, `no specialist ran`, `not in text`), text served only on
   loopback by `GET /api/floor/doc`, `text_pairing` guard after a resume
   (`docs/design/specs/2026-11-25-floor-read-ranges-design.md`).
5. **DEBUG mode diagnosis.** Per-document `issues`, `loops`, `hops` with `why` sentences, `archive`,
   one failure `mode` with a `lever`; `?debug=`, `?issue=`, `?mode=`, `?doc=`, `?node=`, `?cell=`.
6. **Confusion-pair scope.** A selected matrix cell wins over class and DEBUG isolates for graph
   paths, counts, neighbours and the NODES table; partial pair views are labelled past the
   5,000-row digest cap.
7. **Floor audit fixes** on two production slices (six defects in what the floor showed).
8. **Offline floor browser debug** (`scripts/floor_browser.py`).
9. **Console logging** (`ms/console_log.py`, verbosity flags); no CHANGELOG entry names it.

The analysis panel (SCORES vs GT, DOCUMENTS, NODES), stalled runs and label tiers were in the
sandbox's 0.4.0 entry of 2026-11-18 and the old inventory mentions them in one line; they are
listed here because the rewrite of the digest must keep them.

## 3. Record gaps

What the floor, watcher and logger need that `mailroom_record` does not store or expose yet,
compared with R7's list and the `build_timeline` contract. "Imported" means a run brought in by
`import_sandbox_run`; "native" means one the engine writes through `LogWriter`.

| R7 item or need | Today in the record | Gap |
|---|---|---|
| Replay timeline contract | `replay_timeline(log, run_id)` returns `(timeline, meta)` in `build_timeline`'s shape; field parity with the sandbox is tested when `MAILROOM_SANDBOX_CHECKOUT` is set | none for imported runs; the native gaps below |
| Node start and finish | imported: `payload.started_ts` / `started_order` on the finishing event; native: a start row only when the writer sets `payload.started_ts` | **RG1**: no native writer convention for a node start, and no event while a node runs, so a live floor or watcher sees no in-flight node of a native run |
| Node status (running, done, paused, failed) | native status is `error` for `kind="error"`, else `done`; imported keeps the row's status | **RG13**: R7 says `failed`, the timeline (like the sandbox) says `error`; and there is no native `paused` node status |
| Step and stage | read from `payload.step` and `payload.stage` | **RG2**: the engine plan's event list names neither, so native rows have `step` and `stage` `None` |
| Agent and model | `Event.agent`, `Event.model` | none |
| Document outcomes | item rows only from events with `payload.floor == "item"` | **RG3**: a native run's `output` event becomes a node row; `test_native_run_replays` asserts `item_records == 0` for a native run |
| Terminal state, cursor, total | the importer writes a last `_run` event with `floor: checkpoint` | **RG4**: no native convention; a native run replays as `source_state: "missing"`, incomplete, final state `paused` (asserted by the same test). Ties to the engine plan's record follow-up 2 and the desk's "is this run closed" |
| Run lifecycle (start, resume, pause, cancel) | imported as `_run` events with `floor: lifecycle` | **RG5**: no native convention; the RUNS rail's `started_utc` and the watcher's lifecycle need it |
| Live reads | `iter_events` and `replay_timeline` read a whole run; `EventLog.scan(spans=...)` can read byte ranges of segments | **RG6**: no public "events after this position" read and no incremental timeline, so a live view re-reads the run on every refresh |
| Read ranges and the working text | blob roles `transcript` and `window` exist | **RG7**: no event convention for per-call ranges, no link from a range set to the content hash of the text it indexes, and the importer skips `reads.jsonl` and `doc_texts/` |
| Prompts actually sent | `Run.prompt_hashes`, `Event.prompt_id` (the configured prompt) | **RG8**: no store for the rendered request parts (schema, run-time notes) the sandbox keeps in `prompts.jsonl` (by hash, text kept out of the record events); the importer skips `prompts.jsonl` |
| Graph topology of the run | `Run.policy_name`, `Run.policy_hash` (native); `None` on imported runs | **RG9**: an imported run names no graph; the engine's E2 capture of the vendored routes could be the stored `legacy` topology for imported runs |
| Liveness (stalled runs) | event times only | **RG10**: no heartbeat or lease in the record; the engine's E9 leases live in the queue, not the record |
| Spend so far against caps | `Run.caps`; per-call tokens and `price_basis` | **RG11**: no public running-cost read (the engine's cap check computes one, E4); pricing needs the price sheet (`config/prices/`, planned by Dojo D5) |
| Version tags | `Run.code_version`, `policy_hash`, `prompt_set`, `prompt_hashes`, `label_snapshot_ids`, `source` | **RG12**: no run-spec hash and no dirty-checkout mark on `Run` (the launcher's run spec, L1, would supply them) |
| Richer replay (reloaded `replay/v1`) | none | **RG14**: attempts, retries, TTFT, `schema_valid` per generation; needs mailroom-reloaded to size |
| Scores on the floor | not a record concern | the Dojo is the one place a run is scored: the floor reads the Dojo's per-run metric table (D2's flat table) instead of computing accuracy and averaging extraction scores as the sandbox digest does |

RG1 to RG8 and RG12 are record or engine-writer conventions (a record schema change gets the
adversarial review); RG9 and RG10 need the engine; RG11 needs the engine and Dojo D5. RG13 is a
naming decision (open question 4); RG14 needs mailroom-reloaded.

## 4. Improvement candidates (proposals for the owner)

Each names the problem it fixes in today's tool, as read in the sandbox code and docs.

| # | Proposal | Problem it fixes today |
|---|---|---|
| P1 | One loopback server for watcher, board and floor | three separate stdlib HTTP servers, each with its own handler (watcher and board push over SSE, the floor page polls), on three default ports (8765, 8767, 8769) |
| P2 | Incremental floor reads from the record | the floor rebuilds the whole digest on file-stat changes, at least every 60 s while a run says running, and caps a run at 5,000 document rows ("partial pair view") |
| P3 | Stalled as a fact from engine leases | stalled is a guess: 15 idle minutes on the floor (`FLOOR_STALL_SECONDS`), an adaptive limit in the watchdog's STALL rule |
| P4 | Draw each run's graph from its own policy | the digest parses the vendored `build_graph.py` of the viewer's checkout, so an older run is drawn with today's graph |
| P5 | Pair read ranges with the text by content hash | after a resume rewrites `doc_texts/`, `text_pairing: different` withholds the bands |
| P6 | One console renderer over `mailroom_common.logging` and record events | `console_log.py` and `tui/session.py` both format run and document events, with their own colour and plain-mode rules |
| P7 | Trim `pretty_log` to the theme | 1,687 lines (60 of 89 top-level functions: the training monitor, its log parsers and its own `main`) that no sandbox module reaches, by a static call-graph walk; blocked by the verbatim-copy pin (open question 3) |
| P8 | Spend panel from the record and the price sheet | the watcher reads a ledger JSON (`--ledger`) and a cap from `--cap-usd`, whose 5.0 default is set in the CLI parser |
| P9 | Follow runs through the index | `watch_target.py` resolves the SAND-032 current-run marker and an `experiment.yaml` beside it, study-specific plumbing |
| P10 | Replay without copying | `--replay-run` materialises a `replay-recorded-<source>-<hash>` run folder and a driver appends rows to it |
| P11 | "Load previous run" imports the folder | `floor-runs.json` stores absolute paths; a moved folder is "omitted until it returns" |
| P12 | Floor scores from the Dojo | the digest computes classification accuracy and averages the stored extraction scores itself; in the workspace only the Dojo scores (required by the design, listed so the owner sees the behaviour change) |
| P13 | Watchdog thresholds in configuration | `BURST_N`, `ERROR_RATE_WARN`, `STALL_FACTOR`, `LOG_SILENT_S` and the rest are module constants |
| P14 | Backend-neutral dispatch log | the watcher streams `modal app logs` only; its ENGINE and LOGS rules are Modal-specific and an OpenRouter run has no log pane |
| P15 | Demo and screenshots from a synthetic record | `sandbox dev` writes imitation SAND-032 files, so the demo does not exercise the production read path |

## 5. Build order (after the engine's E10)

Each step is one PR with its own fresh pre-PR review (`.claude/rules/orchestration.md`). Steps
refine the 2026-11-18 chunks L3 and L4. Every step also needs: its tests passing in any order and
under `pytest-xdist`, the launcher boundary test, and one deliberate mutation shown to turn a
test red.

| Step | Builds | Waits for | Proof gate for the PR |
|---|---|---|---|
| L-ops-0 | Record and engine-writer conventions for RG1 to RG5, RG7, RG8 and RG12, a live read for RG6, and the importer reading `reads.jsonl`, `doc_texts/` and `prompts.jsonl` (owned by the record thread; adversarial review) | engine E3, E4 | a run written through the fake backend replays with one `running` row before each finish, `item_records` equal to its documents, final state `done` and `incomplete` false; the sandbox parity tests in `packages/record/tests/test_replay.py` still pass with `MAILROOM_SANDBOX_CHECKOUT` set; removing the native checkpoint event turns a test red |
| L-ops-1 | `mailroom_launcher.tui` theme (`pretty_log` as decided), `beacon`, services snapshot and strip, the one console renderer (P6); ports and watchdog thresholds in `config/launcher/` (planned) | E10; launcher scaffold | the ported render tests (`test_pretty_log_formatting.py`, `test_beacon.py`, `test_services_panel.py`, `test_console_log.py`, `test_mailroom_session.py`, adapted) green; golden ANSI frames; plain mode under `NO_COLOR`; a test that no training-monitor name remains if P7 is chosen |
| L-ops-2 | The run view: snapshot (cursor, total, done, failed, latency p50 and p95, state, lifecycle) and target resolution through `Index` (P9), refreshed incrementally | L-ops-0 | differential: on each fixture folder, the view of the imported run equals the sandbox's `watch.run_snapshot` on the source folder (gated like the replay parity test); a real second process writing the run is followed with no missed or doubled event; a killed writer's torn tail is reported, not crashed on |
| L-ops-3 | Terminal watcher on the run view: `watch`, `watchdog` (P13), tray context over the `Run` header and run spec; a backend log adapter with the Modal one first (P14), on recorded log fixtures | L-ops-2; launcher L1, L2 | one injected fault per watchdog rule (an auth line, a burst of failed documents, length errors, a cost projection over the cap, an engine death line, a silent log, a failed state, an expired lease) raises exactly that alert; `--once` frame golden; no network |
| L-ops-4 | Floor server and recorded replay from the record: the rewritten app and digest (P2, P10, P11), graph from the policy and a stored `legacy` capture for imported runs (P4), scores from the Dojo (P12), the page adapted to a versioned digest | L-ops-0; engine E2; the Dojo metric table | **the floor replays an imported sandbox run and a native engine run from the record with the same timeline as `build_timeline`**: for the imported run, equal to `build_timeline` on its source folder (gated) and to a committed capture (always); for the native run, equal to `build_timeline` over an equivalent synthetic folder written by a test helper; a sentinel string planted in a document never appears in the digest or an export; a foreign `Host` header gets 403 |
| L-ops-5 | Floor DEBUG document panel over the record: per-call ranges from events, text from `BlobStore.get` on loopback only, pairing by content hash (P5) | L-ops-4; RG7 in L-ops-0 | ranges recorded for a fake-backend run locate a planted value; a mismatched text hash withholds the bands; the text endpoint refuses a non-loopback host; no text in the digest |
| L-ops-6 | Browser surfaces under one server (P1): watcher page, board and floor; the reloaded `/tui` shell as base if the owner confirms | L-ops-3, L-ops-4; needs mailroom-reloaded | every entry point serves the same page (port of `test_watch_parity.py`); SSE reconnect test; opt-in browser tests stay outside the default gate; Node in CI decided |
| L-ops-7 | Operator shell over the launcher parser, demo and screenshots from a synthetic record (P15), the floor browser over a committed synthetic record | L-ops-1, L-ops-4 | the PTY test shows no system shell is ever spawned (port of `test_operator_pty.py`); the demo record passes `verify_run`; the screenshot manifest test; the floor browser refuses `--live`, `--real`, `--submit`, `--initials` |

## 6. Open questions for the owner

1. **The TUI base.** Is the mailroom-reloaded browser terminal still the shell for the browser
   surfaces, with the sandbox watcher, board and floor as modules in it, or do the sandbox pages
   stay as they are behind one server? (needs mailroom-reloaded)
2. **Start earlier?** L-ops-1, L-ops-2 and the imported-run half of L-ops-4 need the record only,
   not the engine. Keep everything after E10 as briefed, or let those start on imported runs?
3. **`pretty_log` provenance.** The sandbox keeps it as a verbatim, pinned copy of a mailroom-ml
   file. Keep a pinned copy (no trimming), or fork it into the launcher and trim (P7)?
4. **Node status word.** Show `failed` (R7) or `error` (today's timeline and sandbox) for a failed
   node?
5. **Document text on the floor.** Keep the DEBUG panel that shows the working text from local
   blobs on loopback only, as the sandbox does?
6. **Scores before the Dojo is ready.** May the floor ship with "no scores yet" until the Dojo's
   per-run table is readable, rather than computing any score itself?
7. **Registering outside folders.** Replace "Load previous run" registration by an import into
   the store (P11)?
8. **Beacon folder.** Keep `mailroom.beacon/v1` and its home-directory default as the shared
   family protocol, unchanged?
9. **Live backend logs.** Keep the Modal dispatch-log pane (P14) as a launcher backend adapter,
   or rely on record `serving` and `error` events only?
10. **Richer replay.** Should `replay_timeline` grow to carry what reloaded's `replay/v1` shows
    (RG14), or should the launcher compute it from events? (needs mailroom-reloaded)

## Not verified

- Content equality of the modules whose line count is unchanged since `93f298c` (no sandbox git
  history read).
- The sandbox tests were not run, and neither were the record's sandbox parity tests (no
  environment with both packages was set up for this docs pass).
- Every mailroom-reloaded row.
- Which test exercises each module was found by name search, so a test that reaches a module
  only indirectly may be missing from the table.
