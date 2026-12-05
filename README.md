# mailroom-dojo

The workspace for the lean Mailroom rewrite: installable packages built around one
append-only, hash-chained run record. Every package lives under `packages/`:
`packages/record/` (`mailroom_record`: the run record and its blob store),
`packages/labels/` (`mailroom_labels`: label snapshots, precedence, the quality gate and
coverage), `packages/desk/` (`mailroom_desk`: the human review desk), and the shared
libraries `packages/common/` and `packages/dictionaries/`.

The engine and launcher write records; the Dojo only reads them and is the one place a
run is scored. One-way dependencies keep the Dojo installable alone and stop the old
multi-repo dependency mess from growing back: no commit pins between packages, no vendored
copies, one version, one CI (`AGENTS.md`, section 3).

The design (the master plan) is `docs/specs/2026-11-18-lean-rewrite-design.md`. Each
project has a dated build plan in `docs/plans/`. `docs/plans/README.md` says which design is
current and what a later design overrides; read it before any design or plan.

## Quick start

You need Python 3.11 or later. CI tests 3.11, 3.12 and 3.13.

```bash
make install   # create .venv with every package and the dev tools
make test      # run every package's tests and the workspace tests
```

If `python3` is older than 3.11, name a newer interpreter: `make install PY=python3.12`.

To work on one package, install only that package and the packages it needs. For
labels (it needs the record):

```bash
python3 -m venv .venv && .venv/bin/pip install -e "packages/record[dev,analysis]" -e "packages/labels[dev]"
.venv/bin/python -m pytest packages/record/tests packages/labels/tests -q
```

With an older `python3`, name a newer interpreter here too, for example
`python3.12 -m venv .venv`. Each package README gives its own install command, and most
also give a test command.

## Packages

| Package | Module | What it is | Read more |
|:---|:---|:---|:---|
| `common` | `mailroom_common` | Shared foundation: errors, hashing, IO, config, logging | [`packages/common/README.md`](packages/common/README.md) |
| `dictionaries` | `mailroom_dictionaries` | Versioned vocabularies and the glossary | [`packages/dictionaries/README.md`](packages/dictionaries/README.md) |
| `record` | `mailroom_record` | Run record, blob store, index, verify, replay | [`packages/record/README.md`](packages/record/README.md) |
| `labels` | `mailroom_labels` | Label snapshots, precedence, the quality gate and coverage | [`packages/labels/README.md`](packages/labels/README.md) |
| `desk` | `mailroom_desk` | The human review desk: review rules, queue and audit, event-sourced on the record | [`packages/desk/README.md`](packages/desk/README.md) |
| `dojo` | `mailroom_dojo` | Scoring core: the scoring profile, field-type scorers, classification metrics | [`packages/dojo/README.md`](packages/dojo/README.md) |
| `engine` | `mailroom_engine` | The engine: a graph compiled from one policy file (step E1: the scaffold) | [`packages/engine/README.md`](packages/engine/README.md) |

A later project adds `launcher` (see the layout map below).

## Development

The `Makefile` is the one entry point, used the same way locally and in CI. `make help`
lists every target.

| Command | What it does |
|:---|:---|
| `make install` | Create `.venv` with every package (dependency order, dev extras) and the dev tools |
| `make test` | Run every package's tests and the workspace tests |
| `make test-fast` | The same tests with `pytest -x -q -n auto`: stop at the first failure, run in parallel |
| `make check` | Every gate, in CI order: lint, typecheck, spell, boundaries, no-patch-layer, layout, prompts, session-links, test. CircleCI calls no `make` target for `no-patch-layer`, but its `test` job runs the same scan through `tests/test_no_patch_layer.py` |
| `make prompts` | The generated specialist prompt sets against their schemas and contracts (CI checks the same through the test suite) |
| `make lint` | `ruff check` and `ruff format --check` (no changes made) |
| `make format` | Apply ruff's safe fixes and formatting |
| `make typecheck` | `mypy --strict` over `common`, `dictionaries`, `engine`, `scripts/` and `tests/` (`[tool.mypy]` in `pyproject.toml`) |
| `make spell` | `codespell` over the tracked text (config in `pyproject.toml`) |
| `make boundaries` | The one-way dependency rule between packages |
| `make no-patch-layer` | No runtime monkeypatching and no hotfix or patch modules in any package's `src/` (ADR-0014); in CI, the `test` job runs the same scan through `tests/test_no_patch_layer.py` |
| `make layout` | This README's layout map against the real folders |
| `make release-check` | The changes since the last release tag, the suggested next version once a threshold in `config/release/policy.json` is met, and any squash-merged PR `CHANGELOG.md` misses; merge commits (promotions, back-merges) are not counted or checked, since the squash commits they carry are (ADR-0024) |
| `make session-links` | No session links in tracked files or in commit messages since `origin/main` |
| `make hooks` | Install the pre-commit and commit-msg hooks (ruff, codespell, file hygiene, no session links) |
| `make wiki` | Regenerate the knowledge wiki from `origin/main` as fetched (`git fetch origin main` first; `WIKI_REF=` for another ref), lint it and rebuild its graph |
| `make wiki-check` | Lint the committed wiki and run its generator tests (no files changed) |

