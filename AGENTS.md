# AGENTS.md: mailroom-dojo manual

The long-form manual for any agent tool (Claude Code, Cursor, Codex, OpenCode and others)
working in this repository. `CLAUDE.md` is the short version that Claude Code loads every
session; the binding rules are in `.claude/rules/`. Read the section you need, when you
need it.

## Contents

1. Start here
2. Repository layout
3. Package boundaries
4. Configuration, not code
5. Prompts, models and traces
6. Testing
7. Commits
8. Pull requests and merging
9. Review tiers
10. Evidence
11. Hosted, paid and real-model work
12. Continuous integration
13. Cross-repo rules
14. Governance files
15. Resources and references

## 1. Start here

1. Read `CLAUDE.md` and every file in `.claude/rules/`. Tools other than Claude Code
   do not load them automatically; they bind you all the same.
2. Orient with the knowledge wiki, the repository's resource reference: start at
   `knowledge/_meta/index.md` or the synthesis page for your area, and read
   `knowledge/synthesis/syn-work-in-progress.md` for open pull requests and unmerged
   branches. Run its regular check before a task that will open a PR
   (`.claude/rules/wiki-upkeep.md`).
3. Read the roadmap tracker for your area, issue #21 (core extraction schemas), #25
   (label repair), #52 (scoring refactor) or #37 (MCP gateway), and its "Live work: in progress, do not start" table. Never start a
   step listed there; claim yours, and record it with its evidence when it ships
   (`.claude/rules/roadmap-trackers.md`).
4. Read the design, `docs/specs/2026-11-18-lean-rewrite-design.md` (the master plan),
   especially "Requirements added 2026-11-18" (R1 to R10), "Constraints" and "Build order
   and proof gates". Then read `docs/plans/README.md` (which design is current, and what a
   later design overrides; decision records are in `docs/adr/`) and the plan for the project
   you are working on in `docs/plans/` and its test strategy (`docs/test-strategy-<package>.md`).
5. Check the actual state before trusting any doc: `git status --short`,
   `git log --oneline -5`, and the files you are about to change. If a doc and the code
   disagree, the code is the fact; fix the doc in the same PR or report it.

## 2. Repository layout

The layout map lives in `README.md` and in the design (R9). In short:

| Path | What lives there |
|:---|:---|
| `packages/<name>/` | One installable package each: `record` (project 1), `labels` (2), `dojo` (3), `engine` (5), `launcher` (6). Each has `pyproject.toml`, `README.md`, `src/<module>/`, `tests/`, `scripts/`. |
| `config/` | Everything tuned without code: client profiles, routing policies, prompt sets (from project 2 on). |
| `labels/<snapshot>/` | Committed, versioned label snapshots with manifests (project 2). |
| `docs/` | `specs/` (the design), `plans/` (one per project), `adr/`, `handoff/`, `test-strategy-*.md`, `glossary.md`, the upkeep logs (`*-log.md`), `reports/` (written by scripts). |
| `.circleci/` | CI (CircleCI only) and the session-link guard. |
| `.claude/`, `.github/`, `tools/governance/` | Agent rules and hooks, PR templates, and the governance tests (section 14). |
| `knowledge/`, `tools/wiki/` | The knowledge wiki and its graph, and the tooling that builds them (below). |

Rules from R9: names say what a thing is, in full words; nesting goes from general to
specific; **a new folder needs a line in the map**. Folders for later projects do not
exist yet; do not create empty ones.

**Keep the tree tidy** (`.claude/rules/file-organization.md`, binding). A newcomer should
reach any file from the layout map and folder READMEs alone, and a regular should guess
where it is. The rule has a table of where each kind of file goes: code in packages,
tuning in `config/`, scratch outside the repository. It also covers grouping by purpose
and one concept per module, with size signals for splitting. Names are full words, with
no `utils` or `_v2` copies. A folder whose contents its map line does not explain gets
a README. Moves are their own commits, with every reference updated. A regular tidy
review appends to `docs/file-organization-log.md`.

**Knowledge wiki.** `knowledge/` is an LLM-maintained wiki of this repository and its
knowledge graph: a quick way to find which doc, package, requirement or term relates to
which. Read `knowledge/_meta/SCHEMA.md` before you change anything there; start reading
at `knowledge/_meta/index.md` or query the graph with
`.venv/bin/python tools/wiki/wiki.py graph neighbors <slug>`. The wiki is a map, not a
source of truth: the docs and code it points to win, and the synthesis pages
(`knowledge/synthesis/`) are agent-written drafts until a person reviews them. Regenerate
with `git fetch origin main` then `make wiki` (which never fetches) after docs change on
`main`, and append a log entry; never hand-edit the generated pages or the graph exports.
No gate fails when the wiki is older than the docs; instead `.claude/rules/wiki-upkeep.md`
sets a regular check (the last ingest against `origin/main`, `make wiki-check`, the
work-in-progress page against the open PRs) and says which page each event updates: a PR
opened, merged or closed, a schema version finished, a cited doc moved. The details are
in `knowledge/_meta/SCHEMA.md`, "Keeping the wiki current".

## 3. Package boundaries

Dependencies point one way, and a test in each package enforces it:

- `record` imports nothing of ours.
- `labels` imports `record`.
- `desk` imports `record` and `labels`.
- `dojo` imports `common`, `record` and `labels`, and **never** imports `engine` or `desk`.
- `engine` imports `record` and reads client profiles from `config/`.
- `launcher` may import all of them; it is the only package that composes the others.

