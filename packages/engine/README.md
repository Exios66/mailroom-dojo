# mailroom-engine

The Mailroom engine (`mailroom_engine`, project 5, plan
`docs/plans/2026-12-02-engine-plan.md`): a multi-agent graph whose shape lives in one policy file (ADR-0013),
which names its thresholds and budgets by id in the threshold registry (decided by the owner on 2026-12-04, integration Q1; the registry file arrives after PR #61 merges:
`docs/plans/2026-12-03-design-integration.md`), nodes that pass typed handoffs, one provider-free model
client, and the run record as its only state. It imports `mailroom_common`,
`mailroom_dictionaries` and `mailroom_record` and nothing else of the workspace, and it has no
patch layer (ADR-0014).

Status: step E1, the scaffold. The package installs and its boundary test runs; it has no public
names yet. The policy schema and compiler are step E2.

## Install and test

From the workspace root (`make install` installs every package; this installs only the engine
and what it needs, editable, because the workspace packages are not published on PyPI):

```bash
python3 -m venv .venv && .venv/bin/pip install -e packages/common -e packages/dictionaries -e packages/record -e "packages/engine[dev]"
.venv/bin/python -m pytest packages/engine/tests -q
```

The test strategy is `docs/test-strategy-engine.md`: the tests that exist at E1, with their
mutation check, and the planned failure matrix for the compiler, the model client, replay,
the queue and the API.

## Rules worth knowing

- **Boundaries.** `tests/test_boundaries.py` fails on any import of `mailroom_dojo`,
  `mailroom_labels`, `mailroom_desk` or `mailroom_launcher` (dynamic imports included), and
  `scripts/check_boundaries.py` (`make boundaries`) holds the engine's row in the workspace
  table.
- **No patch layer.** `scripts/check_no_patch_layer.py` (`make no-patch-layer`) scans every
  package's `src/` for runtime monkeypatching (G1) and for modules named like a hotfix or a
  patch (G2). An engine finding is never allowlisted: fix the node that owns the behaviour,
  with a test.
- **Tuning is configuration.** Classes, thresholds, routes, prompts and models live in
  `config/`, never in this package's code.
