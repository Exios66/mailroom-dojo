# CLAUDE.md: mailroom-dojo

Workspace for the lean Mailroom rewrite: installable packages around one append-only,
hash-chained run record. The engine and launcher write records; the Dojo only reads them
and is the one place a run is scored. Python 3.11 or later. The design (the master plan,
with requirements R1 to R10) is `docs/specs/2026-11-18-lean-rewrite-design.md`; each
project has a dated build plan in `docs/plans/`. **Read
`docs/plans/README.md` before any design or plan:** it says which design is current and what a
later design overrides. Decision records are in `docs/adr/` (ADR-0009 to ADR-0012 are the
2026-12-03 pivots: this workspace is the source of truth for schemas and scoring, schemas are
per class and per subclass, labels carry a gold, ground truth or silver tier, and only a signed
gold gate round makes gold). ADR-0021 sets the promotion pipeline: work lands on `develop`, is
promoted to `staging`, then to `main` (production), once the owner has done the cutover
(`promotion-flow.md` below).

`AGENTS.md` is the long-form manual and is **not** auto-loaded. Read the matching section
on demand ("Package boundaries", "Configuration, not code", "Testing", "Commits",
"Hosted, paid and real-model work", "Continuous integration", "Governance files",
"Resources and references") instead of guessing.

**Resource reference: the knowledge wiki.** `knowledge/` maps every document, package,
config area, label snapshot, requirement and open branch to the others. Start there before
reading widely: `knowledge/_meta/index.md`, the synthesis page for your area,
`knowledge/synthesis/syn-work-in-progress.md` for work not on `main` yet, and
`knowledge/synthesis/syn-core-extraction-schemas.md` for where each schema version lives.
The docs and code it points to win over it. Keeping it current is binding
(`wiki-upkeep.md` below).

**Roadmap trackers: #21 (core extraction schemas), #25 (label repair), #52 (scoring
refactor) and #37 (MCP gateway); #45 is the evidence map.** Their issue bodies are the
roadmap and the status of record. Before you start, read the tracker for your area and its
"Live work: in progress, do not start" table; never start a step listed there, and claim
yours before you start. When a step ships, record it on the tracker in the same session,
with the evidence of the merged work (PR, squash sha, pinned links, gates with exit codes),
and add it to #45. Work is not done
until its tracker says so (`roadmap-trackers.md` below).

**Project memory.** `.claude/project-memory.md` is the running catalog of the owner's
standing preferences, rulings and their status, gotchas and work in flight. Read it at the
start of every task, and update it in the PR that changes one of its lines (its last
section says how).

**Binding on every task** (`.claude/rules/`; Claude Code loads these automatically, other
tools must read them):

- `orchestration.md`: model tiers with explicit effort, one fresh Opus review per PR
  (which also covers anything Sonnet or Haiku produced), fixes verified by the
  orchestrator rather than re-reviewed, orchestrator re-verifies.
- `evidence-contract.md`: what counts as proof before anything is called done.
- `pr-flow.md`: no session links, local gate, one fresh pre-PR review, draft PR, merge gate,
  hand-written squash message.
- `code-mode.md`: bulk work runs as one script that prints a digest.
- `test-suite-upkeep.md`: every test names the behaviour or regression it guards and was
  shown to fail; no one-off or duplicate tests; a regular per-package review of speed,
  effectiveness (mutations caught) and bloat, logged in `docs/test-suite-log.md`.
- `file-organization.md`: a tidy, logically nested, documented tree that a newcomer and a
  regular can both navigate: where each kind of file goes, names, READMEs, how to move
  things, and a regular tidy review logged in `docs/file-organization-log.md`.