Two variables change where the venv comes from: `PY` chooses the interpreter that creates
it, and `VENV` its location.

`make session-links` checks commit messages only when `origin/main` resolves; otherwise it
notes the skip. CI's `no-session-links` job runs the full guard,
`.circleci/check_no_session_links.sh`, which fails rather than skip when `origin/main`
cannot be fetched.

## Knowledge wiki

`knowledge/` is an LLM-maintained wiki of the repository with a knowledge graph. It reads
the committed docs and code and never edits them. Start at `knowledge/_meta/index.md` (the
catalog) or the overview `knowledge/synthesis/syn-workspace-overview.md`; open
`knowledge/_meta/graph/graph.html` in a browser for the interactive graph. The rules and
the ingest, query and lint workflows are in `knowledge/_meta/SCHEMA.md`, the history in
`knowledge/_meta/log.md`. The source, entity and concept pages are generated
(`make wiki`); the synthesis pages are agent-written drafts that a person has not
reviewed. The tooling is in `tools/wiki/`.

Agents use the wiki as their first resource reference. Two synthesis pages carry what `main`
does not show yet: `knowledge/synthesis/syn-work-in-progress.md` (open pull requests and
unmerged branches) and `knowledge/synthesis/syn-core-extraction-schemas.md` (where each
extraction schema version lives). `.claude/rules/wiki-upkeep.md` sets the regular check and
the repairs that keep the wiki current.

## Layout

