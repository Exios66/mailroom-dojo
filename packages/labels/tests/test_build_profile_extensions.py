"""``build_profile.py --extensions``: workspace fields the EDA registry lacks (core extraction
schema plan, step 0.1). Synthetic registry and Hub sources only; every output goes to
``tmp_path``."""

from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from test_build_profile_reuse import _load, _write_eda
from test_importers import pins_for, write_dataset

ROOT = Path(__file__).resolve().parents[3]
COMMITTED_EXTENSIONS = ROOT / "config/clients/mailroom-dataset/profile-extensions.yaml"
COMMITTED_PROFILE = ROOT / "config/clients/mailroom-dataset/profile.yaml"

GOOD = """schema: mailroom-labels/profile-extensions/v1
classes:
  letter:
    sent_date:
      type: date
      reason: a synthetic field the registry lacks
"""


def _sources(tmp_path: Path):  # type: ignore[no-untyped-def]
    bp = _load()
    eda = _write_eda(tmp_path / "eda", bp)
    data = write_dataset(tmp_path / "data")
    return bp, eda, data, pins_for(data)["0" * 40]


def _build(tmp_path: Path, text: str | None, bp=None) -> str:  # type: ignore[no-untyped-def]
    loaded, eda, data, pins = _sources(tmp_path)
    bp = bp or loaded
    ext = None
    if text is not None:
        ext = tmp_path / "profile-extensions.yaml"
        ext.write_text(text, encoding="utf-8")
    return bp.build(eda, "a" * 40, data, [], pins, ext)  # type: ignore[no-any-return]


def test_an_extension_adds_its_field_and_the_header_names_the_file_hash(tmp_path: Path) -> None:
    without = _build(tmp_path / "a", None)
    text = _build(tmp_path / "b", GOOD)
    profile = yaml.safe_load(text)
    assert profile["classes"]["letter"]["fields"]["sent_date"] == {"type": "date"}
    assert "sent_date" not in yaml.safe_load(without)["classes"]["letter"]["fields"]
    digest = sha256(GOOD.encode("utf-8")).hexdigest()
    added = [line for line in text.splitlines() if line not in without.splitlines()]
    # the only new lines: the header line with the file's hash, and the field itself
    assert added == [
        f"# Extensions: profile-extensions.yaml sha256 {digest} (workspace fields the registry lacks).",
        "      sent_date:",
        "        type: date",
    ]
    assert "a synthetic field" not in text  # the reason stays in the extension file


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            GOOD.replace("sent_date", "sender"),
            "letter.sender: the extension adds a field the profile already has",
        ),
        (GOOD.replace("letter:", "memo:"), "the extensions name class 'memo'"),
        (GOOD.replace("type: date", "type: when"), "letter.sent_date: type 'when' is not a Dojo field type"),
        (GOOD.replace("a synthetic field the registry lacks", "''"), "the reason must be non-empty text"),
        (GOOD.replace("      reason:", "      why:"), "an entry has exactly the keys type and reason"),
        (GOOD.replace("/v1", "/v0"), "schema must be"),
        (GOOD + "extra: 1\n", "top-level keys must be schema and classes"),
        (GOOD + "  letter:\n    other: {type: date, reason: r}\n", "duplicate key 'letter'"),
        (
            GOOD.replace(
                "    sent_date:\n      type: date\n      reason: a synthetic field the registry lacks\n",
                "    {}\n",
            ),
            "must map at least one field",
        ),
    ],
    ids=[
        "already_in_registry",
        "unknown_class",
        "bad_type",
        "empty_reason",
        "unknown_key",
        "wrong_schema",
        "extra_top_key",
        "duplicate_class",
        "no_fields",
    ],
)
def test_a_bad_extension_is_refused_with_its_reason(tmp_path: Path, text: str, message: str) -> None:
    bp = _load()
    with pytest.raises(bp.BuildError, match=re.escape(message)):
        _build(tmp_path, text, bp)


def test_main_refuses_a_missing_extension_file(tmp_path: Path) -> None:
    bp, eda, data, _ = _sources(tmp_path)
    pins = tmp_path / "pins.yaml"
    pins.write_text(yaml.safe_dump(pins_for(data, bp.DATASET["revision"])), encoding="utf-8")
    args = ["--eda-dir", str(eda), "--eda-commit", "a" * 40, "--hub-dir", str(data), "--pins", str(pins)]
    out = tmp_path / "profile.yaml"
    assert bp.main([*args, "--extensions", str(tmp_path / "missing.yaml"), "--out", str(out)]) == 2
    assert not out.exists()
    ext = tmp_path / "profile-extensions.yaml"
    ext.write_text(GOOD, encoding="utf-8")
    assert bp.main([*args, "--extensions", str(ext), "--out", str(out)]) == 0
    assert bp.main([*args, "--extensions", str(ext), "--out", str(out), "--check"]) == 0
    ext.write_text(GOOD.replace("type: date", "type: name"), encoding="utf-8")
    assert bp.main([*args, "--extensions", str(ext), "--out", str(out), "--check"]) == 1


def test_the_offline_rebuild_keeps_the_extension_line_and_field(tmp_path: Path) -> None:
    bp = _load()
    full = _build(tmp_path, GOOD)
    source = tmp_path / "full.yaml"
    source.write_text(full, encoding="utf-8")
    out = tmp_path / "offline.yaml"
    assert bp.main(["--reuse-sources", str(source), "--out", str(out)]) == 0
    offline = out.read_text(encoding="utf-8").splitlines(keepends=True)
    notice = [i for i, line in enumerate(offline) if line.startswith("# Reused (--reuse-sources)")]
    del offline[notice[0] : notice[0] + bp.REUSE_NOTICE_LINES]
    assert "".join(offline) == full


def test_the_committed_profile_records_the_committed_extension_file() -> None:
    """The profile header names the committed extension file's hash, and every extension field
    is in the profile with the extension's type."""
    bp = _load()
    text = COMMITTED_EXTENSIONS.read_text(encoding="utf-8")
    digest = sha256(COMMITTED_EXTENSIONS.read_bytes()).hexdigest()
    profile_text = COMMITTED_PROFILE.read_text(encoding="utf-8")
    assert f"# Extensions: profile-extensions.yaml sha256 {digest} " in profile_text
    profile = yaml.safe_load(profile_text)
    extensions = bp.load_extensions(text, COMMITTED_EXTENSIONS.name)
    assert extensions == {"merger_agreement": {"agreement_date": {"type": "date"}}}
    for cls, fields in extensions.items():
        for name, entry in fields.items():
            assert profile["classes"][cls]["fields"][name] == entry
