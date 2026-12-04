"""The family layer's rules, as pure functions over the evidence report's per-subclass rows
(merger and contract design, section 2, after PR #22 merges; gold gate design, section 1).

A family is a named group of a class's subclasses (``schema-selection.yaml``). Its schema is the
class core, minus the core fields every member lacks, plus up to ``family_max_adds`` fields that
unite the members and set them apart from the rest of the class. Everything here reads counts
only, so the derivation (``mailroom_labels.extraction_schema``) and the calibration sweep
(``mailroom_labels.schema_calibration``) share it, on the observed report and on bootstrap
resamples of it.

Shares are ``valued / labelled`` over every counted tier. A family's share pools its members'
counts; the share outside pools every other subclass of the class (zero when nothing outside is
labelled, and the lift is then unbounded). A family's dominant share is the labelled-weighted mean
of its members' dominant shares: an upper bound on the pooled share of the most common value, so
the ``near_constant`` rule can only fail more often than on pooled values.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from hashlib import sha256
from typing import Any

from mailroom_labels.evidence_rules import EvidenceRules, failing_rules, scope_measures

#: Family rule names a field can fail (listed in ``blocked_by``), in a fixed order.
FAMILY_SHARE_GAP = "family_share_gap"
FAMILY_LIFT = "family_lift"
FAMILY_MEMBER_QUORUM = "family_member_quorum"
FAMILY_MEMBERS_REACHING = "family_members_reaching"
FAMILY_MAX_ADDS = "family_max_adds"
UNITES_FAMILY = "unites_family"
UNSTABLE = "unstable"
HELDOUT_SHARE_GAP = "heldout_share_gap"
HELDOUT_LIFT = "heldout_lift"
NOT_OFFERED = "not_offered"
NO_TRUTH = "no_truth"

#: The policy keys of ``derivation-rules.yaml`` the calibration sweeps, and their attribute.
POLICY_KEYS: dict[str, str] = {
    "family_min_share_gap": "min_share_gap",
    "family_min_lift": "min_lift",
    "family_member_min_share": "member_min_share",
    "family_member_quorum": "member_quorum",
    "family_member_min_docs": "member_min_docs",
    "family_min_members_reaching": "min_members_reaching",
    "family_max_adds": "max_adds",
    "subclass_max_adds": "subclass_max_adds",
}
SHARE_KEYS = frozenset({"family_min_share_gap", "family_member_min_share", "family_member_quorum"})
COUNT_KEYS = frozenset(
    {"family_member_min_docs", "family_min_members_reaching", "family_max_adds", "subclass_max_adds"}
)
LIFT_KEYS = frozenset({"family_min_lift"})


@dataclass(frozen=True)
class FamilyPolicy:
    """The calibrated thresholds (``derivation-rules.yaml``)."""

    min_share_gap: Fraction
    min_lift: Fraction
    member_min_share: Fraction
    member_quorum: Fraction
    member_min_docs: int
    #: A family field must reach ``member_min_share`` in at least this many members, whatever
    #: the quorum: one member alone is a subclass add, which needs the owner's sign-off.
    min_members_reaching: int
    max_adds: int
    subclass_max_adds: int

    def values(self) -> dict[str, float | int]:
        out: dict[str, float | int] = {}
        for key, attr in POLICY_KEYS.items():
            v = getattr(self, attr)
            out[key] = float(v) if isinstance(v, Fraction) else v
        return out

    def with_values(self, values: Mapping[str, Any]) -> FamilyPolicy:
        changes: dict[str, Any] = {}
        for key, v in values.items():
            attr = POLICY_KEYS[key]
            changes[attr] = v if key in COUNT_KEYS else Fraction(str(v))
        return replace(self, **changes)


@dataclass(frozen=True)
class FieldMeta:
    """What the rules need to know about a field besides its counts."""

    name: str
    doc_class: str
    type: str
    scoring_type: str
    scope: str
    offered_by: frozenset[str] | None


def field_meta(doc_class: str, name: str, row: Mapping[str, Any]) -> FieldMeta:
    offered = row.get("offered_by")
    return FieldMeta(
        name=name,
        doc_class=doc_class,
        type=row["type"],
        scoring_type=row["scoring_type"],
        scope=row["scope"],
        offered_by=frozenset(offered) if offered is not None else None,
    )


def offered(meta: FieldMeta, sub: str) -> bool:
    return meta.scope != "subclass" or (meta.offered_by is not None and sub in meta.offered_by)


def member_row(meta: FieldMeta, by_subclass: Mapping[str, Any], sub: str) -> Mapping[str, Any] | None:
    """A subclass's counts for the field, or None when it is not offered there or unlabelled."""
    if not offered(meta, sub):
        return None
    row: Mapping[str, Any] | None = by_subclass.get(sub)
    return row