```
mailroom-dojo/
├── README.md                  what this is, the quick start, the layout map
├── AGENTS.md                  the long-form manual for agents and contributors
├── CLAUDE.md                  the short rules Claude Code loads every session
├── CHANGELOG.md               every release and the unreleased changes, semantic versions (ADR-0024)
├── Makefile                   every dev command: install, test, lint, typecheck, check (`make help`)
├── pyproject.toml             workspace settings for pytest, ruff, mypy and codespell
├── packages/                  one folder per package; each is installable alone
│   ├── common/                mailroom_common: shared foundation (errors, hashing, IO, config, logging)
│   ├── dictionaries/          mailroom_dictionaries: versioned vocabularies and the glossary
│   ├── record/                mailroom_record: run record, blob store, index, verify, replay (project 1)
│   ├── labels/                mailroom_labels: label snapshots and coverage (project 2)
│   ├── desk/                  mailroom_desk: the human review desk, a node plus queue, CLI and API (project 7)
│   ├── dojo/                  mailroom_dojo: scoring, comparison, reports (project 3)
│   ├── engine/                mailroom_engine: agents, handoffs, policies, API (project 5)
│   └── launcher/              mailroom_launcher: run specs, backends, CLI, TUI, floor (project 6)
│       (each package: pyproject.toml, README.md, src/<module>/, tests/, scripts/)
├── config/                    everything tuned without code (from project 2 on)
│   ├── clients/<client>/      a client profile: document classes, schemas, thresholds, label snapshot
│   │   └── mailroom-dataset/  profile.yaml (from build_profile.py and profile-extensions.yaml), known-warnings.yaml, hub-revisions.yaml, label-sets.yaml (named snapshot sets), overlay-import.yaml (evidence excerpt cap of the overlay importers), scoring.yaml (the Dojo's scoring profile), label-eda.yaml (the label EDA settings and family hypotheses)
│   │       ├── extraction-schema/  evidence-rules.yaml (the provisional evidence rules a schema field must pass), contracts.yaml (the field contracts the labeler and reviewer prompts are generated from), schema-selection.yaml (the proposed fields with reasons), derivation-rules.yaml (the provisional family and subclass derivation limits and the calibration grid), subclass-names.yaml (the schema name of each dataset subclass name), admission-log.jsonl (the hash-chained log of every lineage version)
│   │       │   └── <class>/        core.v<N>.yaml, families/<family>.v<N>.yaml and <subclass>.v<N>.yaml: the schema lineages, written by derive_schemas.py, never by hand
│   │       └── splits/        split assignments, one folder per split (runbook-v2/: assignments.jsonl, heldout-retired.ids and the manifest, from import-splits)
│   ├── contracts/stages/<lineage>/  stage contracts: v<N>.yaml rules for what each pipeline stage must hand on, checked by mailroom_common.contracts (legacy/ for runs imported from the old stack)
│   ├── release/               policy.json: when scripts/suggest_release.py suggests a release, and which commit types bump what (ADR-0024)
│   ├── review/                review-desk rules (default.yaml) and the reviewer roster (reviewers.yaml)
│   ├── thresholds.yaml        the threshold registry: every decision number held in config but the exempt ones, with its reason and source (threshold method)
│   ├── thresholds-fitted.yaml the fitted cutoffs, their out-of-fold rates and input hashes (written by `mailroom-dojo fit`; not yet produced)
│   ├── policies/              routing policies (one file each; its hash is stored on every run)
│   ├── prices/                the price sheet, read by the Dojo's cost layers and the launcher's spend gate; Dojo D5 creates it (project 3)
│   └── prompts/<prompt_set>/  prompt sets; variants are overlays on the default set (README.md: core_v1/, the specialist prompts generated from the schema lineages and contracts)
├── labels/                    README.md, and one committed label snapshot per <snapshot>/ with its manifest (project 2)
├── docs/
│   ├── specs/                 the design (the master plan)
│   ├── plans/                 designs and build plans, dated; README.md says which are current
│   │   └── archive/           designs and plans that no longer guide work (built or taken over), kept as history
│   ├── adr/                   architecture decision records
│   ├── test-strategy-*.md     a package's test strategy, where it has one
│   ├── *-log.md               upkeep logs: test-suite-log.md (suite reviews), file-organization-log.md (tidy reviews)
│   ├── glossary.md            the glossary, generated from mailroom_dictionaries
│   ├── handoff/               dated notes handing a chunk of work to the next session
│   ├── gold-gate/             one dated folder per gold gate round: its cell packet, reviewer prompt and build script, with a README
│   ├── label-roadmap/         dated label coverage catalogs behind the label repair and revision roadmap issue
│   ├── review-feedback/       the self-improvement loop's data: review-bot findings and agent mistakes over time, and the review rounds
│   ├── notebooks/             Jupyter notebooks over the committed data, committed without outputs; README.md: the environment and how to run them (label-eda/: label EDA and label review)
│   └── reports/               gate reports, written by scripts
│       └── labels/            label data-quality, coverage, field evidence, label EDA digest and sandbox cross-check reports
├── scripts/                   workspace checks: dependency boundaries, no patch layer, this layout map, session links, dictionary sources, stage contracts, promotion path, release suggestion, the review-feedback log
├── tests/                     workspace-level tests (the dependency rule, hashing parity, the checks in scripts/, the knowledge-wiki generator, the review-feedback log)
├── knowledge/                 the LLM-maintained wiki and its knowledge graph (rules: `knowledge/_meta/SCHEMA.md`)
│   ├── sources/               one generated page per committed Markdown document
│   ├── entities/              generated pages: packages, config areas, label snapshots
│   ├── concepts/              generated pages: requirements R1 to R10, glossary terms, desk tasks
│   ├── synthesis/             overview and analysis pages written by an agent (drafts until a person reviews them)
│   └── _meta/                 SCHEMA.md (the rules), index.md (generated catalog), log.md (append-only history)
│       └── graph/             the knowledge graph: graph.json, graph.graphml, GRAPH_REPORT.md, graph.html (generated)
├── tools/                     governance tests and the knowledge-wiki tooling
│   ├── governance/            the session-link guard and agent-hook tests
│   └── wiki/                  the wiki generator, the lint and graph runner, vendored MIT tools (`vendor/`)
├── .circleci/                 CI (CircleCI only) and the full session-link guard script
├── .claude/                   agent rules, subagents, hooks, settings and the project memory
├── .codeant/                  CodeAnt review rules (`review.json`); CodeRabbit's settings are `.coderabbit.yaml` at the root
├── .cursor/                   Cursor Bugbot's review rules (`BUGBOT.md`)
└── .github/                   PR templates and the contributing guide
```

`scripts/check_layout.py` (`make layout`) checks this map against the real folders.
Folders of projects not built yet (the `launcher` package and
`config/policies/`) do not exist yet. The requirements behind this layout
are R9 in `docs/specs/2026-11-18-lean-rewrite-design.md`.

Layout rules:

- A new folder needs a line in this map.
- Names say what a thing is, in full words.
- Nesting goes from general to specific.
- Tuning lives in `config/` and `labels/`, never in code.
- A newcomer finds any file from this map and the folder READMEs; where each kind of file
  goes, how to name and move it, and the regular tidy review are in
  `.claude/rules/file-organization.md`.

## Package boundaries

Dependencies point one way. A test enforces the rule (`tests/test_workspace_boundaries.py`),
and `make boundaries` runs the same check. The table of what may import what is in
`scripts/check_boundaries.py`.

| Package | May import | Notes |
|:---|:---|:---|
| `common` | nothing of ours | Every package except `record` (for now) may import it. |
| `dictionaries` | `common` | |
| `record` | nothing of ours | Adopting `common` is a planned follow-up. |
| `labels` | `common`, `dictionaries`, `record` | |
| `desk` | `common`, `dictionaries`, `record`, `labels` | |
| `dojo` | `common`, `dictionaries`, `record`, `labels` | The Dojo never imports the `engine` or the `desk`. |
| `engine` | `common`, `dictionaries`, `record` | Also reads client profiles from `config/`. |
| `launcher` | all of them | |

## Commits

Commit messages follow `.gitmessage`. Enable it once per clone:

```bash
git config commit.template .gitmessage
```
