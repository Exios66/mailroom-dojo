# mailroom-dojo

Mailroom is the ingress for a client's documents. A document arrives, a sorter names its
class, a specialist for that class extracts the fields that class's schema asks for, and
anything the policy will not archive goes to a person. This repository is the lean rewrite
of that system: installable packages, one append-only run record, and the tuning (classes,
schemas, prompts, thresholds, labels) in files rather than in code.

The Dojo is the only place a run is scored. It reads a record and the committed labels and
returns field scores, comparisons and fitted cutoffs. It never calls a model. Pipeline runs
will be written by the engine and the launcher; the desk already appends review events to
the record. The engine compiles its policy files (step E2) and runs no document yet. The launcher has its
first step: one `mailroom` command over the packages, with every command registered and gated by
its effect class ([ADR-0025](docs/adr/0025-one-command-surface-for-the-launcher-cli-tui-and-agents.md));
run specs and live runs follow ([ADR-0029](docs/adr/0029-live-runs-start-through-a-sandbox-bridge-before-the-engine.md)).

The master design is `docs/specs/2026-11-18-lean-rewrite-design.md` (requirements R1 to R10).
`docs/plans/README.md` says which later design wins when two disagree. Decision records are
in `docs/adr/`.

## What is running today

Five document classes live in the mailroom-dataset client profile: contract, corporate
record, correspondence, insurance claim and merger agreement. Each class has a versioned
core schema, and each subclass has a schema derived from that core, with an exclude or an
add only where the evidence supports it. Insurance claims and corporate records carry the v2 field lists the
owner ruled on (#76); the other three classes keep their v1 fields. Two re-derivations since
(#78 and #93) changed no field, so the newest files are `core.v4.yaml` for those two classes
and `core.v3.yaml` for the other three. The contract and merger cores are still
placeholders, so they have no specialist prompt yet.

What you can actually do with the tree on `main`:

- **Keep a run honest.** `mailroom_record` stores an append-only, hash-chained log and a
  content-addressed blob store. `mailroom-record verify` walks a run and reports damage
  without raising on it. The same CLI seals, reindexes, traces, packs and prunes. The
  package imports nothing else of ours, so a stored run does not depend on the scorer or
  the pipeline.
- **Score against labels you can reload.** `labels/` holds committed snapshots (Hub,
  interim, near-gold, subclass corrections, and one review snapshot). A manifest hash is
  checked before a row is read. Precedence turns those layers into one label per field.
  Gold is a label a signed gold gate round made, plus eight pinned legacy review
  decisions; other labels are ground truth or silver. Headline numbers and the threshold
  fit read gold and ground truth. `mailroom-labels verify` and `mailroom-labels coverage`
  check a snapshot against the client profile.
- **Ask a specialist for the fields the schema kept.** `config/prompts/core_v1/` is a
  candidate prompt set, generated from the schema lineages and the field contracts. It is
  not the production default until a paired run shows it holds its gain. `make prompts`
  fails if a generated file was edited by hand or has drifted. Correspondence, insurance
  and corporate records have prompts. Contract and merger wait on their cores.
- **Fit a cutoff without hand-setting it.** `config/thresholds.yaml` registers every
  decision number. `mailroom-dojo fit` reads calibration rows (the `calibration` split
  only) and writes `config/thresholds-fitted.yaml` with the hash of every input. That
  fitted file is not in the tree until a fit is run. `mailroom-dojo fit --check` names a
  stale input and does not refit.
- **Score a whole run.** `mailroom_dojo.runs.score_run` reads one sealed run from the record,
  verifies it first, applies the stage-contract gate, scores each document on its effective
  schema and returns a frozen scorecard whose rows are keyed by label slice (trusted: gold and
  ground truth; silver), never pooled. It is a Python API; there is no command for it yet.
- **Sort the intake offline.** `mailroom-dojo intake-classifier train|diagnose|disagree` trains
  the offline intake classifier (training reads `pool` and `calibration`, the checks `dev`
  only), scores it on one split and flags where it disagrees with a sorter run. It is a second
  opinion beside the sorter, never a prompt input, and makes no model call.
- **Check document roles.** `mailroom-labels verify --document-roles` and `coverage
  --document-roles` read a client's `document-roles.yaml`: what each `group_role` token means
  (claim-level, attachment or package; ADR-0027).
- **Review a case in Python.** `mailroom_desk` folds review events on the record into a
  queue: enqueue, claim, resolve, and a case view. The human-review node and the desk CLI
  are not built yet.

The first gold-gate round is drafted under `docs/gold-gate/` and has not been run. The
held-out split is never sampled or used for a decision unless the owner opens a held-out
round or calls a milestone check (`.claude/rules/label-work.md`).

## Quick start

Python 3.11 or later. CI tests 3.11, 3.12 and 3.13.

```bash
make install   # .venv with every package, in dependency order, and the dev tools
make test      # every package's suite and the workspace tests
make check     # the gates below, in CI's order
```

If `python3` is older than 3.11, name a newer interpreter: `make install PY=python3.12`.

To work on one package, install it and what it needs. Labels needs the record:

```bash
python3 -m venv .venv && .venv/bin/pip install -e "packages/record[dev,analysis]" -e "packages/labels[dev]"
.venv/bin/python -m pytest packages/record/tests packages/labels/tests -q
```

Each package README has its own install line and, for most packages, a test command.

## Where to read next

| You want | Start here |
|:---|:---|
| The rules for a change, a PR or a test | `AGENTS.md`, then the matching file in `.claude/rules/` |
| Which design is current | `docs/plans/README.md` |
| What a word means | `docs/glossary.md` (generated; edit the dictionary, not the page) |
| How the packages relate | `knowledge/_meta/index.md`, or `knowledge/synthesis/syn-workspace-overview.md` |
| What is open and not on `main` | `knowledge/synthesis/syn-work-in-progress.md` |
| Where each schema version lives | `knowledge/synthesis/syn-core-extraction-schemas.md` |
| How to score, fit or add a document type | `packages/dojo/README.md` |
| How a label snapshot is built and checked | `packages/labels/README.md` and `labels/README.md` |
| How a prompt is generated | `config/prompts/README.md` |

## Packages

| Package | Module | What it is today | Read more |
|:---|:---|:---|:---|
| `common` | `mailroom_common` | Shared leaf: errors, hashing, strict YAML, JSON Lines, logging | [`packages/common/README.md`](packages/common/README.md) |
| `dictionaries` | `mailroom_dictionaries` | Versioned vocabularies and the glossary source | [`packages/dictionaries/README.md`](packages/dictionaries/README.md) |
| `record` | `mailroom_record` | The run record, blob store, verify, replay, pack | [`packages/record/README.md`](packages/record/README.md) |
| `labels` | `mailroom_labels` | Snapshots, precedence, the quality gate, schema lineages, prompt generation | [`packages/labels/README.md`](packages/labels/README.md) |
| `desk` | `mailroom_desk` | The review queue as a fold over record events. API only, so far | [`packages/desk/README.md`](packages/desk/README.md) |
| `dojo` | `mailroom_dojo` | Field scoring, classification metrics, the threshold fit and the judge band, whole-run scoring from the record (`score_run`), and the offline intake classifier | [`packages/dojo/README.md`](packages/dojo/README.md) |
| `engine` | `mailroom_engine` | Step E2: the policy schema and compiler, the condition evaluator, the toggle registry and `mailroom-engine graph`; no nodes yet | [`packages/engine/README.md`](packages/engine/README.md) |
| `launcher` | `mailroom_launcher` | Step C1: the `mailroom` command, which mounts the record, labels and Dojo commands, and the command registry with its effect-class gate; run specs and backends later. The only package allowed to import all of the others | [`packages/launcher/README.md`](packages/launcher/README.md) |

## Development

`make help` lists every target. The Makefile is what CI runs.

| Command | What it does |
|:---|:---|
| `make install` | Create `.venv` with every package (dependency order, dev extras) and the dev tools |
| `make test` | Run every package's tests and the workspace tests |
| `make test-fast` | The same tests with `pytest -x -q -n auto`: stop at the first failure, run in parallel |
| `make check` | Every gate, in CI order: lint, typecheck, spell, boundaries, no-patch-layer, layout, prompts, session-links, test. CircleCI calls no `make` target for `no-patch-layer`, but its `test` job runs the same scan through `tests/test_no_patch_layer.py` |
| `make prompts` | Compare the generated specialist prompts with the schemas and contracts. Writes nothing |
| `make lint` | `ruff check` and `ruff format --check` (no changes made) |
| `make format` | Apply ruff's safe fixes and formatting |
| `make typecheck` | `mypy --strict` over `common`, `dictionaries`, `engine`, `launcher`, `scripts/` and `tests/` (`[tool.mypy]` in `pyproject.toml`). A clean run is not a claim about `labels`, `dojo` or `desk` |
| `make spell` | `codespell` over the tracked text (config in `pyproject.toml`) |
| `make boundaries` | The one-way dependency rule between packages |
| `make no-patch-layer` | No runtime monkeypatching and no hotfix or patch modules in any package's `src/` (ADR-0014); in CI, the `test` job runs the same scan through `tests/test_no_patch_layer.py` |
| `make layout` | This README's layout map against the real folders |
| `make release-check` | The changes since the last release tag, the suggested next version once a threshold in `config/release/policy.json` is met, and any squash-merged PR `CHANGELOG.md` misses; merge commits (promotions, back-merges) are not counted or checked, since the squash commits they carry are (ADR-0024) |
| `make docs-sync` | The wiki's last ingest and work-in-progress rows against `main`, `CHANGELOG.md`'s coverage, sections and links, and every fact in `config/docs-sync/claims.json` against its source; `DOCS_SYNC_ARGS=--fix` applies the mechanical fixes, `--github` also checks the open PRs. The procedure is the `docs-sync` skill (`.claude/skills/docs-sync/SKILL.md`) |
| `make session-links` | No session links in tracked files or in commit messages since `origin/main` |
| `make hooks` | Install the pre-commit and commit-msg hooks (ruff, codespell, file hygiene, no session links) |
| `make wiki` | Regenerate the knowledge wiki from `origin/main` as fetched (`git fetch origin main` first; `WIKI_REF=` for another ref), lint it and rebuild its graph |
| `make wiki-check` | Lint the committed wiki and run its generator tests (no files changed) |

`PY` chooses the interpreter that creates the venv, and `VENV` its location.

`make session-links` checks commit messages only when `origin/main` resolves; otherwise it
notes the skip. CI's `no-session-links` job runs `.circleci/check_no_session_links.sh`,
which fails rather than skip when `origin/main` cannot be fetched.

## Knowledge wiki

`knowledge/` is a map over the committed docs and code, with a graph. It does not override
them. Start at `knowledge/_meta/index.md`, or open `knowledge/_meta/graph/graph.html` in a
browser. `make wiki` regenerates the source, entity and concept pages. The synthesis pages
are agent-written drafts until a person reviews them. The rules are
`knowledge/_meta/SCHEMA.md`. Agents treat the wiki as the first place to look, then read
the file it points at.

## Layout

`make layout` checks the tree below against the folders that exist. A line marked
`(project N)` or `(from project N on)` may name a folder that is not created yet. A new
folder needs a line here before it is added. The rule behind the shape is R9 in the master
design; where each kind of file goes is `.claude/rules/file-organization.md`.

```
mailroom-dojo/
├── README.md                  what this is, the quick start, the layout map
├── AGENTS.md                  the long-form manual for agents and contributors
├── CLAUDE.md                  the short rules Claude Code loads every session
├── CHANGELOG.md               releases and unreleased changes, semantic versions (ADR-0024)
├── Makefile                   every dev command (`make help`)
├── pyproject.toml             workspace settings for pytest, ruff, mypy and codespell
├── packages/                  one folder per package; each is installable alone
│   ├── common/                mailroom_common: errors, hashing, strict YAML, JSON Lines, logging
│   ├── dictionaries/          mailroom_dictionaries: versioned vocabularies and the glossary
│   ├── record/                mailroom_record: run record, blob store, verify, replay (project 1)
│   ├── labels/                mailroom_labels: snapshots, schema lineages, generated prompts (project 2)
│   ├── desk/                  mailroom_desk: review queue on the record; API only so far (project 7)
│   ├── dojo/                  mailroom_dojo: scoring, the threshold fit, the judge band (project 3)
│   ├── engine/                mailroom_engine: the policy schema, compiler and mailroom-engine graph (E2); nodes later (project 5)
│   └── launcher/              mailroom_launcher: the mailroom command and its registry (C1); run specs, backends, TUI later (project 6)
│       (each package: pyproject.toml, README.md, src/<module>/, tests/, scripts/)
├── config/                    tuning, versioned and hashed into each run (from project 2 on)
│   ├── clients/<client>/      one client's classes, schemas, scoring profile and label sets
│   │   └── mailroom-dataset/  profile.yaml, scoring.yaml, label-sets.yaml, label-eda.yaml, known-warnings.yaml, hub-revisions.yaml, overlay-import.yaml, profile-extensions.yaml, document-roles.yaml
│   │       ├── extraction-schema/  evidence rules, field contracts, selection, derivation rules, subclass names, the admission log
│   │       │   └── <class>/        core.vN.yaml, families/<family>.vN.yaml, <subclass>.vN.yaml, written by derive_schemas.py
│   │       └── splits/        one folder per split (runbook-v2/ holds the assignments)
│   ├── intake-classifier.yaml the offline intake classifier's settings and the cross-check's floor (issue #79)
│   ├── docs-sync/             claims.json: facts more than one file states, each with its source (scripts/docs_sync.py)
│   ├── commands/              registry.v1.yaml: every mailroom command and its effect class (ADR-0025)
│   ├── backends/              one profile per launch path (OpenRouter, the default; Modal with vLLM; Compose; local) and default.yaml
│   ├── contracts/stages/<lineage>/  what each pipeline stage must hand on (legacy/ for runs imported from the old stack)
│   ├── release/               policy.json: when a release is suggested and which commit types bump what (ADR-0024)
│   ├── review/                review-desk rules (default.yaml) and the reviewer roster (reviewers.yaml)
│   ├── thresholds.yaml        every decision number, with its reason and where it lives
│   ├── thresholds-fitted.yaml cutoffs written by mailroom-dojo fit; not in the tree until a fit is run
│   ├── policies/              one routing policy per file (legacy.yaml, an E2 skeleton) and toggles.yaml, the toggle registry
│   ├── prices/                token price sheets the Dojo's run layer reads (token-prices.vN.yaml) and the evaluated-model roster; the spend gate later
│   └── prompts/<prompt_set>/  prompt sets. core_v1/ is generated from the schemas and contracts
├── labels/                    committed snapshots, one folder each, with a manifest (project 2)
├── docs/
│   ├── specs/                 the master design
│   ├── plans/                 current designs and build plans; README.md says which win
│   │   └── archive/           designs and plans that no longer guide work
│   ├── adr/                   architecture decision records
│   ├── test-strategy-*.md     a package's test strategy, where it has one
│   ├── *-log.md               upkeep logs for the test suite and the file tree
│   ├── glossary.md            generated from mailroom_dictionaries
│   ├── handoff/               notes from one session to the next
│   ├── gold-gate/             one folder per gold gate round
│   ├── label-roadmap/         dated coverage catalogs for the label repair tracker
│   ├── review-feedback/       the self-improvement loop's log of review findings and agent mistakes, and its rounds
│   ├── notebooks/             Jupyter notebooks over the committed data, committed without outputs (label-eda/)
│   └── reports/               gate reports, written by scripts
│       └── labels/            data-quality, coverage, field evidence, label EDA digest and cross-check reports
├── scripts/                   workspace checks: boundaries, no patch layer, this map, session links, dictionaries, stage contracts, promotion path, release suggestion, the review-feedback log, docs sync
├── tests/                     workspace tests, including those checks, the wiki generator, the review-feedback log and docs sync
├── knowledge/                 the wiki and its graph (rules: knowledge/_meta/SCHEMA.md)
│   ├── sources/               one generated page per committed Markdown document
│   ├── entities/              generated pages for packages, config areas and snapshots
│   ├── concepts/              generated pages for requirements, glossary terms and desk tasks
│   ├── synthesis/             agent-written drafts until a person reviews them
│   └── _meta/                 SCHEMA.md, the generated index, the append-only log
│       └── graph/             graph.json, graph.graphml, GRAPH_REPORT.md, graph.html
├── tools/                     governance tests and the wiki tooling
│   ├── governance/            tests for the session-link guard and the agent hooks
│   └── wiki/                  the generator, the lint, the graph, and vendored MIT tools (vendor/)
├── .circleci/                 CI (CircleCI only) and the full session-link guard
├── .claude/                   agent rules, subagents, hooks and the project memory
├── .codeant/                  CodeAnt review rules (review.json). CodeRabbit's settings are .coderabbit.yaml
├── .cursor/                   Cursor Bugbot's review rules (BUGBOT.md)
└── .github/                   PR templates and the contributing guide
```

Names are full words. Nesting goes from general to specific. Tuning stays in `config/` and
`labels/`.

## Package boundaries

Dependencies point one way, so the Dojo can be installed without the engine and the record
can be installed without either. `make boundaries` checks the table in
`scripts/check_boundaries.py`. There are no commit pins between packages and no vendored
copy of one package inside another.

| Package | May import | Notes |
|:---|:---|:---|
| `common` | nothing of ours | Every package except `record` may import it. |
| `dictionaries` | `common` | |
| `record` | nothing of ours | Adopting `common` is a planned follow-up. |
| `labels` | `common`, `dictionaries`, `record` | |
| `desk` | `common`, `dictionaries`, `record`, `labels` | |
| `dojo` | `common`, `dictionaries`, `record`, `labels` | The Dojo never imports the engine or the desk. |
| `engine` | `common`, `dictionaries`, `record` | It reads policies, the threshold registry and client profiles from `config/`. |
| `launcher` | all of them | The only package that composes the others. |

## Commits

Commit messages follow `.gitmessage`. Enable it once per clone:

```bash
git config commit.template .gitmessage
```

Pull requests use the templates in `.github/`. The short guide is `.github/CONTRIBUTING.md`.