def share(valued: int, labelled: int) -> Fraction | None:
    return Fraction(valued, labelled) if labelled else None


def _add_counts(into: dict[str, int], more: Mapping[str, int]) -> None:
    for k, v in more.items():
        into[k] = into.get(k, 0) + v


def pool(rows: Iterable[Mapping[str, Any] | None]) -> dict[str, Any] | None:
    """Sum subclass rows into one row of the same shape (None when there is none)."""
    present = [r for r in rows if r is not None]
    if not present:
        return None
    out: dict[str, Any] = {
        "documents": 0,
        "labelled": 0,
        "valued": 0,
        "documents_by_set": {},
        "valued_by_set": {},
        "valued_by_tier": {},
        "valued_by_set_by_tier": {},
    }
    weighted = Fraction(0)
    for r in present:
        out["documents"] += r["documents"]
        out["labelled"] += r["labelled"]
        out["valued"] += r["valued"]
        _add_counts(out["documents_by_set"], r["documents_by_set"])
        _add_counts(out["valued_by_set"], r["valued_by_set"])
        _add_counts(out["valued_by_tier"], r["valued_by_tier"])
        for set_name, tiers in r["valued_by_set_by_tier"].items():
            _add_counts(out["valued_by_set_by_tier"].setdefault(set_name, {}), tiers)
        if r.get("dominant_share") is not None:
            weighted += Fraction(str(r["dominant_share"])) * r["labelled"]
    out["dominant_share"] = round(float(weighted / out["labelled"]), 6) if out["labelled"] else None
    return out


# --------------------------------------------------------------------------------------------
# Uniting rules


@dataclass(frozen=True)
class FamilyNumbers:
    """A field's counts for one family: the pooled share, the share outside, and each member's
    ``(documents, share)``, the share None where the field is not offered or not labelled.
    Independent of the policy, so a sweep computes them once."""

    share: Fraction | None
    outside: Fraction
    members: tuple[tuple[int, Fraction | None], ...]

    @property
    def lift(self) -> Fraction | None:
        """``share / outside``; None when nothing outside is valued (unbounded)."""
        if self.share is None or self.outside == 0:
            return None
        return self.share / self.outside


def family_numbers(
    meta: FieldMeta, by_subclass: Mapping[str, Any], members: Sequence[str], others: Sequence[str]
) -> FamilyNumbers:
    inside = pool(member_row(meta, by_subclass, s) for s in members)
    outside = pool(member_row(meta, by_subclass, s) for s in others)
    member_counts = []
    for s in members:
        documents = (by_subclass.get(s) or {}).get("documents", 0)
        r = member_row(meta, by_subclass, s)
        member_counts.append((documents, None if r is None else share(r["valued"], r["labelled"])))
    return FamilyNumbers(
        share=None if inside is None else share(inside["valued"], inside["labelled"]),
        outside=(share(outside["valued"], outside["labelled"]) or Fraction(0)) if outside else Fraction(0),
        members=tuple(member_counts),
    )


def reaching(numbers: FamilyNumbers, policy: FamilyPolicy) -> tuple[int, int]:
    """Members with at least ``member_min_docs`` documents (eligible, whether or not the field is
    offered there), and those of them whose share reaches ``member_min_share``."""
    eligible = [s for n, s in numbers.members if n >= policy.member_min_docs]
    hit = sum(1 for s in eligible if s is not None and s >= policy.member_min_share)
    return hit, len(eligible)


