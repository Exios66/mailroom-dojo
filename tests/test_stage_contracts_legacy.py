"""The legacy stage contract over a real import of the record's synthetic sandbox fixture.

Imports the fixture folder with mailroom_record's importer, checks it against the newest
contract, ``config/contracts/stages/legacy/v2.yaml``, then breaks one event (or the run
header) per rule and checks that exactly that rule fails, so every rule in the shipped
contract is shown able to fail. v1 stays on disk unchanged; one test pins its hash.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from mailroom_common.config import config_hash
from mailroom_common.contracts import ContractReport, check_run, load_contract
from mailroom_dictionaries import load_dictionary
from mailroom_record.blobs import BlobStore
from mailroom_record.importer.sandbox_run import import_sandbox_run
from mailroom_record.log import EventLog

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "config/contracts/stages/legacy/v2.yaml"
CONTRACT_V1 = ROOT / "config/contracts/stages/legacy/v1.yaml"
FIXTURE = ROOT / "packages/record/tests/fixtures/sandbox_run_min"

Event = dict[str, Any]
VOCABULARIES = {"review_causes": load_dictionary("review_causes").keys()}
# The record's synthetic fixture names a review cause the dictionary lacks; the clean copy
# below swaps it for the dictionary's token, and one test checks the original is caught.
RAW_CAUSE = '"review_causes": ["low_class_confidence"]'
CLEAN_CAUSE = '"review_causes": ["sorter_low_confidence"]'


def _clean_fixture(dest: Path, causes: str = CLEAN_CAUSE) -> Path:
    shutil.copytree(FIXTURE, dest)
    items = dest / "items.jsonl"
    text = items.read_text()
    assert text.count(RAW_CAUSE) == 1
    items.write_text(text.replace(RAW_CAUSE, causes))
    return dest


def _import_checked(dest: Path, causes: str = RAW_CAUSE) -> tuple[ContractReport, list[Event]]:
    blobs = BlobStore(dest / "rec")
    log = EventLog(dest / "rec", blobs)
    run_id = import_sandbox_run(_clean_fixture(dest / "src", causes), log, blobs).run_id
    events = [e.model_dump(mode="json") for e in log.iter_events(run_id)]
    return _check(log.read_run(run_id).model_dump(mode="json"), events), events


def _check(run: Event, events: list[Event]) -> ContractReport:
    return check_run(load_contract(CONTRACT), run, events, vocabularies=VOCABULARIES)


@pytest.fixture(scope="module")
def imported(tmp_path_factory: pytest.TempPathFactory) -> tuple[Event, list[Event]]:
    base = tmp_path_factory.mktemp("record")
    blobs = BlobStore(base)
    log = EventLog(base, blobs)
    result = import_sandbox_run(_clean_fixture(base / "src"), log, blobs)
    run = log.read_run(result.run_id).model_dump(mode="json")
    events = [e.model_dump(mode="json") for e in log.iter_events(result.run_id)]
    return run, events


def _first(
    events: list[Event], kind: str, node: str, pred: Callable[[Event], bool] = lambda e: True
) -> Event:
    return next(e for e in events if e["kind"] == kind and e["node"] == node and pred(e))


def _drop_intake(events: list[Event]) -> None:
    events.remove(_first(events, "handoff", "dataset"))


def _strip_original(events: list[Event]) -> None:
    _first(events, "handoff", "dataset")["outputs"] = []


def _no_split(events: list[Event]) -> None:
    del _first(events, "handoff", "dataset")["payload"]["split"]


def _sort_p(events: list[Event]) -> None:
    _first(events, "decision", "classify")["decision"][0]["p"] = 1.7


def _extract_p(events: list[Event]) -> None:
    _first(events, "decision", "extract")["decision"][0]["p"] = -0.2


def _arbiter_p(events: list[Event]) -> None:
    _first(events, "decision", "arbiter")["decision"][0]["p"] = "high"


def _error_cause(events: list[Event]) -> None:
    _first(events, "error", "extract")["cause"] = None


def _item_stage(events: list[Event]) -> None:
    del _first(events, "output", "item")["decision"]["stage"]


def _item_class_p(events: list[Event]) -> None:
    _first(events, "output", "item")["decision"]["classification_confidence"] = float("inf")


def _item_extraction_p(events: list[Event]) -> None:
    _first(events, "output", "item")["decision"]["extraction_confidence"] = 3


def _review_cause(events: list[Event]) -> None:
    _first(events, "output", "item", lambda e: e["decision"]["stage"] == "review")["decision"][
        "review_causes"
    ] = []


def _unknown_cause(events: list[Event]) -> None:
    _first(events, "output", "item", lambda e: e["decision"]["stage"] == "review")["decision"][
        "review_causes"
    ] = ["not_a_review_cause"]


def _no_terminal(events: list[Event]) -> None:
    target = _first(events, "output", "item")["doc_id"]
    events[:] = [e for e in events if not (e["doc_id"] == target and e["node"] == "item")]


BREAKS: dict[str, Callable[[list[Event]], None]] = {
    "S0.intake_original": _strip_original,
    "S0.draw_split": _no_split,
    "S1.sort_confidence_range": _sort_p,
    "S3.extract_confidence_range": _extract_p,
    "S4.verify_confidence_range": _arbiter_p,
    "S5.error_has_cause": _error_cause,
    "S5.item_stage": _item_stage,
    "S5.item_class_confidence_range": _item_class_p,
    "S5.item_extraction_confidence_range": _item_extraction_p,
    "S6.review_has_cause": _review_cause,
    "S6.review_cause_known": _unknown_cause,
    "S9.document_terminal": _no_terminal,
}


# Run-scope breaks change the run header, the run's own events or both.
def _empty_run(run: Event, events: list[Event]) -> None:
    run["document_ids"] = []
    events.clear()


def _unlisted(run: Event, events: list[Event]) -> None:
    run["document_ids"] = run["document_ids"][1:]


def _torn(run: Event, events: list[Event]) -> None:
    events.append(
        {
            "run_id": run["run_id"], "doc_id": "_run", "seq": 0, "kind": "handoff", "node": "import",
            "payload": {"floor": "import", "skipped_torn_lines": [{"file": "nodes.jsonl", "bytes": 12}]},
        }
    )  # fmt: skip


def _header(**changes: Any) -> Callable[[Event, list[Event]], None]:
    def apply(run: Event, events: list[Event]) -> None:
        for path, value in changes.items():
            *parents, leaf = path.split("__")
            target = run
            for key in parents:
                target = target[key]
            if value is _DROP:
                del target[leaf]
            else:
                target[leaf] = value

    return apply


_DROP = object()

RUN_BREAKS: dict[str, Callable[[Event, list[Event]], None]] = {
    "S0.run_has_documents": _empty_run,
    "S0.documents_listed": _unlisted,
    "S0.import_torn_lines": _torn,
    "S0.run_backend": _header(backend="unknown"),
    "S0.run_agent_models": _header(agent_models={}),
    "S0.run_prompt_hashes": _header(prompt_hashes={}),
    "S0.run_prompt_set": _header(prompt_set=None),
    "S0.run_signed_by": _header(signed_by=None),
    "S0.run_code_version": _header(code_version=None),
    "S0.run_spec_hash": _header(source__spec_hash=_DROP),
}


def test_imported_fixture_meets_the_legacy_contract(imported: tuple[Event, list[Event]]) -> None:
    """A clean import passes every rule, and every rule looked at something."""
    run, events = imported
    report = _check(run, events)
    assert report.ok, report.to_dict()
    assert report.documents == 3
    assert all(r.failed == 0 and r.checked > 0 for r in report.results), report.to_dict()


def test_every_shipped_rule_has_a_break_case() -> None:
    """A rule added to the contract without a break case here fails this test."""
    assert {r.id for r in load_contract(CONTRACT).rules} == set(BREAKS) | set(RUN_BREAKS)


@pytest.mark.parametrize("rule_id", sorted(BREAKS) + sorted(RUN_BREAKS))
def test_each_rule_catches_its_break(imported: tuple[Event, list[Event]], rule_id: str) -> None:
    """Breaking one event, or the run header, for a rule fails that rule and no other."""
    run, events = imported
    broken_run, broken = copy.deepcopy(run), copy.deepcopy(events)
    if rule_id in RUN_BREAKS:
        RUN_BREAKS[rule_id](broken_run, broken)
    else:
        BREAKS[rule_id](broken)
    report = _check(broken_run, broken)
    failed = {r.rule_id for r in report.results if r.failed}
    assert failed == {rule_id}
    result = next(r for r in report.results if r.rule_id == rule_id)
    assert report.ok is (result.severity == "warning")
    blocking = result.severity == "error"
    on_document = not result.run_failed
    excluded = 1 if blocking and on_document and result.rule_class == "integrity" else 0
    assert len(report.excluded_documents()) == excluded
    assert len(report.zeroed_documents()) == (
        1 if blocking and on_document and result.rule_class == "output" else 0
    )
    assert report.run_errors() == ((rule_id,) if blocking and result.run_failed else ())


# The class of each shipped rule, pinned here rather than read from the contract, so a rule
# moved between integrity (the document leaves the headline) and output (it stays in and
# scores 0) fails a test. Regression: the S5 and S6 "says not why or where" rules were
# integrity, which dropped the hardest documents from the headline.
SHIPPED_CLASSES = {
    "S0.intake_original": ("integrity", "error"),
    "S0.draw_split": ("integrity", "warning"),
    "S1.sort_confidence_range": ("output", "error"),
    "S3.extract_confidence_range": ("output", "error"),
    "S4.verify_confidence_range": ("output", "error"),
    "S5.error_has_cause": ("output", "warning"),
    "S5.item_stage": ("output", "error"),
    "S5.item_class_confidence_range": ("output", "error"),
    "S5.item_extraction_confidence_range": ("output", "error"),
    "S6.review_has_cause": ("output", "error"),
    "S6.review_cause_known": ("output", "error"),
    "S9.document_terminal": ("integrity", "warning"),
    "S0.run_has_documents": ("integrity", "error"),
    "S0.documents_listed": ("integrity", "error"),
    "S0.import_torn_lines": ("integrity", "warning"),
    "S0.run_backend": ("integrity", "warning"),
    "S0.run_agent_models": ("integrity", "warning"),
    "S0.run_prompt_hashes": ("integrity", "warning"),
    "S0.run_prompt_set": ("integrity", "warning"),
    "S0.run_signed_by": ("integrity", "warning"),
    "S0.run_code_version": ("integrity", "warning"),
    "S0.run_spec_hash": ("integrity", "warning"),
}
# v1's rules, ids only: v1 is never edited in place (a changed rule is a new version).
V1_RULES = set(SHIPPED_CLASSES) - set(RUN_BREAKS)


def test_each_shipped_rule_has_its_pinned_class_and_severity() -> None:
    """A rule's class and severity change only with this table."""
    assert {r.id: (r.rule_class, r.severity) for r in load_contract(CONTRACT).rules} == SHIPPED_CLASSES


