# The `mailroom` command reference

Generated from `config/commands/registry.v1.yaml` by `mailroom commands reference`; do not
edit by hand. `mailroom commands reference --check` fails when this file is out of date.
Each command declares one effect class (ADR-0025, decision 2); a variant flag changes it.

Registry hash: `9416145ebb436a7ffd76c92b7fcaf19d044fc3ade9628c47057be5c668719a3f`

## `commands`

| Command | Effect | Status | Owner | Gateway tool | Purpose |
|:--|:--|:--|:--|:--|:--|
| `mailroom commands check` | `read` | built | launcher |  | Compare the registry with the commands that exist; exit 1 on any difference. |
| `mailroom commands list` | `read` | built | launcher |  | List the registered commands with their effect class and status. |
| `mailroom commands reference` | `write-local`; `--check`: `read` | built | launcher |  | Write the generated command reference, or with --check compare it and write nothing. |
| `mailroom commands show` | `read` | built | launcher |  | Show one registered command: owner, effect, variants, output schema, gateway tool. |

## `contracts`

| Command | Effect | Status | Owner | Gateway tool | Purpose |
|:--|:--|:--|:--|:--|:--|
| `mailroom contracts check` | `read` | planned | launcher | `contracts_check_run` | Check a stored run against its stage contracts. |
| `mailroom contracts list` | `read` | planned | launcher | `contracts_list` | List the stage contract lineages. |

## `dojo`

| Command | Effect | Status | Owner | Gateway tool | Purpose |
|:--|:--|:--|:--|:--|:--|
| `mailroom dojo fit` | `write-config`; `--check`: `read` | built | dojo |  | Fit the registry's cutoffs and write the fitted file, or with --check name moved inputs. |
| `mailroom dojo intake-classifier diagnose` | `read`; `--out`: `write-local` | built | dojo |  | Score the intake classifier on one split. |
| `mailroom dojo intake-classifier disagree` | `read`; `--out`: `write-local` | built | dojo |  | Flag where the intake classifier disagrees with a sorter run. |
| `mailroom dojo intake-classifier train` | `write-local` | built | dojo |  | Train the offline intake classifier on pool and calibration. |

## `labels`

| Command | Effect | Status | Owner | Gateway tool | Purpose |
|:--|:--|:--|:--|:--|:--|
| `mailroom labels check-full-spans` | `read` | built | labels |  | Re-derive every concise excerpt from its full span pointer. |
| `mailroom labels coverage` | `write-local` | built | labels |  | Verify, then write the label coverage report. |
| `mailroom labels evidence` | `write-local` | built | labels |  | Write the field evidence report. |
| `mailroom labels import-hub` | `write-config`; `--check`: `read` | built | labels |  | Import the Hub ground_truth config as a label snapshot. |
| `mailroom labels import-interim` | `write-config`; `--check`: `read` | built | labels |  | Import the sandbox interim overlay as a label snapshot. |
| `mailroom labels import-near-gold` | `write-config`; `--check`: `read` | built | labels |  | Import the sandbox near-gold overlay as a label snapshot. |
| `mailroom labels import-review` | `write-config`; `--check`: `read` | built | labels |  | Import review decisions as a label snapshot. |
| `mailroom labels import-splits` | `write-config`; `--check`: `read` | built | labels |  | Import split assignments. |
| `mailroom labels import-subclass-corrections` | `write-config`; `--check`: `read` | built | labels |  | Import reviewed subclass corrections as a label snapshot. |
| `mailroom labels verify` | `read` | built | labels |  | Check label snapshots. |

## `record`

| Command | Effect | Status | Owner | Gateway tool | Purpose |
|:--|:--|:--|:--|:--|:--|
| `mailroom record audit sandbox-run` | `read` | built | record |  | Report which routing inputs a sandbox run folder carries. |
| `mailroom record import sandbox-run` | `write-local` | built | record |  | Import a sandbox run folder into the store. |
| `mailroom record pack` | `write-local` | built | record |  | Pack a sealed run and the blobs it names into a new archive. |
| `mailroom record prune` | `destructive` | built | record |  | Remove a packed run's segments and seals and the blobs no other run names. |
| `mailroom record reindex` | `write-local` | built | record |  | Rebuild the store's index from the log. |
| `mailroom record seal` | `write-local` | built | record |  | Seal every flushed event of a run not yet sealed. |
| `mailroom record trace doc` | `read` | built | record |  | Every run that touched a document, with its steps and version chain in each. |
| `mailroom record trace run` | `read` | built | record |  | Every document of a run: nodes visited, attempts, last decision and cause, review. |
| `mailroom record unpack` | `write-local` | built | record |  | Restore a packed run under the store root after checking it whole. |
| `mailroom record verify` | `read` | built | record |  | Verify a run's chains, seals, column files and blobs. |
| `mailroom record versions` | `read` | built | record |  | A document's version chain in one run. |

## `run`

| Command | Effect | Status | Owner | Gateway tool | Purpose |
|:--|:--|:--|:--|:--|:--|
| `mailroom run cancel` | `write-local` | planned | launcher |  | Stop a run after the current document and checkpoint it. |
| `mailroom run estimate` | `read` | planned | launcher |  | The expected cost from the price sheet and the draw size. |
| `mailroom run list` | `read` | planned | launcher | `runs_list` | The runs in a store and their states. |
| `mailroom run preflight` | `read` | planned | launcher | `run_preflight` | Run every offline check and return the receipt hash run start recomputes. |
| `mailroom run probe` | `network-read` | planned | launcher |  | Check the provider key and catalogue prices over the network. |
| `mailroom run resume` | `spend` | planned | launcher | `run_resume` | Continue an interrupted run from its checkpoint under the original lock. |
| `mailroom run spec check` | `read` | planned | launcher |  | Validate a run spec and print its hash. |
| `mailroom run spec derive` | `write-local` | planned | launcher |  | Write a new run spec from a base with one setting changed (ADR-0025, decision 6). |
| `mailroom run start` | `spend` | planned | launcher | `run_start` | Pass the spend gate with a person's initials, then execute the run. |
| `mailroom run status` | `read` | planned | launcher | `run_status` | Progress, errors and spend for a run. |

## `score`

| Command | Effect | Status | Owner | Gateway tool | Purpose |
|:--|:--|:--|:--|:--|:--|
| `mailroom score compare` | `read` | planned | dojo | `score_compare` | Compare two runs paired by document (Dojo D7, #51). |
| `mailroom score run` | `read` | planned | dojo | `score_run` | Score a run with the stage contract checker (Dojo score_run, #48). |