def uniting_failing(numbers: FamilyNumbers, policy: FamilyPolicy) -> list[str]:
    """The family rules a field fails: the gap over the share outside, the lift, and the quorum
    of members it reaches. Empty when the field unites the family."""
    failing = []
    s = numbers.share
    if s is None or s - numbers.outside < policy.min_share_gap:
        failing.append(FAMILY_SHARE_GAP)
    lift = numbers.lift
    if s is None or s == 0 or (lift is not None and lift < policy.min_lift):
        failing.append(FAMILY_LIFT)
    hit, eligible = reaching(numbers, policy)
    if eligible == 0 or hit < policy.member_quorum * eligible:
        failing.append(FAMILY_MEMBER_QUORUM)
    if hit < policy.min_members_reaching:
        failing.append(FAMILY_MEMBERS_REACHING)
    return failing


def scope_failing(
    meta: FieldMeta,
    row: Mapping[str, Any] | None,
    rules: EvidenceRules,
    contracts: frozenset[str],
) -> list[str]:
    """The evidence rules a field fails on one subclass's or one family's pooled counts (the
    subclass bars, scaled to those documents)."""
    if row is None:
        return [NO_TRUTH]
    m = scope_measures(row, row["documents"], row["documents_by_set"], "subclass", rules)
    m["dominant_share"] = row["dominant_share"]
    return failing_rules(
        m,
        field=meta.name,
        doc_class=meta.doc_class,
        field_type=meta.scoring_type,
        scope="subclass",
        rules=rules,
        contracts=contracts,
    )


def family_evidence(
    meta: FieldMeta,
    by_subclass: Mapping[str, Any],
    members: Sequence[str],
    rules: EvidenceRules,
    contracts: frozenset[str],
) -> list[str]:
    if not any(offered(meta, s) for s in members):
        return [NOT_OFFERED]
    return scope_failing(meta, pool(member_row(meta, by_subclass, s) for s in members), rules, contracts)


@dataclass(frozen=True)
class FamilyEntry:
    """One non-core field considered for a family, with everything the choice reads."""

    meta: FieldMeta
    numbers: FamilyNumbers
    evidence_failing: tuple[str, ...]
    has_contract: bool
    ruled: bool = False


@dataclass(frozen=True)
class FamilyChoice:
    adds: tuple[tuple[FamilyEntry, str], ...]  # (entry, status)
    candidates: tuple[tuple[FamilyEntry, tuple[str, ...]], ...]  # (entry, blocked_by)


def _rank(entry: FamilyEntry, policy: FamilyPolicy) -> tuple[Any, ...]:
    hit, _ = reaching(entry.numbers, policy)
    s = entry.numbers.share or Fraction(0)
    lift = entry.numbers.lift
    # Ruled adds first, then by member coverage, then by lift times share (unbounded lift first).
    return (not entry.ruled, -hit, lift is not None, -(s * lift) if lift is not None else -s, entry.meta.name)


def choose_family_adds(
    entries: Sequence[FamilyEntry], policy: FamilyPolicy, ruling_rules: frozenset[str]
) -> FamilyChoice:
    """Pick a family's adds: each must unite the family, pass every evidence rule at family
    scope and have a field contract. A field the selection names with an owner ruling may
    instead fail only ``ruling_rules`` and enters ``provisional``. At most ``max_adds``, in
    rank order; the others, and every field that unites the family but is blocked, are
    candidates with what blocks them."""
    eligible: list[tuple[FamilyEntry, str]] = []
    candidates: list[tuple[FamilyEntry, tuple[str, ...]]] = []
    for e in entries:
        unite = uniting_failing(e.numbers, policy)
        evidence = list(e.evidence_failing)
        if e.ruled and set(evidence) <= ruling_rules:
            evidence_block: list[str] = []
            status = "provisional" if evidence else "confirmed"
        else:
            evidence_block, status = evidence, "confirmed"
        blocked = [*unite, *evidence_block, *([] if e.has_contract else ["no_contract"])]
        if not blocked:
            eligible.append((e, status))
        elif not unite or e.ruled:
            candidates.append((e, tuple(blocked)))
    eligible.sort(key=lambda pair: _rank(pair[0], policy))
    adds = eligible[: policy.max_adds]
    candidates.extend((e, (FAMILY_MAX_ADDS,)) for e, _ in eligible[policy.max_adds :])
    candidates.sort(key=lambda pair: pair[0].meta.name)
    return FamilyChoice(tuple(adds), tuple(candidates))