def test_v1_stays_as_released_and_v2_keeps_its_rules_unchanged() -> None:
    """A released contract version is never edited in place; v2 only adds run-scope rules."""
    v1, v2 = load_contract(CONTRACT_V1), load_contract(CONTRACT)
    assert (v1.version, v2.version) == (1, 2)
    assert {r.id for r in v1.rules} == V1_RULES
    # v1's content hash as released (#65); a report that recorded it must re-read the same rules
    assert config_hash(v1) == "6cafcb3b18f39ef3d71703ff62435282a99cc158155256b611a01ff6c2c1bc0f"
    assert [r for r in v2.rules if r.id in V1_RULES] == list(v1.rules)


def test_an_empty_run_is_refused_not_reported_clean(imported: tuple[Event, list[Event]]) -> None:
    """regression (v1): a run with no documents and no events reported ok with 0 documents."""
    run, _ = imported
    empty = {**run, "document_ids": []}
    old = check_run(load_contract(CONTRACT_V1), empty, [], vocabularies=VOCABULARIES)
    assert old.ok and old.documents == 0  # the v1 behaviour this version closes
    report = _check(empty, [])
    assert not report.ok
    assert report.run_errors() == ("S0.run_has_documents",)
    assert report.to_dict()["run_errors"] == ["S0.run_has_documents"]
    assert "run refused by: S0.run_has_documents" in _cli().render(report)


