"""Tactical suite: 300+ labelled forced mates, with a documented threshold.

The suite is generated deterministically by ``tools/generate_tactical_suite.py``
using ``python-chess`` as the oracle. Each position is labelled with the shortest
forced mate (1, 2 or 3 full moves).

The default run solves a stratified sample so the ordinary suite stays quick. The
Phase 2 gate runs every position::

    CHESS_OBS_TACTICAL_FULL=1 pytest tests/unit/test_search_tactical.py -q

Mate proofs use :class:`SearchMode.PROOF` at the tight depth ``2 * mate_in - 1``;
the engine must find at least :data:`SOLVE_THRESHOLD` of the positions and every
reported PV must be legal move-by-move.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from chess_observatory.core.fen import parse_fen
from chess_observatory.core.make import Board
from chess_observatory.core.movegen import generate_legal
from chess_observatory.core.moves import same_move
from chess_observatory.search.engine import (
    MATE_SCORE,
    MATE_THRESHOLD,
    SearchMode,
    iterative_search,
    resolve_context,
)
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import ParamRegistry

pytestmark = pytest.mark.slow

SUITE_PATH = Path(__file__).resolve().parents[1] / "data" / "tactical_suite.json"
SOLVE_THRESHOLD = 0.95
MIN_POSITIONS = 300
FULL = os.environ.get("CHESS_OBS_TACTICAL_FULL") == "1"
SAMPLE_PER_DISTANCE = int(os.environ.get("CHESS_OBS_TACTICAL_SAMPLE", "10"))
NODE_LIMIT = int(os.environ.get("CHESS_OBS_TACTICAL_NODES", "200000"))


def _load_suite() -> list[dict[str, Any]]:
    data = json.loads(SUITE_PATH.read_text(encoding="utf-8"))
    positions = data["positions"]
    assert isinstance(positions, list)
    return positions


def _sample(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if FULL:
        return entries
    selected: list[dict[str, Any]] = []
    for mate_in in (1, 2, 3):
        group = [entry for entry in entries if int(entry["mate_in"]) == mate_in]
        step = max(1, len(group) // SAMPLE_PER_DISTANCE)
        selected.extend(group[::step][:SAMPLE_PER_DISTANCE])
    return selected


def _pv_is_legal(fen: str, pv: tuple[int, ...]) -> bool:
    board = Board(parse_fen(fen))
    try:
        for move in pv:
            if not any(same_move(move, legal) for legal in generate_legal(board)):
                return False
            board.make(move)
        return board.undo_depth == len(pv)
    finally:
        while board.undo_depth:
            board.unmake()


def _solved(entry: dict[str, Any]) -> bool:
    mate_in = int(entry["mate_in"])
    depth = 2 * mate_in - 1
    board = Board(parse_fen(str(entry["fen"])))
    context = resolve_context(
        limits=SearchLimits(depth=depth, nodes=NODE_LIMIT),
        params=ParamRegistry(),
        evaluate=material_evaluate,
        mode=SearchMode.PROOF,
    )
    result = iterative_search(board, context)
    if result.score < MATE_THRESHOLD:
        return False
    if int(MATE_SCORE - result.score) > depth:
        return False
    return _pv_is_legal(str(entry["fen"]), result.pv)


def test_suite_is_labelled_and_large_enough() -> None:
    entries = _load_suite()
    assert len(entries) >= MIN_POSITIONS
    assert {int(entry["mate_in"]) for entry in entries} == {1, 2, 3}
    assert len({entry["fen"] for entry in entries}) == len(entries)
    for entry in entries:
        assert 1 <= int(entry["mate_in"]) <= 3
        assert isinstance(entry["best_move"], str)


def test_engine_solves_the_tactical_suite_above_the_threshold() -> None:
    entries = _sample(_load_suite())
    failures = [entry["fen"] for entry in entries if not _solved(entry)]
    solved = len(entries) - len(failures)
    ratio = solved / len(entries)
    assert ratio >= SOLVE_THRESHOLD, (
        f"solved {solved}/{len(entries)} ({ratio:.1%}); first failures: {failures[:5]}"
    )
