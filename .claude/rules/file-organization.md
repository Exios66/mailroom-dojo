# File organization: a tree anyone can find their way through

This workspace will keep growing, much of it written by agents. It stays maintainable only
if a person can find any piece of code, config or documentation quickly, whether they have
worked here for months or opened the repository today. So every agent keeps the file tree
tidy, logically nested and documented as part of the work, not as a later clean-up. This rule
binds every agent that adds, moves, renames or deletes a file. It builds on R9
(`docs/specs/2026-11-18-lean-rewrite-design.md`), the layout map in `README.md` and
`make layout`, and loosens none of them.

## The test a change must pass

Before you add or move a file, ask two questions:

1. **Can a newcomer find it?** Starting from `README.md`'s layout map, and reading only folder
   names and READMEs, does a person who has never seen the repository reach this file in a few
   steps, without searching?
2. **Can a regular guess it?** Would someone who knows the project expect it in exactly this
   place, under exactly this name?

If either answer is no, the file is in the wrong place, has the wrong name, or the map or a
README is missing a line. Fix that in the same change.

## Where things go

| What it is | Where it lives |
|:--|:--|
| Importable code | `packages/<name>/src/mailroom_<name>/`, in the package its dependencies allow (`AGENTS.md`, section 3) |
| A package's tests | `packages/<name>/tests/`, one `test_<module>.py` per module it guards; shared helpers in a named testkit or `conftest.py` |
| A package's command-line scripts | `packages/<name>/scripts/`, each with a module docstring saying what it does and how to run it |
| Workspace checks and their tests | `scripts/` and `tests/` |
| Tuning: classes, schemas, thresholds, policies, prompts, models | `config/`, under the area the layout map names |
| Label data | `labels/<snapshot>/`, one folder per committed snapshot with its manifest |
| Designs, plans, decisions | `docs/specs/`, `docs/plans/` (dated), `docs/adr/`; a design or plan that no longer guides work moves to `docs/plans/archive/` (`docs/plans/README.md`, "Archived"), and designs and records name each other (`docs/adr/README.md`) |
| Hand-offs and dated working notes | `docs/handoff/`, or a dated record folder under a purpose folder, such as `docs/label-roadmap/<date>/` (after PR #27 merges), that holds its own README |
| Upkeep logs, test strategies, the glossary | `docs/<topic>-log.md` (one entry per regular review), `docs/test-strategy-<package>.md`, `docs/glossary.md` |
| Script-written reports | `docs/reports/<area>/`, never by hand |
| The wiki | `knowledge/` (rules in `knowledge/_meta/SCHEMA.md`) |
| Agent rules, CI, templates, governance tests | `.claude/`, `.circleci/`, `.github/`, `tools/governance/` |
| Scratch work, experiments, local captures | outside the repository (the session's scratchpad); screenshots for a PR under `.evidence/`, which git ignores (`.claude/rules/evidence-contract.md`) |

Code goes in a package. The one exception is a dated, one-off build script kept beside the
output it made, for provenance, such as `docs/label-roadmap/<date>/` (after PR #27 merges). Its README names its
pinned inputs and the command that ran it. Nothing imports it, and once it needs to run
again it moves into a package's `scripts/` with tests.

## Nesting and grouping

- **General to specific.** Each folder level narrows the one above:
  `config/clients/<client>/extraction-schema/`, not `config/extraction-schema-<client>/`.
- **Group by what a thing is for, not by when it was written or who wrote it.** No folders
  named after a session, a person or a pull request, and no top-level folder named by a date; a
  date goes in a file or folder name only where the content is a dated record (plans,
  hand-offs, snapshots, reports), and a dated record folder sits under a folder named for its
  purpose (`labels/<snapshot>/`; `docs/label-roadmap/<date>/` after PR #27 merges).
- **One concept per module.** When a module holds two unrelated jobs, split it. When five or
  more modules share a theme, give them a subpackage (as `mailroom_labels/importers/` does);
  a smaller group may have one too when the theme is clear (`mailroom_dojo/statistics/`). Do not nest deeper than the content needs: a folder with
  one file in it is usually a missing file name.
- **Size signals, not hard limits.** A source module growing past about 800 lines, a test
  file past about 1,000, or a folder past about 15 files is a candidate to split along its
  natural seams the next time someone works in it. Split for readability, never for churn,
  and never split a pinned or generated file.

## Names

- Full words that say what the thing is: `evidence_rules.py`, `schema-calibration-<date>.md`.
  No `utils`, `helpers`, `misc`, `common` (outside the `common` package), `new_`, `_old`,
  `_v2` copies, `tmp` or `test2`.
- One spelling per idea across code, config and docs. When the glossary
  (`docs/glossary.md`) names a term, use it.
- Versioned files follow their lineage's pattern (`<name>.v<N>.yaml`, a new snapshot folder),
  and a released version is never edited in place.
- Python modules and packages use `snake_case`; config and docs files use `kebab-case`,
  matching what is already there.

## Documented, so a newcomer can navigate

- **The map is the index.** Every top-level folder, and every folder under one whose children
  the map lists by name, appears in `README.md`'s layout map with one line saying what lives
  there. `make layout` checks exactly those folders (it skips hidden folders, which `AGENTS.md`,
  "Governance files", lists instead). Folders inside a package are listed in that package's
  README module list, not in the map. A file a newcomer would look for
  first, such as a log, a registry or a template, gets a line too.
- **Every package has a README** with its install and test command, what it owns and its
  module list (`make layout` checks that it exists).
- **A folder whose contents are not obvious from its map line gets a short `README.md`**: what
  belongs there, what does not, and how its files are named or generated. Dated working folders
  always have one.
- **Every module starts with a docstring** saying what it is for. Every script's docstring
  also says how to run it.
- **Generated files say so**, in a header or in their folder's README, with the command that
  regenerates them.

## Moving, renaming and deleting

- Move or rename with `git mv`, one concern per commit, and never in a commit that also
  changes behaviour, so the history and the review stay readable.
- In the same change, update every reference: imports, tests, config `source` keys, docs,
  READMEs, the layout map, `AGENTS.md` and `CLAUDE.md`, and the wiki (re-ingest after the
  move reaches `main`; `.claude/rules/wiki-upkeep.md`). Run `git grep` on the old path
  and expect no hits outside history and dated records.
- Do not move files as a drive-by inside an unrelated PR. A tidy-up is its own PR.
- Delete what nothing uses: dead modules, orphaned fixtures, scripts whose job is done
  (once their output is kept or no longer needed). Never delete stored runs, label
  snapshots, reports or dated records. Those are history.
- Never leave clutter at the repository root. A new root file needs a reason a subfolder
  cannot serve, such as tool discovery, and a line in the layout map.

## The regular tidy review

**When:** at least once a week while work is active, alongside the test-suite review
(`.claude/rules/test-suite-upkeep.md`), and after any PR that adds a package, a config area
or more than about ten new files.

**How** (code mode, `.claude/rules/code-mode.md`; read-only until the findings are agreed):

1. Run `make layout` and `make wiki-check`.
2. From `git ls-files`, list:
   - root files;
   - folders with more than about 15 direct files;
   - folders in the top two levels without a README that the map does not explain;
   - modules and test files past the size signals;
   - vague names;
   - files nothing references (no import, no test, no doc link, no map line).
3. Leave out generated and vendored trees and stored data.
4. Decide each finding: fix it, record why it stays, or name the follow-up.
5. **Record it.** Append an entry to `docs/file-organization-log.md`: the date, the commit,
   the counts, the findings and what was decided. Fixes go in their own PR under the normal
   flow. Numbers come from commands run on a named commit
   (`.claude/rules/evidence-contract.md`).

## Every PR

- New files sit where the table above puts them, with names that pass the two questions.
- A new folder has a map line, and a README if its contents are not obvious from that line.
- A move or rename updates every reference, and `git grep` on the old path is clean.
- The pre-PR review checks this (checklist item 13 in `.claude/agents/pre-pr-reviewer.md`).
