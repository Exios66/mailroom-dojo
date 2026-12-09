# config/policies/

Routing policies for the engine: one file per policy, plus the toggle registry. A policy is the
whole graph (ADR-0013): its nodes, the entry route, each node's conditional route or plain edge,
the ordered rules of each route, the budgets that apply and the toggles it switches. The engine
compiles it at load and will store its hash on every run (with the run header writer, a later
engine step); `mailroom-engine graph --policy <name>` draws the graph from the same file.

| File | What it is |
|:--|:--|
| `legacy.yaml` | The `legacy` policy. Step E2 skeleton: the vendored llm-mailroom route table only (nodes, destinations and plain edges), held equal to a committed capture by `packages/engine/tests/test_legacy_topology.py`. Its pin is provisional until the owner answers the engine plan's open question 1. Step E7 adds the rules and makes it runnable |
| `toggles.yaml` | The toggle registry (guardrails G5 to G7): every policy key that switches a behaviour on or off, with its owner, expiry, nodes and test; the caps on live experiments. Empty today |

## Rules

- **Schema `mailroom.policy/v1`.** The shape, every key and every refusal are in
  `packages/engine/src/mailroom_engine/policy/schema.py` and `compiler.py`. A file's `name`
  equals its stem.
- **No numbers** (guardrail G11). A rule compares a handoff field with a registry id from
  `config/thresholds.yaml`, never with a literal; budgets name registry ids too.
- **No provider, model or backend** (R5, G9): those live in the run spec and the client
  profile. Such a key is refused, and a test scans these files for provider and model names.
- **Every route into the review node names its review cause** (HF-036), from the
  `review_causes` dictionary; a cause that reads the labels (family `oracle`) is refused.
- **A toggle is declared before it is used**, with an owner's initials, an expiry and a test
  that runs both states. An expired experiment fails the build; a promoted toggle's key is
  deleted from every policy (G6).
- A policy is configuration: change it by review, never at run time. There is no way to add a
  rule from code.

Check a policy with `.venv/bin/mailroom-engine check --policy <name>` and draw it with
`.venv/bin/mailroom-engine graph --policy <name>` (from the workspace root).
