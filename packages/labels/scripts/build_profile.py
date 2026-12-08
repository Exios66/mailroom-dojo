"""Generate ``config/clients/mailroom-dataset/profile.yaml`` from its sources. Never edit
the profile by hand: change a source (or the tables below) and re-run this script.

Sources (all local, read-only):

- the EDA field registry ``src/mailroom_eda/labeling/fields.yaml`` (classes, specialists,
  fields, Dojo field types, closed vocabularies) and its Dojo snapshot
  ``src/mailroom_eda/labeling/dojo_snapshot/dojo_schemas.json`` (``default_field_types``,
  which every registry type must equal, and ``corporate_subclass_schemas``, whose entity
  keys are corporate-record fields), at a recorded EDA commit;
- the Hub ``ground_truth`` parquet shards (verified against ``manifest.txt``), for the
  subclasses of every class and for the dataset's own labelled keys the registry does not
  name (``HUB_NATIVE_TYPES`` types them; an untyped one fails the build);
- the workspace's profile extensions (``--extensions``, default
  ``config/clients/mailroom-dataset/profile-extensions.yaml``): fields the registry lacks, each
  with its Dojo type and a reason. A field the registry, the Hub or the tables below already
  define is refused; the file's sha256 is recorded in the profile header;
- optionally, overlay or review snapshot directories (``--covers``): every field they label
  must be in the profile, or the build fails.

The label precedence and the scorable statuses are fixed below (plan decision 1 and the
Task 2 decision on Claude audit decisions). A vocabulary the registry attaches to a list
field (``vocabulary_part``) is recorded as a comment only: the profile closes ``label``
fields alone.

    python packages/labels/scripts/build_profile.py --eda-dir <EDA checkout> \
        --eda-commit <40-hex> --hub-dir <fetch_hub.py output> \
        --covers labels/interim-2026-11-01 labels/near-gold-2026-11-17 labels/near-gold-2026-11-30-r4 \
        --out config/clients/mailroom-dataset/profile.yaml          # --check: compare only

Offline rebuild (no EDA checkout and no Hub download at hand)::

    python packages/labels/scripts/build_profile.py \
        --reuse-sources config/clients/mailroom-dataset/profile.yaml \
        --out config/clients/mailroom-dataset/profile.yaml                # --check: compare only

copies the sourced sections (``dataset``, ``vocabularies``, ``classes``) of an earlier generated
profile byte for byte and recomputes only the code tables below. The classes keep the extension
fields of that build and its ``# Extensions:`` header line; an edited extension file needs a
full build. Its header says so and names
the sha256 of the reused sections' YAML text; the source hashes are not re-verified, so run a
full build from the sources (and ``--check`` it) the next time they are available.

``manifest.txt`` and the ground_truth shards must carry the sha256 pinned for the dataset
revision in ``--pins`` (default ``config/clients/mailroom-dataset/hub-revisions.yaml``).
Exit 0: written (or identical under ``--check``); 1: a source problem or a difference; 2: usage.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml

from mailroom_labels.errors import ProfileError
from mailroom_labels.importers.common import ImportRefused
from mailroom_labels.importers.hub import SPLITS, load_hub_pins, parse_dataset_manifest, shard_path
from mailroom_labels.profile import ClientProfile, is_field_type, load_unique_yaml, parse_profile
from mailroom_labels.snapshot import load_snapshot

CLIENT = "mailroom-dataset"
DATASET = {
    "repository": "Lucius-Morningstar/mailroom-dataset",
    "revision": "ccd040f6a1b6b414bdefd161cdc622b68f6dacf8",
}
EDA_REPOSITORY = "Exios66/Mailroom-Corpus-EDA"
FIELDS_YAML = "src/mailroom_eda/labeling/fields.yaml"
DOJO_SCHEMAS = "src/mailroom_eda/labeling/dojo_snapshot/dojo_schemas.json"
EXTENSIONS_SCHEMA = "mailroom-labels/profile-extensions/v1"
DEFAULT_EXTENSIONS = Path("config/clients/mailroom-dataset/profile-extensions.yaml")
EXTENSIONS_HEADER = "# Extensions: "

#: Highest first. Gold gate decisions (review:gold) outrank everything; the Claude Opus audit
#: decisions (review:near_gold) outrank interim gap_fill / derived, a Hub absence and
#: near_gold, never a populated Hub value or an interim correction (Task 2 decision,
#: 2026-11-18). The staged overlay cut (staged, rc.19) sits just above hub and below
#: review:gold and interim:correction (ADR-0011); the older ranks keep their order. Interim
#: fills replace a Hub absence (hub:absent) as the sandbox's apply_overlay does; near_gold
#: labels never do (apply_near_gold). An exact transformed label (transformed:exact, from MAUD
#: answers and CUAD annotations; ADR-0017) sits just above staged and below interim:correction,
#: absences included; a heuristic one (transformed:heuristic) is last, below near_gold, until
#: the rank evaluation and the owner's decision move it.
PRECEDENCE = [
    "review:gold",
    "interim:correction",
    "transformed:exact",
    "staged",
    "hub",
    "review:near_gold",
    "interim:gap_fill",
    "interim:derived",
    "hub:absent",
    "near_gold",
    "transformed:heuristic",
]
SCORABLE_STATUSES = [
    "hub",
    "interim",
    "near_gold",
    "gold",
    "staged",
    "transformed_exact",
    "transformed_heuristic",
]
#: Label tiers (ADR-0011): every status word in exactly one. Silver is a tier, not a status.
TIERS = {
    "gold": ["gold"],
    "ground_truth": ["hub", "transformed_exact"],
    "silver": ["interim", "near_gold", "staged", "transformed_heuristic"],
}
#: The pre-gate review snapshots (snapshot id -> manifest hash) whose v1 human decisions read
#: as gold ``legacy_human`` (ADR-0011): the committed owner desk decisions made before the gold
#: gate. Any other review is gold only through a signed gate round. Never add a snapshot
#: imported after the gate existed.
LEGACY_GOLD_REVIEWS = {
    "gold-review-2026-11-18-r2": "4e8266d64f0d95259bfe42d4134937bbdb90e510331474657ff7ccdfd8be52f2",
}

#: Top-level profile keys copied from the sources (``--reuse-sources`` copies them as they are)
#: and the ones this script's tables fill.
SOURCED_KEYS = ("dataset", "vocabularies", "classes")
CODE_TABLE_KEYS = ("precedence", "scorable_statuses", "tiers", "legacy_gold_reviews")

GENERATED_LINE = "# GENERATED by packages/labels/scripts/build_profile.py: do not edit by hand."
PRECEDENCE_COMMENT = (
    "# Precedence: gold gate decisions (review:gold) first, then interim corrections, then exact",
    "# transformed labels (transformed:exact, MAUD and CUAD, absences included), then the staged",
    "# overlay cut (staged), just above the Hub; Claude audit decisions (review:near_gold)",
    "# outrank interim gap_fill/derived, a Hub absence and near_gold, never a populated Hub value",
    "# or an interim correction; interim fills replace a Hub absence; heuristic transformed",
    "# labels (transformed:heuristic) come last.",
    "# Tiers: gold (signed gate rounds), ground_truth (the Hub, exact transformed labels),",
    "# silver (everything else).",
    "# legacy_gold_reviews: the pinned pre-gate review snapshots whose human decisions are gold.",
)

#: Keys the Hub labels (they carry a populated or documented-absent presence code) that the
#: EDA registry does not name, with their Dojo type. The CUAD and MAUD clause labels are the
#: experts' category -> spans objects, kept as the JSON text the Hub stores.
HUB_NATIVE_TYPES = {
    "content_topic": "label",
    "sentiment_label": "label",
    "cuad_clause_labels": "free_text",
    "maud_clause_labels": "free_text",
}
#: Fields the sandbox overlays label that neither the registry nor the Hub names.
OVERLAY_FIELDS = {
    "insurance_claim": {
        # interim `derived` label: the CMS source table, read from the row's own subclass
        # (sandbox interim_labels.CMS_TABLES, dojo issue #93).
        "cms_source_table": {"type": "label", "vocabulary": "cms_source_table"},
    },
}
OVERLAY_VOCABULARIES = {"cms_source_table": ["carrier", "inpatient", "outpatient", "pde"]}


class BuildError(Exception):
    pass


def load_extensions(text: str, name: str) -> dict[str, dict[str, dict[str, str]]]:
    """The extension fields of ``profile-extensions.yaml`` (``{class: {field: {type}}}``), after
    checking its shape: the schema line, a Dojo field type and a non-empty reason per field, no
    other key. ``name`` is the file name used in messages."""
    try:
        raw = load_unique_yaml(text)
    except yaml.YAMLError as exc:
        raise BuildError(f"{name}: {exc}") from exc
    if not isinstance(raw, dict) or set(raw) != {"schema", "classes"}:
        raise BuildError(f"{name}: top-level keys must be schema and classes")
    if raw["schema"] != EXTENSIONS_SCHEMA:
        raise BuildError(f"{name}: schema must be {EXTENSIONS_SCHEMA!r}")
    if not isinstance(raw["classes"], dict):
        raise BuildError(f"{name}: classes must be a mapping of class -> fields")
    out: dict[str, dict[str, dict[str, str]]] = {}
    problems: list[str] = []
    for cls, fields in raw["classes"].items():
        if not isinstance(fields, dict) or not fields:
            problems.append(f"{cls}: must map at least one field to its entry")
            continue
        for field, entry in fields.items():
            where = f"{cls}.{field}"
            if not isinstance(entry, dict) or set(entry) != {"type", "reason"}:
                problems.append(f"{where}: an entry has exactly the keys type and reason")
                continue
            if not is_field_type(entry["type"]):
                problems.append(f"{where}: type {entry['type']!r} is not a Dojo field type")
            if not isinstance(entry["reason"], str) or not entry["reason"].strip():
                problems.append(f"{where}: the reason must be non-empty text")
            out.setdefault(str(cls), {})[str(field)] = {"type": entry["type"]}
    if problems:
        raise BuildError(f"{name}: " + "; ".join(problems))
    return out


def _hub_rows(hub_dir: Path, pinned: dict[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The ground_truth rows, after checking manifest.txt and every shard against the hashes
    pinned for the dataset revision (``hub-revisions.yaml``) and manifest.txt itself: a
    self-consistent download of another revision is refused."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    # Each file is read once: the bytes hashed are the bytes parsed.
    manifest_bytes = (hub_dir / "manifest.txt").read_bytes()
    manifest_digest = sha256(manifest_bytes).hexdigest()
    if pinned.get("manifest.txt") != manifest_digest:
        raise BuildError(
            f"manifest.txt: sha256 {manifest_digest} is not the one pinned for {DATASET['revision']}"
        )
    listed = parse_dataset_manifest(manifest_bytes.decode("utf-8"))
    rows, files = [], []
    for split in SPLITS:
        rel = shard_path("ground_truth", split)
        shard = (hub_dir / rel).read_bytes()
        digest = sha256(shard).hexdigest()
        if listed.get(rel) != digest or pinned.get(rel) != digest:
            raise BuildError(f"{rel}: sha256 {digest} is not the one manifest.txt lists and the pins record")
        files.append({"path": rel, "sha256": digest})
        rows += pq.read_table(pa.BufferReader(shard)).to_pylist()
    return rows, files


def _hub_facts(rows: list[dict[str, Any]]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    subclasses: dict[str, set[str]] = defaultdict(set)
    labelled: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        cls = row["expected"]
        if row.get("expected_subclass"):
            subclasses[cls].add(row["expected_subclass"])
        gt = json.loads(row["gt_fields"]) if row.get("gt_fields") else {}
        presence = json.loads(gt.get("gt_presence") or "{}")
        for key, code in presence.items():
            if code in ("populated", "schema_documented_absence"):
                labelled[cls].add(key)
    return subclasses, labelled


def _check_covers(parsed: ClientProfile, covers: list[Path]) -> list[str]:
    """Every field a ``--covers`` snapshot labels must be in the profile."""
    problems: list[str] = []
    for directory in covers:
        snap = load_snapshot(directory)
        for raw in snap.rows():
            row = raw.data
            cls = row.get("doc_class")
            if snap.kind == "review":
                # A review row names a field but not its class: it must exist in some class.
                name = row.get("field")
                if isinstance(name, str) and not any(parsed.field_spec(c, name) for c in parsed.classes):
                    problems.append(f"{snap.snapshot_id}: {name} is in no class of the profile")
                continue
            names = row.get("fields") if snap.kind == "hub" else row.get("labels")
            for name in sorted(names or {}):
                if parsed.field_spec(cls, name) is None:
                    problems.append(f"{snap.snapshot_id}: {cls}.{name} is not in the profile")
    return problems


def _code_tables() -> dict[str, Any]:
    """The tables this script fixes, in the order they appear in the profile."""
    return {
        "precedence": PRECEDENCE,
        "scorable_statuses": SCORABLE_STATUSES,
        "tiers": TIERS,
        "legacy_gold_reviews": LEGACY_GOLD_REVIEWS,
    }


def build(
    eda_dir: Path,
    eda_commit: str,
    hub_dir: Path,
    covers: list[Path],
    pinned: dict[str, str],
    extensions: Path | None = None,
) -> str:
    extension_line = None
    added: dict[str, dict[str, dict[str, str]]] = {}
    if extensions is not None:
        ext_bytes = extensions.read_bytes()  # read once: hashed as parsed
        try:
            ext_text = ext_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise BuildError(f"{extensions.name}: not UTF-8: {exc}") from exc
        added = load_extensions(ext_text, extensions.name)
        extension_line = (
            f"{EXTENSIONS_HEADER}{extensions.name} sha256 {sha256(ext_bytes).hexdigest()} "
            "(workspace fields the registry lacks)."
        )
    fields_bytes = (eda_dir / FIELDS_YAML).read_bytes()  # read once: hashed below as parsed here
    try:
        registry = load_unique_yaml(fields_bytes.decode("utf-8"))
    except yaml.YAMLError as exc:  # a repeated field or class would silently replace the first
        raise BuildError(f"{FIELDS_YAML}: {exc}") from exc
    dojo_bytes = (eda_dir / DOJO_SCHEMAS).read_bytes()
    dojo = json.loads(dojo_bytes.decode("utf-8"))
    rows, hub_files = _hub_rows(hub_dir, pinned)
    subclasses, hub_labelled = _hub_facts(rows)
    problems: list[str] = []
    comments: list[str] = []

    vocabularies = {k: list(v) for k, v in sorted(registry["vocabularies"].items())}
    classes: dict[str, Any] = {}
    for cls, spec in sorted(registry["classes"].items()):
        default_types = dojo["default_field_types"].get(cls, {})
        fields: dict[str, dict[str, Any]] = {}
        for name, f in spec["fields"].items():
            if default_types.get(name) != f["type"]:
                problems.append(
                    f"{cls}.{name}: registry type {f['type']!r} != Dojo {default_types.get(name)!r}"
                )
            entry: dict[str, Any] = {"type": f["type"]}
            vocab = f.get("vocabulary")
            if vocab and f["type"] == "label":
                entry["vocabulary"] = vocab
            elif vocab:
                comments.append(
                    f"{cls}.{name}: registry vocabulary {vocab!r} ({f.get('vocabulary_part')}) "
                    f"applies to a {f['type']} field and is not enforced here"
                )
            fields[name] = entry
        if cls == "corporate_record":
            for sub, sub_spec in sorted(dojo["corporate_subclass_schemas"].items()):
                for ent in sub_spec.get("entities", []):
                    key, ftype = ent["key"], ent["type"]
                    if key in fields and fields[key]["type"] != ftype:
                        problems.append(
                            f"{cls}.{key}: subclass {sub} types it {ftype!r}, already {fields[key]['type']!r}"
                        )
                    fields.setdefault(key, {"type": ftype})
        for key in sorted(hub_labelled.get(cls, set()) - set(fields)):
            if key not in HUB_NATIVE_TYPES:
                problems.append(
                    f"{cls}.{key}: the Hub labels it but neither the registry nor HUB_NATIVE_TYPES types it"
                )
                continue
            fields[key] = {"type": HUB_NATIVE_TYPES[key]}
        for key, entry in OVERLAY_FIELDS.get(cls, {}).items():
            fields.setdefault(key, dict(entry))
        for key, entry in sorted(added.get(cls, {}).items()):
            if key in fields:
                problems.append(f"{cls}.{key}: the extension adds a field the profile already has; drop it")
                continue
            fields[key] = dict(entry)
        classes[cls] = {
            "specialist": spec["specialist"],
            "subclasses": sorted(subclasses.get(cls, set())),
            "fields": dict(sorted(fields.items())),
        }
    for cls in sorted(set(subclasses) - set(classes)):
        problems.append(f"the Hub has class {cls!r}, which the registry does not define")
    for cls in sorted(set(added) - set(classes)):
        problems.append(f"the extensions name class {cls!r}, which the registry does not define")
    vocabularies.update(OVERLAY_VOCABULARIES)

    profile = {
        "client": CLIENT,
        "dataset": {
            **DATASET,
            "hub_files": hub_files,
            "registry": {
                "repository": EDA_REPOSITORY,
                "commit": eda_commit,
                "files": [
                    {"path": FIELDS_YAML, "sha256": sha256(fields_bytes).hexdigest()},
                    {"path": DOJO_SCHEMAS, "sha256": sha256(dojo_bytes).hexdigest()},
                ],
                "dojo_version": dojo.get("dojo_version"),
                "dojo_commit": dojo.get("dojo_commit"),
            },
        },
        **_code_tables(),
        "vocabularies": dict(sorted(vocabularies.items())),
        "classes": classes,
    }
    parsed = parse_profile(json.loads(json.dumps(profile)))
    problems += _check_covers(parsed, covers)
    if problems:
        raise BuildError("; ".join(sorted(set(problems))))

    header = [
        GENERATED_LINE,
        f"# Sources: {EDA_REPOSITORY}@{eda_commit} ({FIELDS_YAML}, {DOJO_SCHEMAS}),",
        f"# {DATASET['repository']}@{DATASET['revision']} ground_truth (subclasses, Hub-native fields).",
        *([extension_line] if extension_line else []),
        *PRECEDENCE_COMMENT,
        *(f"# Note: {c}" for c in sorted(comments)),
    ]
    body = _dump(profile)
    return "\n".join(header) + "\n" + body


def _dump(data: dict[str, Any]) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)


_TOP_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):(?: |$)")


def split_blocks(body: str) -> dict[str, str]:
    """The YAML text of each top-level key of a generated profile body, in file order. A
    block runs from its key's line to the next line that starts another top-level key (a
    nested line is indented and a top-level list item starts with ``- ``)."""
    blocks: dict[str, str] = {}
    key: str | None = None
    for line in body.splitlines(keepends=True):
        match = _TOP_KEY.match(line)
        if match:
            key = match.group(1)
            if key in blocks:
                raise BuildError(f"top-level key {key!r} appears twice")
            blocks[key] = ""
        elif key is None:
            raise BuildError("the profile body does not start with a top-level key")
        blocks[key] += line
    return blocks


def _reuse_notice(digest: str) -> list[str]:
    """The header lines a ``--reuse-sources`` rebuild adds, after the GENERATED line."""
    return [
        "# Reused (--reuse-sources): dataset, vocabularies and classes were copied byte for byte",
        f"# from an earlier generated profile (sha256 of their YAML text {digest}),",
        "# not re-read from the sources below, whose hashes were therefore not re-verified.",
        "# Run a full build from the sources and --check it the next time they are available.",
    ]


#: How many lines ``_reuse_notice`` adds: the only difference from a full build's header.
REUSE_NOTICE_LINES = len(_reuse_notice("0" * 64))


def reuse(profile_text: str, covers: list[Path]) -> str:
    """Rebuild a generated profile from an earlier one, offline: ``client`` and the sourced
    sections are copied byte for byte, the code tables are dumped again from this script."""
    lines = profile_text.splitlines(keepends=True)
    header = [line.rstrip("\n") for line in lines if line.startswith("#")]
    body = "".join(line for line in lines if not line.startswith("#"))
    sources = [
        line
        for line in header
        if line.startswith("# Sources: ") or line.startswith(f"# {DATASET['repository']}@")
    ]
    if not any(line.startswith("# Sources: ") for line in sources) or len(sources) != 2:
        raise BuildError("not a generated profile: its header has no source lines")
    blocks = split_blocks(body)
    expected = {"client", *SOURCED_KEYS, *CODE_TABLE_KEYS}
    if not {"client", *SOURCED_KEYS} <= set(blocks) <= expected:
        raise BuildError(f"top-level keys must be {sorted(expected)}, got {sorted(blocks)}")
    try:
        raw = load_unique_yaml(body)
    except yaml.YAMLError as exc:
        raise BuildError(f"not valid YAML: {exc}") from exc
    if raw.get("client") != CLIENT:
        raise BuildError(f"client must be {CLIENT!r}")
    dataset = raw.get("dataset") or {}
    if {k: dataset.get(k) for k in DATASET} != DATASET:
        raise BuildError(f"dataset must name {DATASET['repository']}@{DATASET['revision']}")
    sourced = "".join(blocks[k] for k in SOURCED_KEYS)
    digest = sha256(sourced.encode("utf-8")).hexdigest()
    out_body = (
        blocks["client"]
        + blocks["dataset"]
        + _dump(_code_tables())
        + blocks["vocabularies"]
        + blocks["classes"]
    )
    try:
        parsed = parse_profile(load_unique_yaml(out_body))
    except ProfileError as exc:
        raise BuildError(f"the rebuilt profile does not load: {exc}") from exc
    problems = _check_covers(parsed, covers)
    if problems:
        raise BuildError("; ".join(sorted(set(problems))))
    out_header = [
        GENERATED_LINE,
        *_reuse_notice(digest),
        *sources,
        *(line for line in header if line.startswith(EXTENSIONS_HEADER)),
        *PRECEDENCE_COMMENT,
        *(line for line in header if line.startswith("# Note: ")),
    ]
    return "\n".join(out_header) + "\n" + out_body


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the mailroom-dataset client profile.")
    parser.add_argument("--eda-dir", type=Path)
    parser.add_argument("--eda-commit")
    parser.add_argument("--hub-dir", type=Path, help="fetch_hub.py output (manifest.txt + parquet)")
    parser.add_argument(
        "--reuse-sources",
        type=Path,
        help="an earlier generated profile: copy its sourced sections, recompute the code tables (offline)",
    )
    parser.add_argument(
        "--covers", type=Path, nargs="*", default=[], help="snapshots whose fields must be covered"
    )
    parser.add_argument(
        "--pins",
        type=Path,
        default=Path("config/clients/mailroom-dataset/hub-revisions.yaml"),
        help="hub-revisions.yaml: the file hashes pinned for the dataset revision",
    )
    parser.add_argument(
        "--extensions",
        type=Path,
        default=DEFAULT_EXTENSIONS,
        help="profile-extensions.yaml: workspace fields the registry lacks (full build only)",
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="compare with --out instead of writing")
    args = parser.parse_args(argv)
    from_sources = (args.eda_dir, args.eda_commit, args.hub_dir)
    if args.reuse_sources is not None:
        if any(a is not None for a in from_sources):
            print("--reuse-sources takes no --eda-dir, --eda-commit or --hub-dir", file=sys.stderr)
            return 2
        try:
            source_text = args.reuse_sources.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"--reuse-sources {args.reuse_sources}: {exc}", file=sys.stderr)
            return 2
        try:
            text = reuse(source_text, args.covers)
        except BuildError as exc:
            print(f"profile not built: {exc}", file=sys.stderr)
            return 1
        return _emit(args.out, text, check=args.check)
    if any(a is None for a in from_sources):
        print("a build from the sources needs --eda-dir, --eda-commit and --hub-dir", file=sys.stderr)
        return 2
    if not re.fullmatch(r"[0-9a-f]{40}", args.eda_commit):
        print("--eda-commit must be the full 40-hex commit", file=sys.stderr)
        return 2
    try:
        pinned = load_hub_pins(args.pins).get(DATASET["revision"])
    except (ImportRefused, OSError, yaml.YAMLError) as exc:
        print(f"--pins {args.pins}: {exc}", file=sys.stderr)
        return 2
    if not pinned:
        print(f"--pins {args.pins} has no entry for revision {DATASET['revision']}", file=sys.stderr)
        return 2
    if not args.extensions.is_file():
        print(f"--extensions {args.extensions}: no such file", file=sys.stderr)
        return 2
    try:
        text = build(args.eda_dir, args.eda_commit, args.hub_dir, args.covers, pinned, args.extensions)
    except BuildError as exc:
        print(f"profile not built: {exc}", file=sys.stderr)
        return 1
    return _emit(args.out, text, check=args.check)


def _emit(out: Path, text: str, *, check: bool) -> int:
    """Write ``text`` to ``out``, or with ``check`` compare it with ``out`` (exit 0 or 1)."""
    if check:
        same = out.is_file() and out.read_text(encoding="utf-8") == text
        print("profile identical" if same else f"profile differs from a fresh build: {out}")
        return 0 if same else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