# --------------------------------------------------------------------------------------------
# Excludes and the subclass-add checks


def family_excludes(
    meta: FieldMeta,
    by_subclass: Mapping[str, Any],
    members: Sequence[str],
    exclude_share: Fraction,
    min_docs: int,
) -> dict[str, Any] | None:
    """A core field leaves a family's schema when its pooled share is under ``exclude_share`` on
    at least ``min_docs`` labelled documents and no member with ``min_docs`` labelled documents
    reaches that share: a field every member lacks, never one a member has. Returns the pooled
    row when excluded."""
    pooled = pool(member_row(meta, by_subclass, s) for s in members)
    if pooled is None or pooled["labelled"] < min_docs:
        return None
    if Fraction(pooled["valued"], pooled["labelled"]) >= exclude_share:
        return None
    for s in members:
        r = member_row(meta, by_subclass, s)
        if (
            r is not None
            and r["labelled"] >= min_docs
            and Fraction(r["valued"], r["labelled"]) >= exclude_share
        ):
            return None
    return pooled


def heldout_failing(
    meta: FieldMeta,
    by_subclass: Mapping[str, Any],
    sub: str,
    others: Sequence[str],
    set_name: str,
    policy: FamilyPolicy,
) -> list[str]:
    """Does a subclass add replicate outside the documents that chose it? Its share on the
    held-out set alone must still clear the family gap and lift over the rest of the class on
    that set. The share is valued over labelled documents of the set: a row's
    ``labelled_by_set`` when the report has it, else the row's labelled documents spread over
    its sets in proportion to their documents, so unlabelled documents do not dilute it."""

    def set_share(rows: Iterable[Mapping[str, Any] | None]) -> Fraction | None:
        valued, labelled = 0, Fraction(0)
        for r in rows:
            if r is None:
                continue
            valued += r["valued_by_set"].get(set_name, 0)
            by_set = r.get("labelled_by_set")
            if isinstance(by_set, Mapping):
                labelled += by_set.get(set_name, 0)
            elif r["documents"]:
                labelled += Fraction(r["documents_by_set"].get(set_name, 0) * r["labelled"], r["documents"])
        return Fraction(valued) / labelled if labelled else None

    mine = set_share([member_row(meta, by_subclass, sub)])
    rest = set_share(member_row(meta, by_subclass, s) for s in others) or Fraction(0)
    failing = []
    if mine is None or mine - rest < policy.min_share_gap:
        failing.append(HELDOUT_SHARE_GAP)
    if mine is None or mine == 0 or (rest > 0 and mine / rest < policy.min_lift):
        failing.append(HELDOUT_LIFT)
    return failing


def subclass_add_failing(
    meta: FieldMeta,
    by_subclass: Mapping[str, Any],
    sub: str,
    subclasses: Sequence[str],
    family_members: Sequence[str] | None,
    policy: FamilyPolicy,
    rules: EvidenceRules,
    contracts: frozenset[str],
    heldout_set: str,
) -> list[str]:
    """The checks a subclass add must pass that the counts decide (owner ruling, 2026-12-04):
    every evidence rule at the subclass's scope, replication on the held-out set, and, for a
    member of a family, failing the family's rules (else it belongs in the family)."""
    if not offered(meta, sub):
        return [NOT_OFFERED]
    failing = scope_failing(meta, by_subclass.get(sub), rules, contracts)
    others = [s for s in subclasses if s != sub]
    failing += heldout_failing(meta, by_subclass, sub, others, heldout_set, policy)
    if family_members is not None and len(family_members) > 1:
        rest = [s for s in subclasses if s not in family_members]
        if not uniting_failing(family_numbers(meta, by_subclass, family_members, rest), policy):
            failing.append(UNITES_FAMILY)
    return failing


# --------------------------------------------------------------------------------------------
# Bootstrap resamples


def rng_for(seed: int, *parts: str) -> random.Random:
    """A generator of its own for each (class, field, subclass), so a resample does not depend on
    the order things are drawn in."""
    digest = sha256("|".join([str(seed), *parts]).encode()).hexdigest()
    return random.Random(int(digest[:16], 16))


