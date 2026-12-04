# Test suite upkeep: effective, fast, no bloat

The test suite is how this repository proves a run is scored correctly, so every test has to
earn its place. A test is kept because it guards a named behaviour or a named regression, not
because it raises a count. This rule binds every agent that writes, changes or reviews tests.
It sharpens `AGENTS.md`, section 6 (R8), and does not loosen anything there.

## The bar for a test

A test belongs in the suite only when all of these hold:

1. **It names what it guards.** The test name or a one-line docstring says the behaviour,
   invariant or regression it protects ("refuses a forked chain", "ties go to the higher
   cutoff", "regression: held-out rows fed the fit"). A regression test names the bug or
   the PR that fixed it.
2. **It can fail for that reason.** A deliberate mutation of the guarded behaviour turns it
   red (R8). A test no plausible bug can break is deleted, not kept as decoration.
3. **It is not already covered.** Before adding a test, look for one that already fails on
   the same mutation. Extend it, or turn a family of near-identical cases into one
   `pytest.mark.parametrize` table or one `hypothesis` property, rather than adding another
   copy.
4. **It tests behaviour, not structure.** No tests that restate the implementation's
   branching, assert a mock was called without checking its inputs, pin private helpers
   that have no contract, or check a constant equals itself.
5. **It is cheap for what it buys.** Real files, processes and injected faults are
   expected (R8), but sleeps, wall-clock timing, network and needless large fixtures are
   not. A slow test that guards a critical path is fine; give it a reason and keep it.

**Protect first, in this order:** the record's integrity (hash chains, seals, append-only
writes), scores and gate numbers (anything the Dojo reports), label tiers and snapshots,
the governance guards, then everything else. A critical regression always gets a test, in
the PR that fixes it.

## Every PR that touches tests

- Each new test meets the bar above; the PR's evidence names the mutation that turned it red.
- A PR that adds many tests says in its blast map why each group exists. Ten tests for one
  behaviour is a smell: one table or one property usually does.
- Deleting a redundant or ineffective test is welcome, in its own commit, with the reason
  and the test that still covers the behaviour (or "no behaviour guarded"). Never delete a
  test to get green: that is a red gate (`.claude/rules/pr-flow.md`, step 1).
- The pre-PR review checks this (checklist item 12 in `.claude/agents/pre-pr-reviewer.md`).

## The regular suite review

**When:** at least once a week while work is active, and whenever a package's suite grows
by more than about 20% or its wall time by more than about 25% since the last entry in
`docs/test-suite-log.md`. One package per review is enough; rotate.

**How** (code mode, `.claude/rules/code-mode.md`; read-only until the findings are agreed):

1. **Speed.** Run the package's suite with `--durations=15`, serially and under `-n auto`.
   Record both wall times and the slowest tests. A test that dominates the suite needs a
   reason or a cheaper fixture; a suite that does not speed up under `-n auto` has a
   shared bottleneck (one huge fixture, a lock, a serial resource) worth finding.
2. **Effectiveness.** Pick the guarded behaviours listed in the package's
   `docs/test-strategy-<package>.md`. For each, apply one deliberate mutation and check
   that at least one test goes red. A mutation that nothing catches is a gap: write the
   test. Restore every mutation; never commit one.
3. **Bloat.** List candidates: tests that failed on no mutation you tried, near-duplicates
   (same calls, different literals), tests of private helpers with no contract, and
   fixtures used once. A sampled mutation that a test survives does not make it redundant:
   read the behaviour it names (bar item 1) and check that another test covers it. Fold or
   parametrize near-duplicates; delete a test only when no named behaviour is lost (bar
   item 2), each with its reason.
4. **Quality.** Check the order-leak rules (`AGENTS.md`, section 6): no state left behind,
   `tmp_path` only, dependencies resolved at call time, deterministic parametrize ids.
5. **Record it.** Append an entry to `docs/test-suite-log.md` (date, package, commit,
   test count, serial and parallel wall time, the three slowest tests, mutations tried and
   caught, tests added or removed and why). Fixes go in their own PR under the normal flow.

Numbers in the log come from commands that ran on a named commit (`.claude/rules/
evidence-contract.md`); never estimate them.