The record package's boundary test parses every module with `ast` and fails on an import
of a sibling package (`packages/record/tests/test_boundaries.py`). A
new package copies that test with its own forbidden list. The engine and launcher write
records; the Dojo only reads records and label files. That is what keeps the Dojo
installable alone and stops the old multi-repo dependency mess from growing back: no
commit pins between packages, no vendored copies, one version, one CI.

The record is domain-free (R4): it stores node names, class labels, decision payloads and
blob roles as data. No document class, node or client is hard-coded in it.

### Adding a package

1. Check the design names it and the project's plan exists. A package that is not in the
   map needs the owner's agreement and a map line first.
2. Create `packages/<name>/` with `pyproject.toml` (Python 3.11 or later, a small core
   dependency list, heavy or numerical dependencies behind an optional extra (the Dojo's
   scipy and numpy are core, by owner decision of 2026-11-19), a `dev`
   extra with `pytest`, `pytest-xdist` and `hypothesis`), `README.md` (purpose, install,
   test command), `src/mailroom_<name>/`, `tests/` and `scripts/`.
3. Add its boundary test, its test strategy (`docs/test-strategy-<name>.md`) and its line
   in the README map.
4. Add its suite to the CircleCI `test` job in the same PR.

## 4. Configuration, not code

Tuning is configuration and data, versioned in this repository and hashed into each run
(R4, R9, R10). A goal change is a config change and a measured run, never a code fork.
These directories arrive with project 2 and later; the shapes below are what the design
fixes, and the exact file formats are the builders' call in each plan.

### Decision numbers: the threshold registry and the fit

Every number the workspace decides with is registered once in `config/thresholds.yaml`
(`mailroom_common.thresholds`), with a reason and, until the owner chooses it after a
baseline, `provisional: true`. The exceptions are those the threshold method plan records
(task 1, as built): the date credits, the near-date window and the money tolerance are still
held in code (`mailroom_dojo/field_scoring/scalar_scorers.py`, a follow-up), and the review
policy's per-cause SLA hours stay exempt (an open question). A number another config file holds stays there and the
registry points at it (`source`, `key`); a test fails on an unregistered numeric leaf of a
tuned config file. Cutoffs are never set by hand: `mailroom-dojo fit` reads calibration gold and
ground-truth rows (owner ruling Q3) and, for each `fitted` entry the rows hold, checks that the
score ranks anything at all, then writes the cutoff that minimises expected cost on all of a
class's scorable rows (every class's, for a pooled class). The rates it reports come from
cutoffs fitted out of fold (a `no_signal` or `review_all` class reports the rates of reviewing
everything); an entry the rows hold nothing for is listed under `unfitted`, with no cutoff. It
writes `config/thresholds-fitted.yaml` with the hash of every input; `mailroom-dojo fit
--check` names a stale input. Never edit the fitted file by hand
(`packages/dojo/README.md`, "The threshold fit").

### Adding a document type

The client has many more document types than the dataset covers, so this must stay cheap. A new
type is added by a client profile entry and plug-ins only:

1. A class registry entry in `config/clients/<client>/`: the sorter label, its
   description, subclasses and thresholds.
2. An extraction schema for the class, versioned, with field types the Dojo scores by
   type.
3. A specialist prompt in a prompt set, or a reuse of the generic specialist with the
   schema.
4. A scorer configuration for the Dojo.

No edit to the engine, the Dojo's core or the record. Each project plan includes a test
that adds a synthetic document type this way end to end; keep it passing.

### Adding a prompt set or a variant

- Prompt sets live in `config/prompts/<prompt_set>/`. The default is the repository's
  production set in the `deploy_v1` lineage.
- A variant is an overlay on a set that changes one agent's prompt, so two experiment arms
  differ in exactly one prompt. The run records the set, the overlays and each prompt's id
  and hash.
- Each prompt names every field of its schema and every allowed value of its closed
  vocabularies; the engine's tests check this before any paid run. Keep the plain-text
  request for JSON output: some models reject a JSON-mode request without it.
- A variant becomes the default only after it holds its gain on at least two worker models
  from different providers, measured by the Dojo.

### Adding a policy or an experiment arm

A routing policy is one file in `config/policies/`: nodes, edges and their conditions,
decision-slot settings with caps, retry budgets. Thresholds and budgets are named by their id
in `config/thresholds.yaml`, never written as numbers, and every switch is declared in
`config/policies/toggles.yaml` with an owner, a test and an expiry (`config/policies/README.md`;
check one with `mailroom-engine check --policy <name>`). Its hash will be stored on every run
(with the run header writer, a later engine step). `legacy` will reproduce today's routing
exactly at step E7; today it is a topology skeleton. An experiment arm is a named policy plus
config; the eight decision slots are off by default and switched on per policy or run spec
(R10). A policy cannot change schemas or prompts.

## 5. Prompts, models and traces

- Agents default to the repository's own prompt set. They never default to a prompt held
  only in a hosted service, and a trace service never supplies prompts.
- Every model call records the id and hash of the prompt that actually ran.
- No agent, prompt or policy names a provider or a model. The agent-to-model map lives in
  the run spec and the client profile. A launch path (HTTP API, Docker Compose, Modal with
  vLLM, OpenRouter, local Ollama or vLLM) is a backend adapter and never changes the graph.