def test_a_real_import_with_a_torn_line_warns(tmp_path: Path) -> None:
    """The importer's own skipped_torn_lines event (not a hand-made one) trips the warning."""
    src = _clean_fixture(tmp_path / "src")
    with (src / "nodes.jsonl").open("a") as f:
        f.write('{"doc": "DOC-00000000000000a1", "node": "class')  # a run stopped mid-write
    blobs = BlobStore(tmp_path / "rec")
    log = EventLog(tmp_path / "rec", blobs)
    run_id = import_sandbox_run(src, log, blobs).run_id
    events = [e.model_dump(mode="json") for e in log.iter_events(run_id)]
    report = _check(log.read_run(run_id).model_dump(mode="json"), events)
    assert {r.rule_id for r in report.results if r.failed} == {"S0.import_torn_lines"}
    assert report.ok and not report.run_errors()
    torn = next(r for r in report.results if r.rule_id == "S0.import_torn_lines")
    assert [(f.doc_id, f.reason) for f in torn.examples] == [(None, "not_empty")]


@pytest.mark.parametrize(
    ("stage", "causes", "failed_rules"),
    [
        ("in_review", [], {"S5.item_stage"}),
        ("", [], {"S5.item_stage"}),
        (5, [], {"S5.item_stage"}),
        ("review", [""], {"S6.review_cause_known"}),
        ("review", [1, {}], {"S6.review_cause_known"}),
    ],
    ids=["unknown-stage", "empty-stage", "int-stage", "empty-string-cause", "non-string-causes"],
)
def test_a_bad_stage_or_cause_is_zeroed_not_passed(
    imported: tuple[Event, list[Event]], stage: Any, causes: list[Any], failed_rules: set[str]
) -> None:
    """Regression: a stage outside the closed set, or causes that are not tokens, passed silently."""
    run, events = imported
    broken = copy.deepcopy(events)
    item = _first(broken, "output", "item", lambda e: e["decision"]["stage"] == "review")
    item["decision"]["stage"] = stage
    item["decision"]["review_causes"] = causes
    report = _check(run, broken)
    assert {r.rule_id for r in report.results if r.failed} == failed_rules
    assert report.zeroed_documents() == {item["doc_id"]}
    assert not report.excluded_documents()


