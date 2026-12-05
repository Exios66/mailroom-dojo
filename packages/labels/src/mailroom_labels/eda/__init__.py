"""Label EDA: profile the counted labels of any label revision, for every document class.

The analyses behind ``docs/notebooks/label-eda/label-eda.ipynb`` and the dated digest that
``packages/labels/scripts/label_eda_report.py`` writes (``docs/reports/labels/label-eda-<date>``).
Standard library only, on top of this package; every function returns plain dicts and lists so a
notebook can render them, and every output is counts, shares, field names, ids, hashes and value
tokens, never document, span or answer text.

- ``data``: load a revision (a named label set, one snapshot, or a list of snapshots), refusing
  the sets the evidence rules leave out of every count (``HeldOutRefused``);
- ``config``: the EDA settings, ``config/clients/<client>/label-eda.yaml``;
- ``profiling``: shape and grain, segments, the per-field profile with completeness bands and
  quality flags, per-subclass presence;
- ``cooccurrence``: presence pairs (phi, lift), average-linkage clusters, phi inside subclasses;
- ``clauses``: CUAD clause presence, MAUD deal points with Cramer's V, subclass profiles and the
  core test;
- ``families``: the derivation's family and subclass-add uniting rules on the counted labels;
- ``review``: the revision catalog, a diff of two revisions, planning (and, on request, writing)
  a new label set from a base, and the commands that rebuild or derive a snapshot;
- ``digest``: every analysis for every class as one report, and its Markdown.
"""

from mailroom_labels.eda.data import EdaData, EdaRow, HeldOutRefused, client_paths, find_root, load_revision

__all__ = ["EdaData", "EdaRow", "HeldOutRefused", "client_paths", "find_root", "load_revision"]
