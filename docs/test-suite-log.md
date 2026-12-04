# Test suite log

One entry per suite review (`.claude/rules/test-suite-upkeep.md`), newest last. Every number
comes from a command run on the named commit; write how it was measured. Fixes found by a
review go in their own pull request.

## 2026-12-04: baseline, whole workspace

Commit `ed9dd79` (the workspace at `main` `8a54d80` plus docs and config only; no test or package
code differs from `main`). Machine: the cloud session's container. Measured, not estimated.

| Measure | Command | Result |
|:--|:--|:--|
| Serial wall time | `make test` | `4839 passed, 15 skipped in 289.43s` |
| Parallel wall time | `.venv/bin/python -m pytest -q -n auto -p no:cacheprovider --durations=15` | `4839 passed, 15 skipped in 83.44s` (real 1m24s, user 4m36s) |
| Skips | `.venv/bin/python -m pytest -q -n auto -rs -p no:cacheprovider` | all 15 are opt-in parity checks needing an outside checkout: 13 in `record` (`MAILROOM_SANDBOX_CHECKOUT`), 1 in `dojo` (`OLD_DOJO_CHECKOUT`), 1 in `dictionaries` (`llm_dojo_scoring` importable) |

Collected test cases per package (`pytest packages/<p>/tests --co -q`; the growth trigger reads
these): dojo 1810, labels 948, record 913, common 482, desk 338, dictionaries 247, and the
workspace `tests/` 116, which sum to 4854 (4839 passed plus 15 skipped). Test functions
(`grep -c 'def test_'`, parametrized cases once): record 573 in 23 files, dojo 554 in 33, labels
514 in 26, common 271 in 12, desk 151 in 7, dictionaries 117 in 7.

Slowest calls (parallel run): `record` `test_record_machine` (stateful, 14.7 s); `dojo`
`test_hostile_values_score_in_bounds_and_in_time[str100000]` (8.6 s); `record`
`test_one_large_document_costs_a_few_words_per_event[0]` and `[3]` (7.6 s and 7.3 s); `record`
`test_cli_output_never_holds_stored_content` (6.3 s). Each guards a stated R8 property (stateful
integrity, hostile-input bounds, streaming cost, no stored content in CLI output), so none is a
removal candidate on time alone.

Reading: the suite is about 3.5 times faster under `-n auto`, so it has no dominant serial
bottleneck; CI still runs serially (`AGENTS.md`, section 12), so turning on `-n auto` there is the
cheapest speed gain. Mutations tried: none in this entry (baseline only). Next review: one
package, starting with `labels` (it grew most with #20 and has the G2 and contracts work queued).