def test_an_isolated_agent_run_meets_the_contract(imported: tuple[Event, list[Event]]) -> None:
    """regression: a specialist-only run (no stages on its items) failed every document on
    S5.item_stage; the rule now checks full pipeline runs only."""
    run, events = imported
    isolated = {**run, "kind": "specialist_only"}
    broken = copy.deepcopy(events)
    for e in broken:
        if e["node"] == "item" and isinstance(e.get("decision"), dict):
            e["decision"]["stage"] = None
    report = _check(isolated, broken)
    assert report.ok and not report.zeroed_documents(), report.to_dict()
    stage = next(r for r in report.results if r.rule_id == "S5.item_stage")
    assert stage.checked == 0
    full = _check(run, broken)
    assert {r.rule_id for r in full.results if r.failed} == {"S5.item_stage"}


def test_a_failed_review_item_without_causes_is_caught(imported: tuple[Event, list[Event]]) -> None:
    """regression: S6.review_has_cause looked at successful items only, so a failed item that
    ended in review with no cause passed."""
    run, events = imported
    broken = copy.deepcopy(events)
    item = _first(broken, "output", "item", lambda e: e["decision"]["stage"] == "review")
    item["kind"] = "error"
    item["cause"] = "x"
    item["decision"]["review_causes"] = []
    report = _check(run, broken)
    assert {r.rule_id for r in report.results if r.failed} == {"S6.review_has_cause"}
    assert report.zeroed_documents() == {item["doc_id"]}


