# File organization log

One entry per tidy review (`.claude/rules/file-organization.md`), newest last. Every number
comes from a command run on the named commit; write how it was measured. Fixes found by a
review go in their own pull request.

## 2026-12-04: baseline, whole workspace

Commit `23fcfd4` (`main` `8a54d80` plus docs and config only). Measured with one read-only
script over `git ls-files`, leaving out the generated wiki pages (`knowledge/sources/`,
`entities/`, `concepts/`, `_meta/graph/`), `tools/wiki/vendor/`, the label snapshots and the
generated schema lineages.

| Check | Result |
|:--|:--|
| `make layout`, `make wiki-check` | `check_layout: 0 problem(s)`; `30 passed` |
| Tracked files | 596 |
| Root files | 11, each a tool's discovery file or a top-level guide: `README.md`, `AGENTS.md`, `CLAUDE.md`, `Makefile`, `pyproject.toml`, `.coderabbit.yaml`, `.editorconfig`, `.gitattributes`, `.gitignore`, `.gitmessage`, `.pre-commit-config.yaml` |
| Folders over about 15 direct files | `packages/dojo/tests` 36, `packages/labels/tests` 28, `packages/record/tests` 25, `packages/dictionaries/src/mailroom_dictionaries/data` 21, `docs/plans` 16, `packages/record/src/mailroom_record` 16 |
| Folders in the top two levels without a README | 28, counting hidden folders (corrected; the first draft said 18). 19 have a layout-map line. The other 9 are the six label snapshot folders, explained by `labels/README.md`, and `.claude/agents/`, `.claude/hooks/` and `.github/PULL_REQUEST_TEMPLATE/`, listed in `AGENTS.md`, "Governance files" (`make layout` skips hidden folders). None needs a README today |
| Source modules over about 800 lines | `dojo` `profile/loading.py` 1137 and `measures/table.py` 1070; `record` `log.py` 1133, `pack.py` 1117, `verify.py` 967, `index.py` 873; `labels` `layers.py` 813; `tools/wiki/build_wiki.py` 931. Scripts: the three old-Dojo capture scripts in `packages/dojo/scripts/` (1494, 1036, 1004 lines) are pinned captures and stay whole |
| Test files over about 1,000 lines | `labels` `test_importers.py` 2018; `record` `test_verify.py` 1435, `record_testkit.py` 1286, `test_index.py` 1037; `dojo` `test_metric_table.py` 1303, `test_profile_loading.py` 1302; `desk` `test_enqueue.py` 1101 |
| Vague names (`util`, `helper`, `misc`, `common` outside the `common` package, `tmp`, `new_`, `_old`, `_v2`, `test2`, `copy`, `scratch`) | one: `packages/labels/src/mailroom_labels/importers/common.py` (corrected; the first scan left out `common`, `_v2` and `test2`). The other hits were false positives (`template`, `old_dojo` naming the older Dojo it captures, `test_new_document_type.py` naming the behaviour) |
| Package READMEs, module docstrings, report headers | Found by the second review, not by this scan: `packages/record/README.md` has no install and test command or module list; the `dictionaries` and `dojo` READMEs have no module list; 12 test modules have no module docstring (the 11 `packages/common/tests/test_*.py` files and `packages/dictionaries/tests/conftest.py`); 5 of the 6 script-written reports under `docs/reports/` carry no generator header |
| Unreferenced files | not measured in this entry |

Decided: `.evidence/` added to `.gitignore` (the evidence contract already said captures there
are never committed, but git did not ignore it). The large folders are test folders with one file
per module, which is the intended shape; `docs/plans` is dated plans. The long modules and test
files are split candidates when someone next works in them, starting with
`test_importers.py` (one file per importer would follow the source's `importers/` folder).
Nothing is moved in this entry. `importers/common.py` is renamed to a name for what it shares in
a follow-up tidy PR, with the record README, the two module lists, the 12 docstrings and the
report headers. Next review: measure unreferenced files, and add the README, docstring and
header checks to the scan.
