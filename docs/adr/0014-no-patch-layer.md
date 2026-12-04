# ADR-0014: No patch layer

**Status:** Proposed
**Date:** 2026-12-02
**Deciders:** JJB (request: make sure the old stack's hotfix pile-up can never happen in this
workspace)
**Design:** [`2026-12-02-engine-plan.md`](../plans/2026-12-02-engine-plan.md)
**Related:** [`2026-12-03-design-integration.md`](../plans/2026-12-03-design-integration.md)

## Context

The old stack ran a vendored llm-mailroom graph with fixes installed over it at run time. By
2026-12-02 the sandbox carried 54 runtime vendor hotfixes and 28 scoring hotfixes (engine plan,
`docs/plans/2026-12-02-engine-plan.md`, section 1). Each was a wrapper put over another module's
function after import. What that cost:

- **Wrappers stacked on the same function.** Seven hotfixes target
  `CompletenessJudge.judge_completeness` and six target `routing.after_arbiter`. Each wrapper
  saw whatever the previous one returned, so a change to one changed the meaning of the others,
  and no single place said what the function did.
- **Install-order dependence.** The behaviour depended on which hotfixes were installed and in
  what order. Code that bound a target before the installer ran (`from x import f`) kept the
  unpatched function; code that looked it up later got the patched one.
- **Toggles were never retired.** Six hotfixes stayed in the code switched off, and two (HF-030
  and HF-049), which no runnable run config turned on, were only removed by a later
  consolidation. Nothing forced a switch to be promoted or deleted.
- **Rewritten prompts.** One hotfix (HF-016) rewrote prompt text after it was rendered, so the
  recorded prompt was not the one sent.

The engine plan gives every one of those behaviours a native home (a policy rule, a node's own
code, a prompt or configuration) and lists the rules that keep it that way: guardrails G1 to
G10 in its section 2.

## Decision

There is no layer that patches workspace code at run time. A behaviour change is a change to the
code or configuration that owns the behaviour, with a test.

What enforces it (engine plan, section 2):

| # | Rule | Enforced by |
|---|---|---|
| G1 | No runtime monkeypatching: no assignment to an attribute of an imported module or class, no `setattr` or `object.__setattr__` on anything but `self` in its own class, no write to `sys.modules`, no `importlib.reload`, no `unittest.mock` in package source | `scripts/check_no_patch_layer.py` over every `packages/*/src/`, in `make check` (`make no-patch-layer`); a symlink under a scanned root is reported too, and an unreadable input or a tree with no package `src/` exits 2 instead of passing |
| G2 | No module or package whose name has the word hotfix, patch, monkeypatch, override or shim (or a plural) in it, split on `_`, `-`, digits and camelCase (`vendor_hotfixes.py` is refused, `dispatch.py` is not) | the same script |
| G3 | Registries close before the first document; engine source never passes `replace=True` | a registry test and a scan (planned, E2 and E3) |
| G4 | Routing is data (ADR-0013): no Python router per node, no runtime rule registry | compiler and public-surface tests (planned, E2) |
| G5 | Every toggle has an owner, a test and an expiry, in `config/policies/toggles.yaml` | registry tests; an expired experimental toggle fails the build (planned, E2) |
| G6 | Promotion deletes the toggle | the registry test (planned, E2) |
| G7 | A ratchet on live experiments: at most `max_experimental` toggles, at most 3 per node | the registry test; raising the cap needs an owner-approved ADR (planned, E2) |
| G8 | Prompts are files, rendered once; the bytes sent are the bytes whose hash is recorded | the fake-backend hash test (planned, E4) |
| G9 | Policies are closed and provider-free | schema tests and the name scan (planned, E2) |
| G10 | A fix is a code change with a test, in the node that owns it | the review checklist, backed by G1 and G2 |

The scan reads source and never runs it. Package tests are not scanned: they may use
`unittest.mock` and pytest's `monkeypatch`. An exception is possible only through
`scripts/no_patch_layer_allow.txt`: one line per finding, with its reason; an entry that no
longer matches a finding fails the scan. The first entries are five writes to object instances
(log records, a logging handler, a freshly built frozen table) in `common` and `dojo`; none
changes a module, a class or a function. An engine finding is never allowlisted.

What to do instead:

- **A bug in a node:** fix the node, with a regression test that fails before the fix.
- **A behaviour an experiment wants:** a policy option declared as a toggle under G5, with an
  owner, a test that runs both states and an expiry. At the expiry it is promoted (G6: the
  behaviour becomes unconditional and the key is deleted) or removed.
- **A threshold or budget:** a policy value (ADR-0013), not code.
- **A prompt change:** a new prompt file or variant in `config/prompts/` (planned), never
  text rewritten in code.
- **A fix the old stack needs:** made in the old repositories, which keep shipping the 0.30
  line until cutover; never patched from here.

## Options considered

### A. No patch layer, enforced by a scan and registry tests (chosen)
**Pros:** each behaviour has one owner and one test; what runs is what the source and the
policy say; a switch cannot outlive its expiry. **Cons:** an urgent fix has to go through the
owning node, its test and review, even for a one-off experiment.

### B. A sanctioned hotfix module with a registry and fingerprints (the sandbox's approach)
**Pros:** fast to add; the target code stays untouched. **Cons:** exactly the history above:
stacked wrappers, install-order dependence, toggles that are never retired, and a recorded
configuration that does not say what ran.

### C. Rely on review alone
**Pros:** no tooling. **Cons:** the sandbox had review too; a wrapper looks small in a diff, and
the cost only shows once several stack on one function.

## Consequences

- Easier: reading a node tells you what it does; a run's policy, threshold registry and fitted
  hashes (ADR-0013) and its code version say what ran; old runs stay reproducible from the
  record.
- Harder: experiments have to be expressed as policy options and pay the toggle bookkeeping;
  some legitimate dynamic code (a `setattr` on an instance) needs an allowlist line with a
  reason.
- The scan is a guard against accidents, not a proof: code that builds an attribute name and
  writes it through an alias the scan does not follow can slip past it. G10 (review) is the
  backstop.
- The Dojo can adopt G1 to G3 unchanged for its scoring code; proposing that is a follow-up for
  the Dojo thread.
- Revisit when: a finding the scan reports is a legitimate pattern that recurs often enough
  that allowlist lines become noise; narrow the rule with a test, never by deleting the check.

## Action items

1. [x] E1: `scripts/check_no_patch_layer.py` (G1, G2) with positive and negative controls, in
   `make check`.
2. [ ] E1 follow-up: run `make no-patch-layer` in the CircleCI `lint` job, where the other
   `make check` gates run (a `.circleci/` change, governance review).
3. [ ] E2: the toggle registry and its tests (G5 to G7); the `replace=True` scan (G3).
4. [ ] E4: the prompt hash test (G8).
