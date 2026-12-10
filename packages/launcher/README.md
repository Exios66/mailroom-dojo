# mailroom-launcher

The Mailroom launcher (`mailroom_launcher`, project 6): one `mailroom` command over every package
(ADR-0025), and later the run specs, preflight, spend gate and backends that start live runs
(`docs/plans/2026-12-10-live-run-launcher-design.md`, ADR-0029). It is the only package that may
import every other workspace package (`scripts/check_boundaries.py`, row `launcher`), and it never
imports the sandbox: the planned sandbox bridge reaches it only through its command line.

Status: step C1 of tracker #75. The `mailroom` entry point mounts `mailroom-record`,
`mailroom-labels` and `mailroom-dojo` unchanged, and adds the `commands` group over the command
registry `config/commands/registry.v1.yaml`. Every invocation is resolved to its registry entry
and gated before it runs. Nothing here starts a model call yet; the `run` and `score` groups are
registered as `planned`.

## What the command does

```bash
mailroom commands list [--group <group>] [--json]   # every registered command, its effect class and status
mailroom commands show <words ...> [--json]         # one entry: owner, effect, variants, output schema, gateway tool
mailroom commands check [--json]                    # the registry against the live commands and the reference; exit 1 on a difference
mailroom commands reference [--check] [--out <path>]   # write (or compare) docs/cli-reference.md
mailroom record ... | mailroom labels ... | mailroom dojo ...   # the packages' own commands, gated by the registry
```

- **One effect class per command** (`read`, `network-read`, `write-local`, `spend`,
  `write-config`, `hosted-write`, `destructive`); a variant flag such as `--check` changes it for
  that call (`dojo fit` is `write-config`, `dojo fit --check` is `read`).
- **The gate.** `spend`, `write-config`, `hosted-write` and `destructive` are for a person. A call
  with no terminal on stdin, or with `MAILROOM_NONINTERACTIVE` set, is refused with exit 3 before
  the command runs. A person at a terminal types a destructive command's target back (as the
  command's own parser reads it). `spend` and `hosted-write` stay refused until their gates are
  built (C3, C4). A group followed by anything that is not a registered command never runs, so an
  option put before the command's name cannot skip the gate; a live command or group with no
  registry entry never runs either. The gate reads variant flags and the target as the command's
  own parser reads them, so a flag given as another option's value can neither lower the effect
  nor hide the target, and a help request reaches the parser with only the command's leading
  words. The registry's path is fixed (no environment override). The gate covers the `mailroom`
  command only: the packages' own entry points (`mailroom-record`, `mailroom-labels`,
  `mailroom-dojo`, `mailroom-engine`) stay ungated until the agent permission lists deny them
  (ADR-0025, decision 2).
- **`--json`** on a launcher command prints one `mailroom.cli/v1` envelope (command, `ok`,
  effect, data, errors, the registry hash). A refusal prints the envelope too when `--json` is
  given. Mounted commands keep their packages' own output for now (`output: package-native` in
  the registry).
- **Exit codes:** 0 done, 1 a check or operation failed, 2 a usage error (a planned command
  included), 3 refused by a gate, 141 the reader went away.

## Modules

| Module | What it owns |
|:--|:--|
| `mailroom_launcher.registry` | The registry model (`mailroom.commands/v1`), `load_registry`, `resolve` (the longest registered name before the first option) and `effective_effect` |
| `mailroom_launcher.gate` | `is_interactive` and `check_gate`: who may run each effect class |
| `mailroom_launcher.envelope` | The `mailroom.cli/v1` envelope, its error rows and the exit codes |
| `mailroom_launcher.surface` | The live command surface (Typer tree, and the Dojo's argparse parser), its comparison with the registry, and the generated reference |
| `mailroom_launcher.cli` | The `mailroom` app, the mounts, the `commands` group and `main` |

`docs/cli-reference.md` is generated from the registry (`mailroom commands reference`); never
edit it by hand.

## Install and test

From the workspace root (`make install` installs every package; this installs only the launcher
and what it needs, editable, because the workspace packages are not published on PyPI):

```bash
python3 -m venv .venv && .venv/bin/pip install -e packages/common -e packages/dictionaries -e "packages/record[analysis]" -e packages/labels -e packages/dojo -e "packages/launcher[dev]"
.venv/bin/python -m pytest packages/launcher/tests -q
.venv/bin/mailroom commands check
```

## Not built yet

The `run` group (spec, preflight, probe, estimate, start, status, resume, cancel, list), the
`score` and `contracts` groups, the `mailroom.cli/v1` envelope around mounted commands, the agent
permission lists generated from the registry, and the check against the sandbox's command groups
(ADR-0025, decision 7) are later steps on #75. The engine's command line (`mailroom-engine graph`
and `check`) is not mounted yet: it joins as `mailroom engine …` with the run group (C3), once the
launcher depends on the engine. The package has no `scripts/` folder: it has no scripts yet.