def test_dropping_the_intake_event_fails_s0(imported: tuple[Event, list[Event]]) -> None:
    """A document whose intake event is missing entirely is caught too, not only a missing blob."""
    run, events = imported
    broken = copy.deepcopy(events)
    _drop_intake(broken)
    report = _check(run, broken)
    assert [e.reason for r in report.results if r.rule_id == "S0.intake_original" for e in r.examples] == [
        "absent"
    ]


# --- the command: scripts/check_stage_contracts.py ----------------------------------


def _cli() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_stage_contracts", ROOT / "scripts/check_stage_contracts.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def record_root(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    base = tmp_path_factory.mktemp("cli-record")
    blobs = BlobStore(base)
    result = import_sandbox_run(_clean_fixture(base / "src"), EventLog(base, blobs), blobs)
    return base, result.run_id


def test_the_command_reports_every_rule_of_a_clean_import(
    record_root: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    root, run_id = record_root
    assert _cli().main(["--root", str(root), "--run", run_id, "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    contract = load_contract(CONTRACT)
    assert [r["rule_id"] for r in report["rules"]] == [r.id for r in contract.rules]
    assert (report["ok"], report["run_id"], report["excluded_documents"]) == (True, run_id, 0)


def test_the_command_exits_1_on_an_error_rule_and_prints_no_value(
    record_root: tuple[Path, str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sort confidence out of range (1.7): exit 1, the rule and its reason printed, and
    the value itself never printed."""
    root, run_id = record_root
    module = _cli()
    real_check = module.check_run

    def check_broken(contract: Any, run: Event, events: list[Event], **kw: Any) -> Any:
        events = copy.deepcopy(list(events))
        _sort_p(events)
        return real_check(contract, run, events, **kw)

    monkeypatch.setattr(module, "check_run", check_broken)
    assert module.main(["--root", str(root), "--run", run_id]) == 1
    out = capsys.readouterr().out
    assert "S1.sort_confidence_range" in out and "out_of_range 1" in out and "1.7" not in out
    assert module.main(["--root", str(root), "--run", run_id, "--json"]) == 1
    out = capsys.readouterr().out
    rule = next(r for r in json.loads(out)["rules"] if r["rule_id"] == "S1.sort_confidence_range")
    assert rule["reasons"] == {"out_of_range": 1} and "1.7" not in out


def test_the_command_exits_2_on_an_unknown_run(
    record_root: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    root, _ = record_root
    assert _cli().main(["--root", str(root), "--run", "no-such-run"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("check_stage_contracts: ") and str(root) not in err


def test_the_command_exits_2_on_a_damaged_run_header(
    record_root: tuple[Path, str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """regression: a damaged run.json raises TypeError in read_run, which escaped as a traceback."""
    root, run_id = record_root
    module = _cli()

    def damaged(self: Any, run: str) -> Any:
        raise TypeError("damaged header")

    monkeypatch.setattr(module.EventLog, "read_run", damaged)
    assert module.main(["--root", str(root), "--run", run_id]) == 2
    assert capsys.readouterr().err.strip() == "check_stage_contracts: TypeError"


def test_the_command_exits_2_on_a_pruned_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """regression: a pruned run escaped as a traceback with exit 1 (read as a contract
    failure) and printed the archive's path."""
    from mailroom_record.pack import pack_run, prune_run

    root = tmp_path / "rec"
    blobs = BlobStore(root)
    run_id = import_sandbox_run(FIXTURE, EventLog(root, blobs), blobs).run_id
    pack_run(root, run_id, tmp_path / "packed.tar.zst")
    prune_run(root, run_id)
    assert _cli().main(["--root", str(root), "--run", run_id]) == 2
    err = capsys.readouterr().err
    assert err.startswith("check_stage_contracts: ") and str(tmp_path) not in err


def test_a_cause_outside_the_dictionary_is_zeroed(tmp_path: Path) -> None:
    """Regression: any well-formed token passed as a review cause. The raw fixture's
    `low_class_confidence` is not in the review_causes dictionary, so its document is zeroed."""
    report, events = _import_checked(tmp_path)
    assert {r.rule_id: dict(r.reasons) for r in report.results if r.failed} == {
        "S6.review_cause_known": {"unknown_token": 1}
    }
    review = _first(events, "output", "item", lambda e: e["decision"]["stage"] == "review")
    assert report.zeroed_documents() == {review["doc_id"]} and not report.excluded_documents()


@pytest.mark.parametrize(
    "cause",
    [
        "below_archive_floor",  # the sandbox's HF-036 cause
        "near_empty",  # the sandbox governor's near-empty park
        "decision_point:extract.post:" + "c" * 64,  # 92 characters: the importer stores a digest
    ],
    ids=["archive-floor", "near-empty", "long-composite"],
)
def test_the_sandbox_s_own_causes_pass_through_the_importer(tmp_path: Path, cause: str) -> None:
    """Regression (review of 8b3e60a): causes the old sandbox writes but the shared dictionary
    lacks, and a valid composite too long for the importer to keep, zeroed correct parks."""
    report, events = _import_checked(tmp_path, json.dumps({"review_causes": [cause]})[1:-1])
    review = _first(events, "output", "item", lambda e: e["decision"]["stage"] == "review")
    stored = review["decision"]["review_causes"][0]
    assert isinstance(stored, str) is (len(cause) <= 80)  # the long one really is a digest
    assert report.ok and not report.zeroed_documents(), report.to_dict()


@pytest.mark.parametrize(
    ("causes", "ok"),
    [
        (["decision_point:extract.post:low_margin"], True),  # a legacy slot is <node>.post
        (["sorter_low_confidence", "judge_partial"], True),
        (["decision_point:extract.post:"], False),
        (["decision_point::low_margin"], False),
        (["Sorter_Low_Confidence"], False),
    ],
    ids=["composite", "two-known", "composite-no-cause", "composite-no-slot", "wrong-case"],
)
def test_review_causes_are_dictionary_tokens_or_decision_point_composites(
    imported: tuple[Event, list[Event]], causes: list[str], ok: bool
) -> None:
    """A composite decision-point token passes on its shape; any other cause must be a key."""
    run, events = imported
    broken = copy.deepcopy(events)
    _first(broken, "output", "item", lambda e: e["decision"]["stage"] == "review")["decision"][
        "review_causes"
    ] = causes
    assert _check(run, broken).ok is ok


def test_the_command_checks_causes_against_the_shipped_dictionary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The command loads the review_causes dictionary itself: the raw fixture exits 1."""
    blobs = BlobStore(tmp_path)
    run_id = import_sandbox_run(FIXTURE, EventLog(tmp_path, blobs), blobs).run_id
    assert _cli().main(["--root", str(tmp_path), "--run", run_id, "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    rule = next(r for r in report["rules"] if r["rule_id"] == "S6.review_cause_known")
    assert rule["reasons"] == {"unknown_token": 1}
    assert set(report["vocabularies"]) == {"review_causes"}