- Models are reached through one client function keyed by agent name. Documents are never
  truncated; long inputs use sliding windows.
- The engine works with no trace sink. Trace sinks (Langfuse, OpenTelemetry) are optional
  exporters fed from record events, and nothing reads them back.
- Text returned by a model or a plug-in is untrusted. Handoffs carry typed fields; logs,
  events and reports carry our own tokens, never a model's free text or document text.

## 6. Testing

The bar is R8: tests exercise real behaviour and detect every error state, never only
one-off unit tests. The full matrix for the record is `docs/test-strategy-record.md`;
each later package writes its own.

- **Real behaviour.** Real files, real killed processes, real concurrent threads and
  processes. Inject disk-full, short-write, zero-byte-write and fsync errors; feed corrupt
  and truncated files, forked chains and tampering. Assert the exact error or problem
  reported, never a silent pass.
- **Property and stateful tests** with `hypothesis` check invariants over random operation
  sequences. The record's suite registers two profiles: `record` (the default, fast enough
  for every run) and `thorough` (`HYPOTHESIS_PROFILE=thorough`, ten times the examples,
  for a soak).
- **Positive controls.** Every leak scan and tamper test also proves it can see the thing
  it looks for, so it cannot pass by seeing nothing. Leak tests plant a sentinel string in
  synthetic documents and search every export for it.
- **Show a test can fail.** For each new test, break the code on purpose once (a mutation
  or an injected fault), watch the test go red, and restore. Put that in the PR evidence.
- **Any order, any worker.** Tests must pass in any order and under `pytest-xdist`
  (`-n auto`). CI currently runs the suites serially; the wiring follow-up (section 12)
  adds `-n auto`. Use `tmp_path` or other per-test locations, never a fixed path under
  `/tmp` or any shared folder. Keep parametrized ids deterministic: under xdist every
  worker collects the whole suite and a mismatch aborts the run.
- **The order-leak lesson.** A test that patches a dependency the code bound at import time
  (`from x import f`, a module-level client or a cached config) works alone and fails, or
  silently passes, depending on which test ran first. Resolve dependencies at call time,
  patch the name where it is looked up, and never leave global state behind.
- **No real model call** in any test, and no network. Labels and stored runs are read from
  committed snapshots or local fixtures.
- Do not write tests that only inspect source strings, assert a mock was called without
  checking its inputs, or copy the implementation's branching.
- **Every test earns its place** (`.claude/rules/test-suite-upkeep.md`): it names the
  behaviour or regression it guards, a mutation turns it red, and no other test already
  fails on that mutation. Near-duplicates become one parametrize table or one property.
  A regular per-package review checks speed, effectiveness and bloat and appends to
  `docs/test-suite-log.md`.
- Stage gates run end to end on the stored runs through a script; the script writes the
  report.
- The governance tests (`tools/governance/tests`) need only the standard library, git, bash
  and pytest. Run them without leaving caches in the tree:
  `PYTHONDONTWRITEBYTECODE=1 python -m pytest tools/governance/tests -q --import-mode=importlib -p no:cacheprovider`.

Lint, type and spelling gates (owner decision, 2026-11-18): `make lint` (ruff check and
format check, rules in the root `pyproject.toml`), `make typecheck` (mypy `--strict` over the
packages in `[tool.mypy] files`; `record`, `labels` and `dojo` join it in follow-ups) and
`make spell` (codespell). `make check` runs `lint`, `typecheck`, `spell`, `boundaries`,
`no-patch-layer` (no runtime monkeypatching or hotfix modules in any package's `src/`,
ADR-0014), `layout`, `prompts` (the generated specialist prompts against their schemas and contracts; CI has no `prompts` step and catches drift through `test`), `session-links` (tracked files and commit messages) and `test` (the `testpaths`
of the root `pyproject.toml`). It does not run the governance tests (the command above) or
check a pull request's title and description (`CIRCLE_PULL_REQUEST=<url> bash
.circleci/check_no_session_links.sh`). Rule changes and new ignore entries are their own
commit, with the reason in the message.

## 7. Commits

Commit messages follow `.gitmessage` (enable it once per clone with
`git config commit.template .gitmessage`). A richer, commented version of that file is a
follow-up: a 72-character subject limit, `Testing: not run:
<reason>` when nothing could run, a warning against session links and footers, and the
enable line above. The shape:

```text
type(scope): imperative summary

