"""mailroom_launcher: the one ``mailroom`` command over every package (ADR-0025).

Today it holds the command registry (:mod:`.registry`), the ``mailroom.cli/v1`` envelope and
exit codes (:mod:`.envelope`), the person-only gate (:mod:`.gate`), the live surface check and
generated reference (:mod:`.surface`) and the command line (:mod:`.cli`). Run specs, preflight,
the spend gate and the backends follow (``docs/plans/2026-12-10-live-run-launcher-design.md``).
"""

__all__: list[str] = []