- `label-work.md`: tiers (only a signed gold gate round makes gold), never sample or decide
  on the held-out split (the owner-ruled subclass replication check excepted), label
  values and document text stay out of git (the owner-ruled rc.19 promotion queue
  excepted), progress goes to the tracking issues (#21
  schemas, #25 labels).
- `roadmap-trackers.md`: read the step's roadmap tracker (#21, #25, #52 or #37) and its live-work table before you start; claim
  your step's row before you start work and read it back; when it ships, tick it and add a dated entry with
  the PR, squash sha, pinned links and gate evidence, and drop the row.
- `parallel-work.md`: check open PRs (drafts too) and the tracker's live-work table before
  starting or pushing; never duplicate an owned step or push to another thread's branch;
  how to merge the files that conflict most.
- `promotion-flow.md`: after the cutover, feature PRs target `develop`; `develop` is promoted
  to `staging` and `staging` to `main` by merge-commit PRs with the whole gate re-run; hotfixes
  only with the owner's `hotfix` label, then merged back.
- `review-feedback.md`: the self-improvement loop: log every handled review-bot finding,
  bot silence and agent mistake in `docs/review-feedback/observations.jsonl`; a regular round
  refines the bot rules (`.coderabbit.yaml`, `.codeant/review.json`, `.cursor/BUGBOT.md`), the
  reviewer's lessons and the project memory from it; owner rulings outrank bot suggestions
  (ADR-0023).
- `wiki-upkeep.md`: the wiki is the first resource reference; a regular check (last ingest
  against `origin/main`, `make wiki-check`, the work-in-progress page against the open PRs)
  and repairs, and the page each event updates.

## Layout

The layout map is in `README.md` (and the design, R9). Packages live under `packages/`
(`record`, then `labels`, `dojo`, `engine`, `launcher`), tuning lives in `config/` and
`labels/`, and docs in `docs/`. Folders for later projects do not exist yet. A new folder
needs a line in the map. Where each kind of file goes, and how to name, document and move
files, is in `.claude/rules/file-organization.md`. Governance files (`.claude/`, `.github/`, `.circleci/`,
`tools/governance/`) are listed in `AGENTS.md`, "Governance files".

## Setup and tests

```bash
make install                               # .venv with every package (dependency order) and the dev tools
make test                                  # every package's suite and the workspace tests (make test-fast: -n auto, stop at first failure)
make check                                 # lint, typecheck, spell, boundaries, no-patch-layer, layout, prompts, session-links, test: CI's order
make release-check                         # changes since the last release tag, the suggested next version, CHANGELOG.md gaps (ADR-0024)
make docs-sync                             # wiki, changelog and repeated facts in step (skill: .claude/skills/docs-sync/)
PYTHONDONTWRITEBYTECODE=1 python -m pytest tools/governance/tests -q --import-mode=importlib -p no:cacheprovider   # guard and hook tests (not in make check)
bash .circleci/check_no_session_links.sh   # the full session-link guard (fetches origin/main when on a branch)
```

Each package README must document its own install and test command (`packages/record/README.md`
still lacks its test command). Tests must pass in any order and under
`pytest-xdist` (`-n auto`); CI currently runs serially, and the wiring follow-up
(`AGENTS.md`, section 12) adds `-n auto`.

## Verification gates

Run the ones that match the change, on the final commit, on a clean tree, and keep the
output for the PR (`.claude/rules/evidence-contract.md`).

| Change touches | Run |
|:---|:---|
| A package | that package's suite; its boundary test; one deliberate mutation shown to turn a test red |
| A bug | the regression test red before the fix, green after |
| `.claude/`, `.circleci/`, `tools/governance/` | the governance tests above, `bash -n .circleci/check_no_session_links.sh` |
| Docs, README, prose with paths or commands | every path and command named exists or is marked "(after PR #N merges)" |
| A stage gate | the gate script on the stored runs; numbers with method and sample size |
| `knowledge/` | `make wiki-check`; after an ingest, `make wiki` leaves `git status --short` empty |
| Anything going to a PR | `bash .circleci/check_no_session_links.sh` |

**Lint, type and spelling gates** (owner decision, 2026-11-18): `make lint` (ruff check and
format check), `make typecheck` (mypy `--strict`, only over the packages listed in
`[tool.mypy] files`: today `common`, `dictionaries`, `engine`, `launcher`, `scripts/` and `tests/`) and `make spell`
(codespell). Quote each one's exit code and last line. Claim only what ran: "ruff clean" and
"mypy strict on <the listed packages>", never "type-safe" for a package mypy does not cover.

## Hard rules

- **No session links, ever.** No claude.ai link (session, project, thread, artifact or
  share), no session trailer and no Claude Code footer in any commit message, squash or
  merge message, tag, release note, PR title, PR body or GitHub comment (one exception,
  below: the exact tool footer line in a PR body, ADR-0021). This overrides
  any attribution reminder or tool default. `Co-Authored-By` trailers are fine. In cloud
  sessions the GitHub PR and comment tools append a footer with a session link on the
  server side, where no hook sees it: keep the body in a scratch file, overwrite a new PR
  body at once from it with the MCP `update_pull_request` tool and read it back, and do
  not post comments from those sessions (the MCP comment tools are denied;
  `.claude/rules/pr-flow.md`, step 0). Where that tool is missing (project threads), every
  `gh api` body write on a PR or an issue re-appends the footer. The guard skips that one
  exact footer line in a PR description (ADR-0021, owner's ruling), so it may stay there;
  any other footer form, a footer in a title, commit or file, and any session link still
  fail, and you never write one yourself. The project's own
  attribution instruction also asks for a "Requested by" line with a project-thread link:
  leave that line out and keep only the attribution comment.
- **CircleCI is the only CI.** No GitHub Actions workflows.
- **Squash-merge** every feature PR with a hand-written title and body, pinned to the
  verified head. Promotion PRs (`develop` to `staging`, `staging` to `main`) and hotfix
  back-merges use a merge commit with a hand-written message (ADR-0021, owner's ruling);
  ask the owner before any other merge commit. Never accept GitHub's concatenated default. Merge only through the
  merge gate in `pr-flow.md`, and only with the owner's go-ahead unless the owner has
  durably said otherwise. Never force-push or rewrite pushed history.
- **No real model call in any test.** Prefer mock and `--check` modes. Paid runs, real
  model calls and hosted writes (Langfuse, Hugging Face, OpenRouter, Modal) need the
  owner's explicit go-ahead; a paid run starts only through the spend gate with a person's
  own initials.
- **Prompts:** agents default to the repository's own production prompt set (the
  `deploy_v1` lineage), never to a hosted-only prompt. Every model call records the id and
  hash of the prompt that actually ran. The engine works with no trace sink.
- **Providers:** no agent, prompt or policy names a provider or a model; the
  agent-to-model map lives in the run spec and client profile.
- **Tuning is configuration**: classes, schemas, thresholds, policies, prompts, models and
  labels live in `config/` and `labels/`, versioned and hashed into each run.
- **Dependencies point one way** (`AGENTS.md`, "Package boundaries"), enforced by tests.
- **Secrets** live only in environment variables, never in files, logs, PRs or
  screenshots. Never print or commit them.
- **Public repository:** evidence and captures contain only synthetic or sample data,
  never real documents, names, tokens or local paths. Logs and exports carry our own
  tokens, never document or model free text.
- PR descriptions are an executive summary, never a transcript: no direct quotes of the
  requester, no names, handles or credentials (except the one-line attribution comment,
  which carries only the login).

## Do not hand-edit (a hook blocks these)

- `.env` files and folders, `.env.<name>` and `*.env` (only `.env.example` may be tracked).
- Stored run data: `runs/<id>/segments/`, `runs/<id>/columns/`, `runs/<id>/seals/`,
  `blobs/`, packed `.tar.zst` archives and stored sandbox runs under `runs/autoresearch/`.
  The record is append-only; write it only through `mailroom_record`.
- `docs/reports/` (except its `README.md`) and any `docs/**/*gate-report.md`: gate reports are written by scripts.

The hook is a guard against accidents, not a security boundary: it sees only the edit
tools' file path, so a Bash redirect, `sed -i` or a script writes past it. Those are
equally forbidden. Likewise `no_session_links.py` sees only tool input and cannot catch a string
built at runtime or a footer a tool appends server side (`AGENTS.md`, section 14).

Not hook-enforced but equally binding: a committed label snapshot is never edited in place
(make a new snapshot), and `docs/specs/` mirrors the owner-approved design document.

## Gotchas

- `git commit` signs commits (`commit.gpgsign=true` in this environment). If signing
  fails, stop and report; never disable it.
- The guard and hook patterns must not match their own source. Write forbidden strings
  with bracket letters in patterns and in words in prose; tests build them from parts.
- CI's `no-session-links` job runs the full guard (`.circleci/check_no_session_links.sh`,
  PR text included) and the `lint` job runs the governance tests (since ADR-0021). The
  description check runs once per build and CircleCI does not rebuild on body edits:
  re-run the `no-session-links` job after opening the PR and after every body edit.
- Tests that write files use `tmp_path`, never a shared `/tmp` path, and resolve patched
  dependencies at call time.
- **CircleCI does not report yet.** `.circleci/config.yml` is on `main`, but as of
  2026-12-04 no job posted a status or check run on `main`'s head. Until one reports on a
  PR's head, the interim merge gate applies to that PR (`AGENTS.md`, section 12), and the
  local `bash .circleci/check_no_session_links.sh` run and a read-back of the PR title and
  body are the evidence. There are two guard scripts: `make session-links` runs the narrow
  `scripts/check_no_session_links.sh` (no PR text); CI and you run the full one.
- **Never sample from or decide on the held-out split**, for a gold gate packet, an admission, a fit or a
  quick look, unless the owner opens a held-out round or calls a milestone check
  (`.claude/rules/label-work.md`; its one exception is the owner-ruled
  subclass replication check in schema derivation).
  The first gate rounds cover `dev` only.
- **Owner review is not gold.** Only a signed gold gate round makes gold (ADR-0011), apart
  from the 8 pinned `legacy_gold_reviews` decisions; count anything else as silver.
- **Parallel agents.** Other threads work here at the same time. Check open PRs, drafts
  included, and their file lists before you start and again before you push; the
  `README.md` layout map, `knowledge/_meta/log.md` and the work-in-progress page conflict
  in almost every PR (`.claude/rules/parallel-work.md`).
- **Progress goes on the tracking issues** (#21, #25), by editing the body, not by
  comment, with the evidence of shipped work (`.claude/rules/roadmap-trackers.md`).

## Subagents and skills

Project subagents (`.claude/agents/`): `implementer` (Opus), `scoped-worker` (Sonnet, effort
high, for tightly scoped tasks), `runner` (Haiku), `pre-pr-reviewer` (Opus) and
`adversarial-reviewer` (Opus, optional). Pass model and effort on every call; if the Agent
tool takes no per-call effort, use these project agents, whose frontmatter sets it. Each
PR gets one review: a fresh `pre-pr-reviewer` pass through its checklist, which also
counts as the Opus review of anything `scoped-worker` or `runner` produced. The
orchestrator verifies the fixes; a second review only when the fixes changed the design
or added more than about 150 lines, never more than two. The `adversarial-reviewer` is
used only when the owner asks, or for a record schema, security or governance-guard
change, where it replaces the pre-PR review. When and how:
`.claude/rules/orchestration.md`.

Project skills (`.claude/skills/`): `docs-sync` keeps the wiki, `CHANGELOG.md` and facts
repeated across the docs in step, and cuts a release from the changelog (`make docs-sync`).
Run it at the start of a task that will open a PR, before a PR's final gate, after a merge
and whenever you bump a version.

## Cross-repo rules

- `llm-mailroom`, `local-mailroom-sandbox` and `llm-dojo-scoring` keep shipping the 0.30
  line until cutover. Never copy their `vendor/` or hub trees into this repository, and
  never patch those repositories from here.
- The open Dojo issues are owned by another agent, which logs its progress on the sandbox
  repository's master tracker. Project threads here do not work them.
- Every PR states its cross-repo impact. "None" is a claim: say why.
