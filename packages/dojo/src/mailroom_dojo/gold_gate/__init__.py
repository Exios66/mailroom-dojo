"""Gold gate rounds (gold gate plan, step G6): the round's cells, the seeded audit sampler and the
blind review packet.

``cells`` builds the cell list (the contract with the sandbox) from the rc.19 promotion queue and
refuses held-out documents; ``sampler`` draws the stratified audit sample with the policy from the
threshold registry; ``packet`` writes what a person fills in, blind to source and queue. The round
outcome, signing and the import of filled packets are later steps.
"""

from __future__ import annotations

from .cells import (
    ALLOWED_SPLITS,
    HELD_OUT_SETS,
    SOURCE_RANKS,
    Candidate,
    Cell,
    CellBuild,
    GateInputError,
    build_cell_list,
    build_cells,
    candidate_hash,
    cells_sha256,
    check_round_id,
    check_split,
    load_assignments,
    load_existing_gold,
    read_cells,
    read_queue,
    read_selection,
    refuse_outside_split,
    write_cells,
)
from .packet import DECISIONS, PACKET_COLUMNS, PERSON_COLUMNS, Packet, build_packet, item_id, write_packet
from .sampler import (
    AuditDraw,
    AuditPolicy,
    ClassAllocation,
    StratumAllocation,
    audit_manifest,
    class_target,
    draw_audit,
    load_audit_policy,
)

__all__ = [
    "ALLOWED_SPLITS",
    "DECISIONS",
    "HELD_OUT_SETS",
    "PACKET_COLUMNS",
    "PERSON_COLUMNS",
    "SOURCE_RANKS",
    "AuditDraw",
    "AuditPolicy",
    "Candidate",
    "Cell",
    "CellBuild",
    "ClassAllocation",
    "GateInputError",
    "Packet",
    "StratumAllocation",
    "audit_manifest",
    "build_cell_list",
    "build_cells",
    "build_packet",
    "candidate_hash",
    "cells_sha256",
    "check_round_id",
    "check_split",
    "class_target",
    "draw_audit",
    "item_id",
    "load_assignments",
    "load_audit_policy",
    "load_existing_gold",
    "read_cells",
    "read_queue",
    "read_selection",
    "refuse_outside_split",
    "write_cells",
    "write_packet",
]