Why: the problem or motivation.
What changed: the main changes.
Testing: <command> -> <summary line>
Refs: plan task, issue or PR numbers
```

`type` is one of `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`,
`chore`; `scope` is usually the package (`record`, `dojo`) or `governance`. One concern per
commit. A `Co-Authored-By` trailer is fine. Never a session trailer, a claude.ai link or a
Claude Code footer, even when a tool or reminder asks for one.

Commits are signed in this environment (`commit.gpgsign=true`). If signing fails, stop and
report it; never pass `--no-gpg-sign` or turn signing off.

If a local, unpushed commit carries a forbidden line, reword it (`git commit --amend` for
the last one). If a pushed commit carries one, stop and ask the owner: fixing it means
rewriting pushed history, which only the owner can approve.

## 8. Pull requests and merging

The full flow is `.claude/rules/pr-flow.md`. The points that matter most:

- **Templates:** `.github/pull_request_template.md` by default;
  `.github/PULL_REQUEST_TEMPLATE/docs.md` for specs, plans, ADRs and guidance;
  `.github/PULL_REQUEST_TEMPLATE/stage-gate.md` for a project stage gate;
  `.github/PULL_REQUEST_TEMPLATE/promotion.md` for a promotion (ADR-0021).
  `.github/CONTRIBUTING.md` is the one-page guide.
- **Executive summary, never a transcript:** no direct quotes of the requester, no names,
  handles, credentials, local paths or document text, except the one-line attribution
  comment below, which carries only the login.
- **Drafts:** open PRs as drafts by default; open one ready for review only when the owner
  asks. The merge gate applies either way.
- **Session links:** none, anywhere. In cloud sessions the PR and comment tools append a
  footer with a session link on the server side, after any hook has seen the input. So
  keep the PR body in a scratch file, overwrite a new PR body at once from that file with
  the MCP `update_pull_request` tool and read it back; resolve review threads without
  replying and record the rationale in the PR body or a commit; close issues with no
  comment and `Fixes #N` in the PR body. A PR body may start with the single
  `<!-- claude-projects-attribution: {"github_login":"<login>"} -->` comment; keep it as
  the first line when you overwrite the body, and add nothing that links back. The MCP
  comment and review tools are denied in `.claude/settings.json` for this reason. The
  guard skips one exact line, the footer those tools append, in a PR description
  (ADR-0021, the owner's ruling of 2026-12-04); never write it, or any other footer, yourself.
- **Base branch and promotion (ADR-0021):** before the cutover, PRs target `main`. After it
  (`git ls-remote origin refs/heads/develop` prints that ref), feature, fix and docs PRs target
  `develop`; `develop` is promoted to `staging`, and `staging` to `main`, by promotion PRs
  (`.github/PULL_REQUEST_TEMPLATE/promotion.md`) with the whole gate re-run on the merged
  result; a hotfix goes to `main` only with the owner's `hotfix` label and is merged back.
  The steps are in `.claude/rules/promotion-flow.md`.
- **Changelog and versions (ADR-0024):** every PR adds one line under `## [Unreleased]`
  in `CHANGELOG.md` (Keep a Changelog groups, area in bold, the PR link). Releases are
  semantic versions tagged `vX.Y.Z`; `make release-check` suggests when one is due and
  which bump, and lists merged PRs the changelog misses. Release steps:
  `.claude/rules/promotion-flow.md`.
- **Review bots** may re-wrap the description under their own heading and append a
  section inviting bot commands. Overwrite from your scratch file again before merging,
  and never reply to a bot by comment.
- **Merge gate:** every CircleCI job that reports (`test`, `lint`, `no-session-links`,
  `promotion-path`) green on the verified head, re-run after the last body, base or label change, every
  review thread handled, the PR's one independent Opus review with its fixes verified on
  the final head, a clean final sweep for session links, and the owner's go-ahead (unless the owner has durably said otherwise). Until CircleCI reports a commit status or check run on the PR's head (section 12), gate item 1 is replaced by the local runs of the governance suite and the guard script, with their exit codes quoted in the PR, and the owner's go-ahead must name this exception. (Section 12.)
- **Squash-merge** with a hand-written title (`type(scope): summary (#N)`) and body (what,
  why, `Fixes #N`, optional `Co-Authored-By`), pinned to the verified head sha: pass
  `commit_title` and `commit_message` explicitly, so neither GitHub's default nor the PR
  body becomes the squash message. End `commit_title` with `(#N)` yourself: GitHub adds
  no suffix when a title is given. Squash every feature PR. Promotion PRs and hotfix
  back-merges use a merge commit with a hand-written message (ADR-0021); for any other
  merge commit, ask the owner first.
- **Never force-push** or rewrite pushed history. Deleting a PR's branch or emptying it
  closes the PR, and a closed PR whose head was force-pushed has not been reopenable here;
  open a replacement instead.
- **Stacked PRs.** The cloud tooling has refused an API merge of a PR whose base is
  another open branch, so stack only when you must. After the base PR is squash-merged,
  the stacked PR still carries the base's commits: retarget it to `main` with
  `update_pull_request` (`base`) before the base branch is deleted, merge `origin/main`
  into it (no rebase, no force-push), re-run the gates, then squash-merge it.
- **Stage-gate decisions.** When a stage gate needs the owner's decision, put a "Decision
  needed" section in the PR body (the question, the options, the one you recommend and
  why), ask once with one decision card or message, and do not merge or start the next
  project until the owner answers.

## 9. Review tiers

`.claude/rules/orchestration.md` is binding. In short:

| Work | Model and effort |
|:---|:---|
| Basic fetches, searches, running commands, simple mechanical edits | Haiku (`runner`) |
| An excellently scoped, well-bounded task | Sonnet, effort high (`scoped-worker`) |
| Design, multi-file implementation, debugging, CI root-causing | Opus, effort medium or higher (`implementer`) |
| Every review (the one pre-PR review, or the optional adversarial review) | Opus, effort high |

