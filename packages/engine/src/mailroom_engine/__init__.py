"""mailroom_engine: the Mailroom engine (project 5, plan ``docs/plans/2026-12-02-engine-plan.md``).

A multi-agent graph whose shape, thresholds and budgets live in one policy file (ADR-0013),
with the run record as its only state. This package imports ``mailroom_common``,
``mailroom_dictionaries`` and ``mailroom_record`` and nothing else of the workspace (a test
enforces it), and has no patch layer (ADR-0014, ``scripts/check_no_patch_layer.py``).

Step E1 is the scaffold: no public names yet. The policy compiler arrives with step E2.
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__: list[str] = []