def resample_row(
    row: Mapping[str, Any], rng: random.Random, tiers: Iterable[str] | None = None
) -> dict[str, Any]:
    """One bootstrap resample of a subclass row: its documents drawn with replacement, each
    document being one of: valued in a set and tier, labelled but not valued in a set, or
    unlabelled in a set. Labelled but unvalued documents are spread over the sets in proportion
    to the documents not valued there, since the report does not count them per set. The
    dominant share is kept: the report holds no values to redraw it from. ``tiers`` are the
    report's counted tiers (all when None): values in any other tier are never drawn, since
    ``valued`` does not count them."""
    documents = row["documents"]
    counted = None if tiers is None else frozenset(tiers)
    by_set_tier = {
        set_name: {
            t: v
            for t, v in row["valued_by_set_by_tier"].get(set_name, {}).items()
            if counted is None or t in counted
        }
        for set_name in row["documents_by_set"]
    }
    valued_total = sum(sum(v.values()) for v in by_set_tier.values())
    cells: list[tuple[str, str]] = []
    weights: list[float] = []
    rest_total = documents - valued_total
    lab_rest = row["labelled"] - valued_total
    p_lab = min(max(lab_rest / rest_total, 0.0), 1.0) if rest_total > 0 else 0.0
    for set_name, n in sorted(row["documents_by_set"].items()):
        for tier, v in sorted(by_set_tier[set_name].items()):
            if v:
                cells.append((set_name, f"valued:{tier}"))
                weights.append(float(v))
        rest = n - sum(by_set_tier[set_name].values())
        if rest > 0:
            cells.append((set_name, "labelled"))
            weights.append(rest * p_lab)
            cells.append((set_name, "unlabelled"))
            weights.append(rest * (1 - p_lab))
    out: dict[str, Any] = {
        "documents": documents,
        "labelled": 0,
        "valued": 0,
        "documents_by_set": {s: 0 for s in row["documents_by_set"]},
        "valued_by_set": {s: 0 for s in row["documents_by_set"]},
        "valued_by_tier": {t: 0 for t in row["valued_by_tier"]},
        "valued_by_set_by_tier": {s: {t: 0 for t in row["valued_by_tier"]} for s in row["documents_by_set"]},
        "dominant_share": row.get("dominant_share"),
    }
    if not documents or not cells or sum(weights) <= 0:
        return {**out, "labelled": row["labelled"]}
    for set_name, kind in rng.choices(cells, weights=weights, k=documents):
        out["documents_by_set"][set_name] += 1
        if kind == "unlabelled":
            continue
        out["labelled"] += 1
        if kind.startswith("valued:"):
            tier = kind.split(":", 1)[1]
            out["valued"] += 1
            out["valued_by_set"][set_name] += 1
            out["valued_by_tier"][tier] = out["valued_by_tier"].get(tier, 0) + 1
            by_tier = out["valued_by_set_by_tier"][set_name]
            by_tier[tier] = by_tier.get(tier, 0) + 1
    return out


def resamples(
    doc_class: str,
    field: str,
    by_subclass: Mapping[str, Any],
    n: int,
    seed: int,
    tiers: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """``n`` resamples of a field's per-subclass rows, each subclass drawn within itself."""
    counted = None if tiers is None else tuple(tiers)
    gens = {sub: rng_for(seed, doc_class, field, sub) for sub in sorted(by_subclass)}
    return [
        {sub: resample_row(by_subclass[sub], gens[sub], counted) for sub in sorted(by_subclass)}
        for _ in range(n)
    ]


def family_add_stability(
    views: Sequence[Sequence[FamilyEntry]],
    names: Sequence[str],
    policy: FamilyPolicy,
    ruling_rules: frozenset[str],
) -> dict[str, Fraction]:
    """For each family add, the share of resampled views (each a family's candidate entries) in
    which ``choose_family_adds`` still selects it."""
    hits = dict.fromkeys(names, 0)
    for entries in views:
        chosen = {e.meta.name for e, _ in choose_family_adds(entries, policy, ruling_rules).adds}
        for name in names:
            hits[name] += name in chosen
    return {name: Fraction(h, len(views)) if views else Fraction(0) for name, h in hits.items()}
