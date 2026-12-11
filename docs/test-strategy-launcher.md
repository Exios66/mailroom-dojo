# Test strategy: `mailroom_launcher` (tracker #75)

What the launcher must prove, how each claim is tested and where the test lives. The decisions
are ADR-0025 (one `mailroom` command, effect classes, the gate) and ADR-0029 (live runs start
through a sandbox bridge); the build steps are in
`docs/plans/2026-12-10-live-run-launcher-design.md`. The workspace rules are `AGENTS.md`,
section 6 (R8), and `.claude/rules/test-suite-upkeep.md`.

This file was written at step C1 (LR1). The C1 section describes tests that exist today; each
later step adds its own section with its mutation evidence.

## Principles

- **The gate fails closed.** A person-only effect (`spend`, `write-config`, `hosted-write`,
  `destructive`) is refused to a caller with no terminal. Anything the gate cannot read
  (an unknown command, an unparseable argument list, an unreadable target) is refused or
  keeps the higher effect class, never guessed lower.
- **The parser decides, not the raw tokens.** Variant flags that lower the class and a
  destructive command's target are read by the command's own parser, because a token can be
  another option's value.
- **No real model call and no paid path in any test.** C1 has no spend command.

## C1: the registry, the gate and the surface check

| Guarded behaviour | Test | Mutation shown red |
|:--|:--|:--|
| Exactly the four person-only effects are refused without a terminal | `test_gate.py::test_without_a_terminal_exactly_the_person_only_effects_are_refused` | dropping `destructive` from `GATED_EFFECTS` (6 red) |
| A person types a destructive target back; end of input is a refusal | `test_gate.py`, `test_cli.py::test_a_person_must_type_the_target_of_a_destructive_command`, `test_end_of_input_at_the_confirmation_prompt_is_a_refusal` | the same mutation; removing the `EOFError` catch |
| The registry refuses inconsistent data (missing effect, duplicates, gateway tool on a person-only effect, group that is also a leaf) | `test_registry.py::test_an_inconsistent_registry_is_refused_naming_the_problem` | giving `effect` a default (`missing-effect` red) |
| A lowering variant counts only when parsed; a raising one counts as a raw token | `test_registry.py::test_a_variant_flag_sets_the_effect_of_that_invocation`, `test_cli.py::test_regression_a_lowering_flag_as_an_option_value_does_not_lower_the_gate` | the pre-fix raw-token rule (red) |
| Help never carries a command past the gate | `test_cli.py::test_regression_a_help_token_as_an_option_value_cannot_skip_the_gate` | the pre-fix help short-circuit (red) |
| An unregistered command or group never runs, and its refusal carries no argv values | `test_cli.py::test_a_command_the_registry_does_not_list_never_runs`, `test_a_live_group_with_no_registry_entries_never_runs` | the pre-fix registry-only group list (red) |
| A broken pipe exits 141, a refusal printed to it too | `test_cli.py::test_a_reader_that_goes_away_exits_141`, `test_regression_a_json_refusal_to_a_closed_reader_exits_141` | the pre-fix `BrokenPipeError` handler after click (red); `_ReaderGone` as a plain `Exception` (the mounted-record case goes red) |
| `commands reference` replaces only a reference it generated, and keeps each purpose in one table cell | `test_cli.py::test_regression_reference_never_overwrites_a_file_it_did_not_generate`, `test_registry.py::test_regression_a_purpose_with_a_pipe_or_newline_keeps_its_table_row` | the pre-fix unconditional write and raw purpose (both red) |
| `commands check` fails on an unregistered command, a missing built command, a planned command that exists and a stale reference | `test_cli.py::test_check_names_a_built_entry_with_no_command_and_a_command_with_no_entry`, `test_check_fails_on_a_planned_entry_that_exists_and_on_a_stale_reference` | `built_but_planned=()` (1 red); skipping the reference comparison (1 red) |
| The launcher imports only workspace packages and never the sandbox | `test_boundaries.py` | the planted import (positive control) |