Always pass model and effort explicitly. Each PR gets one review: before the first push,
a fresh `pre-pr-reviewer` reviews the final diff and the draft PR description in a single
pass through its checklist, covering all three lenses (does it solve the problem, what
breaks, try to break it). That review also counts as the Opus review of anything Sonnet
or Haiku produced. The orchestrator verifies the fixes (a red-then-green test for each
BLOCKING or MAJOR code finding, the probe re-run for a docs finding, gates re-run on the final commit) rather than sending them back
for review. A second review only when the fixes changed the design or added more than
about 150 lines; never more than two per PR, then escalate to the owner. The
`adversarial-reviewer` is optional: only when the owner asks, or for a record schema,
security or governance-guard change, where it replaces the pre-PR review. No review of an
unchanged commit and no review loops. Reviewers are read-only. Subagents never push,
open PRs, comment, publish, merge or spend money. Each PR's Review log names the tier and
effort of every review.

Pass model and effort on every call. If the Agent tool takes no per-call effort, use the
project agents (`implementer`, `scoped-worker`, `runner`, the reviewers), whose
frontmatter sets it. Output of `scoped-worker` or `runner` always gets an Opus review (the PR's one review).

Mind usage: no wide fan-outs, no double passes, no idle polling. Chunk big work into fresh
threads. A thread finishes its chunk, writes a hand-off and stops. The hand-off goes in a
"Hand-off" section of the PR body or in a note in the project files, never in a comment,
and carries the branch, the head sha, the state (what is done, what is open), what is
verified and how, and the next plan. No links of any kind in it.

## 10. Evidence

`.claude/rules/evidence-contract.md` is binding. Evidence is output (command, exit code,
summary line, commit sha) from the final commit on a clean tree. Prove the original
problem is solved, say what was not verified, re-verify subagent claims, and never
fabricate or tidy output. Captures contain only synthetic or sample data.

## 11. Hosted, paid and real-model work

Ask the owner first, every time, unless the owner has durably said otherwise. This covers:

- any real model call, and anything with a `--real` or `--live` flag;
- paid runs on OpenRouter or Modal (`modal deploy`, `modal run`), GPU time, deploys;
- writes to hosted services: Langfuse, Hugging Face uploads, dataset or prompt syncs;
- pushes, PRs, merges, tags, releases and any external post.

How to ask: state what will run, on which backend and models, how many documents, the
expected cost with its basis, the wall-time and cost caps, and what it proves. A paid run
goes through the spend gate the launcher will provide: preflight, then a start signed with
a person's own initials, with `max_wall_seconds` and a cost cap on every paid run. Never
invent initials. Until the launcher exists, the owner starts paid runs on the older repos.

Secrets live only in environment variables. Never write them to files, logs, PRs or
screenshots; never read or edit `.env` files (only `.env.example` may be tracked).

## 12. Continuous integration

CircleCI is the only CI. GitHub Actions are not used: they cannot run on the owner's
account. `.circleci/config.yml` is on `main` (since #2). Its `checks` workflow runs:

- `test`: `make install` and `make test` (every package's suite and the workspace tests,
  serially) on Python 3.11, 3.12 and 3.13.
- `lint`: `make lint`, `make typecheck`, `make spell`, `make boundaries` and `make layout`.
- `lint` also runs the governance tests (`tools/governance/tests`).
- `no-session-links`: `bash .circleci/check_no_session_links.sh`, the full guard (below):
  commits, PR titles and descriptions, and tracked files.
- `release-suggest`: `python3 scripts/suggest_release.py --check-changelog`, a notice that
  never fails the build: it prints the changes since the last release tag, the suggested
  next version once a threshold is met, and any merged PR the changelog misses (ADR-0024).
  If `git fetch --tags` fails, the job skips the count and exits 0, so a checkout with
  stale tags cannot suggest a release from the wrong baseline.
- `promotion-path`: `scripts/check_promotion_path.py --from-circleci` fails a PR into
  `main` that does not come from `staging` (or carry the owner's `hotfix` label), and a PR
  into `staging` that does not come from `develop` or `main` (ADR-0021). It passes
  everything before the cutover (no `develop` on the remote). It sees only the PRs that
  exist when the build runs, and CircleCI does not rebuild when a PR is opened later
  (unless the project builds pull requests only), nor on a base or label change: re-run it,
  or run the script's explicit form locally and quote it (`.claude/rules/promotion-flow.md`).

There are two guard scripts. `scripts/check_no_session_links.sh` (also `make
session-links` and the commit-msg hook) is the narrow one; `.circleci/check_no_session_links.sh`
is the full guard, with PR text and the footer variants, which CI runs. Run the full one
before every push.

**CircleCI does not report yet.** As checked on 2026-12-04, `main`'s head carried no commit
status and no check run, so the jobs above do not gate anything until the owner finishes
the CircleCI project setup (below). Check a PR's head with both:

```bash
gh api repos/<owner>/<repo>/commits/<sha>/status --jq '.statuses[].context'
gh api repos/<owner>/<repo>/commits/<sha>/check-runs --jq '.check_runs[] | "\(.name) \(.conclusion)"'
```

Only when both print nothing has no job reported. The merge gate covers every job that
reports (`test` on each Python version, `lint`, `no-session-links`, `promotion-path`).

**Until CircleCI reports on a PR's head**, the evidence for its session-link check is a
local `bash .circleci/check_no_session_links.sh` run (exit 0) on the final commit and a
manual read-back of the PR title and body after the last edit.

**Interim merge gate.** Until CircleCI reports a commit status or check run on a PR's head, for that PR
merge-gate item 1 (CircleCI green) is replaced by the local runs, on the verified head, of
`PYTHONDONTWRITEBYTECODE=1 python -m pytest tools/governance/tests -q --import-mode=importlib -p no:cacheprovider`
and `CIRCLE_PULL_REQUEST=<the PR's URL> bash .circleci/check_no_session_links.sh`, with
their exit codes quoted in the PR, and the owner's go-ahead must name this exception. The
other gate items still hold.

A local run checks PR text only when you name the PR: `CIRCLE_PULL_REQUEST=https://github.com/<owner>/<repo>/pull/<n> bash .circleci/check_no_session_links.sh`. Without it the script prints "no pull request for this build yet" and exits 0, which proves nothing about the PR title or body.

### Merge order and the wiring follow-up

The governance PR touches no file that PR #1, #2 or #3 touch (checked with
`git diff --name-only` on each), so it merged independently of them. It and #2 are both on
`main` now. The wiring follow-up is done except one item (ADR-0021):

1. (Done.) The `no-session-links` job runs `bash .circleci/check_no_session_links.sh`. The
   full guard adds what the narrow one lacks: PR titles and descriptions, case-insensitive
   matching, the trailer, id and footer variants, merge commits on `main`, shallow-clone
   handling, and logs that never print the matched text.
2. (Done in the `lint` job.) The governance tests run in CI. Still open: `-n auto` for the
   package suites.
3. (Done: `README.md`'s layout map has lines for `.claude/`, `.github/` and `tools/`.)

The owner sets, in the service settings:

- a **read-only `GITHUB_TOKEN`** in the CircleCI project, so the PR check can read PRs
  without rate limits (with the token set, an unreadable PR fails the job; without it, the
  job only warns);
- the rest of the ADR-0021 cutover (`develop` and `staging` exist since 2026-12-07, both at
  `47e5f17`): `develop` made the default branch, the `hotfix` label, rebase merging off, and a ruleset on `main`,
  `staging` and `develop` (pull request required, no force push or deletion, and the CI
  contexts required once they report: `lint`, `no-session-links`, `promotion-path` and the
  `test` matrix; unverified: CircleCI may report one `test` context per Python version, so
  require the names it actually emits), CircleCI's "Only build pull requests" setting, and
  the default squash and merge commit messages set to the PR title. ADR-0021 lists the
  steps.

CircleCI does not rebuild when a PR description is edited. Re-run the `no-session-links`
job after opening the PR and after every body edit.

### The session-link guard

`.circleci/check_no_session_links.sh` runs from the repository root:

- a shallow clone is unshallowed first; if that fails, the script fails rather than
  report "ok" on hidden history;
- on `main`, it checks the commit at HEAD (the squash message) and, when HEAD is a merge
  commit, every commit that merge brought in (`git rev-list HEAD --not HEAD^1`). Older
  commits already on `main`, including ones pushed straight to it, are not re-checked;
  on any other branch, every commit not on `origin/main`. For each such commit it scans
  the message and the lines the commit adds to files, so text added by one commit and
  removed by a later one still fails (history keeps it);
- every pull request CircleCI lists for the build (`CIRCLE_PULL_REQUESTS`, falling back
  to `CIRCLE_PULL_REQUEST`), title and description, through the GitHub API. The token is
  handed to `curl` on stdin, never on its command line;
- every tracked text file in the final tree.

One exception (ADR-0021, the owner's ruling of 2026-12-04): a PR-description line that is
exactly the footer the cloud GitHub tools append (after trimming trailing spaces and a
carriage return) is skipped. The same footer in a title, commit or file still fails, as do
other footer forms, anything added to that line, and any other link anywhere in the text.

A grep or `git grep` that errors, or reports read errors, is a failed scan, never a clean
one. A link needs a host boundary after the domain, so a longer host name that merely
starts with the domain passes. It names offending commits, PRs and files and never prints the matched text, because CI
logs are public. Run it locally before every push. Its pattern is written with bracket
letters so the script, the hook and these docs pass their own scan; keep it that way, and
keep the hook's pattern in step (a test checks that they agree on a shared corpus).

To search for such text yourself, run the script, or write the regex with a bracketed
letter (`claude\.a[i]/`): the `no_session_links.py` hook blocks a Bash command whose
regex spells out a link path.

**Limits.** Both guards protect against accidents, not adversaries. They do not catch:

- a footer split across two lines, a non-breaking space, Unicode lookalike letters or
  zero-width characters (matching is line based and ASCII);
- text a command builds at runtime (`printf`, variables, base64), which the hook cannot
  see, or a footer a tool appends on the server side;
- annotated tag messages, git notes, author or committer names, and non-UTF-8 files. Read
  tag messages and release notes by eye before pushing them.

## 13. Cross-repo rules

- `llm-mailroom` (the pipeline), `local-mailroom-sandbox` (the experiment harness) and
  `llm-dojo-scoring` (the current Dojo) keep shipping the 0.30 line until cutover. This
  repository reads their stored runs and reproduces their numbers; it does not change
  them.
- Never copy `vendor/` trees or integration-hub trees into this repository, and never patch
  those repositories from here. A fix they need is made there, through their own flow.
- The open Dojo issues on the older repositories are owned by an external agent that logs
  progress on the sandbox repository's master tracker. Project threads here do not work
  them. This repository's own tracking issues (#21 for schemas, #25 for labels) are worked
  and updated here (`.claude/rules/roadmap-trackers.md`).
- Inputs read from the sandbox or another repository (subclass schemas, split assignments,
  staged overlays) are pinned by repository and commit sha. A repository outside this
  project's GitHub access is named as unread, never guessed at.
- Other Dojo users (the visualizer, the EDA repository, eval-environment, mailroom-ml, the
  hub) stay on the commit they pin until they choose to move.
- Every PR states its cross-repo and downstream impact. "None" is a claim: say why.

## 14. Governance files

Every governance file, and what it is for. `README.md`'s layout map has a line for each
folder (`.claude/`, `.github/`, `.circleci/`, `tools/governance/`).

| Path | Purpose |
|:---|:---|
| `CLAUDE.md` | Short rules Claude Code loads every session. |
| `AGENTS.md` | This manual. |
| `.claude/project-memory.md` | Running project memory: owner preferences, rulings and their status, gotchas, work in flight. Read at task start; update in the PR that changes a line. |
| `.claude/rules/orchestration.md` | Model tiers, one review per PR, orchestrator verification. |
| `.claude/rules/evidence-contract.md` | What counts as proof, claim by claim. |
| `.claude/rules/pr-flow.md` | No session links, local gate, the one pre-PR review, merge gate, squash messages. |
| `.claude/rules/code-mode.md` | One script with a digest for bulk work. |
| `.claude/rules/test-suite-upkeep.md` | The bar a test must meet, and the regular suite review for speed, effectiveness and bloat. |
| `.claude/rules/file-organization.md` | Where each kind of file goes, names, READMEs, moves, and the regular tidy review. |
| `.claude/rules/wiki-upkeep.md` | The knowledge wiki as the first resource reference; its regular check and repairs. |
| `.claude/rules/label-work.md` | Label tiers, the gold gate, never reading the held-out split (one named exception), what stays out of the public repository, and the tracking issues. |
| `.claude/rules/roadmap-trackers.md` | The roadmap trackers (#21, #25, #52, #37) and the evidence map #45: read the tracker and its live-work table first, claim a step before starting it, record shipped work with its evidence. |
| `.claude/rules/parallel-work.md` | Working beside other agents: who owns a step, open-PR and file-overlap checks, and the files that conflict most. |
| `.claude/rules/promotion-flow.md` | The develop, staging and main pipeline (ADR-0021): base branches, promotion and release steps, hotfixes, the exempt footer line. |
| `.claude/rules/review-feedback.md` | The self-improvement loop: log bot findings, bot silences and agent mistakes; a regular round refines the bot rules, reviewer lessons and project memory (ADR-0023). |
| `.claude/skills/docs-sync/SKILL.md` | When and how to run `scripts/docs_sync.py`: the wiki, `CHANGELOG.md` and repeated facts in step, version bumps and cutting a release. |
| `.claude/agents/implementer.md` | Opus subagent for heavy lifting. |
| `.claude/agents/scoped-worker.md` | Sonnet subagent (effort high) for tightly scoped tasks. |
| `.claude/agents/runner.md` | Haiku subagent for fetches, commands and mechanical edits. |
| `.claude/agents/adversarial-reviewer.md` | Optional Opus read-only reviewer; replaces the pre-PR review when used. |
| `.claude/agents/pre-pr-reviewer.md` | Opus fresh-context reviewer: the one review per PR, its checklist and "Lessons from bot reviews". |
| `.claude/settings.json` | Permissions and the hook wiring (below). |
| `.claude/hooks/guard_paths.py` | Refuses edit-tool writes to `.env` files, stored run data and script-written gate reports (everything under `docs/reports/` except its `README.md`). |
| `.claude/hooks/no_session_links.py` | Refuses Bash, edit and GitHub tool calls whose input carries a session link, session id or trailer, or a Claude Code footer. |
| `.github/pull_request_template.md` | Default PR template: executive summary, blast map (risk per area, other repositories included), evidence table, review log, squash message. |
| `.github/PULL_REQUEST_TEMPLATE/docs.md` | PR template for specs, plans, ADRs and guidance. |
| `.github/PULL_REQUEST_TEMPLATE/stage-gate.md` | PR template for a project stage gate. |
| `.github/PULL_REQUEST_TEMPLATE/promotion.md` | PR template for a promotion (`develop` to `staging`, `staging` to `main`): what it carries, the combined review, the gates on the merged result. |
| `.github/CONTRIBUTING.md` | One-page PR guidance. |
| `.coderabbit.yaml` | CodeRabbit settings: path rules from this file, generated files filtered out, summary kept out of the PR description, no commits or chat replies from the bot. |
| `.codeant/review.json` | CodeAnt custom review rules drawn from CLAUDE.md's hard rules and this manual (boundaries, configuration, record, scoring, tests, public-repository hygiene). |
| `.cursor/BUGBOT.md` | Cursor Bugbot's rules: where to look hardest (logic that moves a number), what is not a finding. Refined by the review-feedback round. |
| `.circleci/check_no_session_links.sh` | The session-link guard (section 12). |
| `tools/governance/README.md` | What the governance tests cover and how to run them. |
| `tools/governance/tests/` | Tests for the guard and both hooks, on real temporary git repositories. |

### What the settings and hooks do, and do not, enforce

`.claude/settings.json`:

- **allow** read-only git (`status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`,
  branch listing), the governance tests and the guard script. `git grep` and `git fetch`
  are not on the list (they prompt). The flags that read past the deny rules, write files
  or run commands are denied per command: `git grep` with `-O` or
  `--open-files-in-pager`, `git diff`, `git log` or `git show` with `--output`,
  `git diff --no-index`, and `--upload-pack` on any git command.
- **These rules are an accident guard, not a sandbox.** Patterns match the command text,
  so other spellings get through: `git diff /dev/null .env`, for example, still prints a
  file (even one outside the tree) past the `--no-index` and `.env` read denies. Never
  use such a form on purpose.
- **ask** before push, tag, merge, rebase, `gh` PR and release commands, `gh api`, Docker
  Compose, and the MCP tools that merge, enable auto-merge or write files straight to a
  branch (`merge_pull_request`, `enable_pr_auto_merge`, `push_files`,
  `create_or_update_file`, `delete_file`), since those skip the local gate and signing.
  It also asks before `mcp__github__issue_write` and before any command carrying
  `--real` or `--live` (an ask rather than a deny, so a commit message that mentions the
  flags still works). `create_pull_request` and `update_pull_request` are left alone: the
  flow needs `update_pull_request` to overwrite a body.
- **deny** force-pushes, remote branch deletes, tag deletes, signing bypass
  (`--no-gpg-sign`, `git -c commit.gpgsign=…` and `git config … commit.gpgsign …`, in the
  `gpgsign`, `gpgSign` and `GPGSIGN` spellings, and the same for `tag.gpgsign`), `gh`
  comment and review commands, the MCP comment and review tools (`add_issue_comment`,
  `add_reply_to_pull_request_comment`, `add_comment_to_pending_review`,
  `pull_request_review_write`, `update_issue_comment`; the server appends a footer with a
  session link that no hook can see) under the two GitHub server prefixes seen so far
  (`mcp__github__` and `mcp__plugin_engineering_github__`), paid and hosted-write
  commands, and reading the
  named secrets files (`.env`, `.env.local`, `.env.production`, `.env.development`,
  `.env.test`, at the root and in any folder). `.env.example` stays readable with the
  normal tools. Permission rules name MCP tools exactly, so a GitHub server under another
  prefix is not covered: add its names here when one appears. Other key spellings
  (for example `commit.GpgSign`) are not covered either; git keys are case-insensitive,
  globs are not.

The hooks are guards against accidents, not security boundaries. `guard_paths.py` sees
only the file path of `Edit`, `Write`, `MultiEdit` and `NotebookEdit`, so a Bash redirect,
`sed -i`, `cp` or a script writes past it. It applies the repository-only rules in both
the checkout the session started in (`CLAUDE_PROJECT_DIR`) and the checkout of the
payload's `cwd` (its `git rev-parse --show-toplevel`), so a linked worktree is covered.
`no_session_links.py` sees only the tool input,
so it misses strings built at runtime and footers a tool appends on the server side; the
overwrite-and-read-back step and the guard script are what catch those.
Claude Code searches each hook matcher as a regular expression, so the matchers in
`settings.json` are anchored (`^(...)$`); `tools/governance/tests/test_settings.py`
checks the matchers, the hook files and these lists.

## 15. Resources and references

Where to look first, by question. The docs and code win over any summary of them, the wiki
included.

| Question | Look at |
|:---|:---|
| What relates to what; what is on `main` | `knowledge/_meta/index.md`; `.venv/bin/python tools/wiki/wiki.py graph neighbors <slug>` |
| What is open or unmerged | `knowledge/synthesis/syn-work-in-progress.md`, then the open PRs from GitHub (`.claude/rules/parallel-work.md`) |
| The roadmap, what shipped and with what evidence, live work | Tracking issues #21 (schemas) and #25 (labels); `.claude/rules/roadmap-trackers.md` |
| Where each schema version lives | `knowledge/synthesis/syn-core-extraction-schemas.md`; tracking issue #21 |
| Label repair, gold gate rounds, live work, pending owner rulings | Tracking issue #25; `.claude/rules/label-work.md` |
| Which design is current | `docs/plans/README.md`; decisions in `docs/adr/` (ADR-0009 to ADR-0012 for schemas and labels) |
| What a term means | `docs/glossary.md` |
| How a package is tested | `docs/test-strategy-<package>.md`; `docs/test-suite-log.md` |
| Where a thread stopped | `docs/handoff/`, and the "Hand-off" section of its PR |
| Every gate command | `make help` (`make check` runs them in CI order) |
| Label snapshots and their manifests | `labels/README.md` |
| Review bots | `.coderabbit.yaml`, `.codeant/review.json`, `.cursor/BUGBOT.md` (section 14); their findings over time in `docs/review-feedback/` (`.claude/rules/review-feedback.md`) |

From `local-mailroom-sandbox`, read-only (never patch it from here; section 13): its
near-gold labeling playbook (`docs/gold-labels/NEAR_GOLD_PLAYBOOK.md`) and the
`near-gold-labels` skill (`.cursor/skills/near-gold-labels/SKILL.md`) describe how the silver
labels this repository imports were made. They are background, not this repository's rules:
here only a signed gold gate round makes gold (ADR-0011).

Private material (label values, filled review packets, cell-level queues) lives in the
project's shared files, never in git, except the owner-ruled rc.19 promotion queue
(`.claude/rules/label-work.md`).
