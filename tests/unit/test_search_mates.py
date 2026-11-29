"""Mate suite: mates in 1-3 plus curated mates in 4-5.

Mate proofs run in :class:`SearchMode.PROOF`, which disables the pruning
heuristics that can miss a forced mate at a tight depth. Each position is
verified against ``python-chess`` by ``tools/generate_tactical_suite.py`` and the
curated endgames were checked with an independent forced-mate solver.
"""

from __future__ import annotations

import pytest

from chess_observatory.core.fen import parse_fen
from chess_observatory.core.make import Board
from chess_observatory.core.movegen import generate_legal
from chess_observatory.core.moves import move_to_uci, same_move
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

MATE_IN_ONE = (
    "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1",
    "k7/8/1K6/8/8/8/8/7R w - - 0 1",
    "3k4/8/n2K4/4Q3/8/7N/8/8 w - - 0 1",
    "1K6/1R6/8/8/k6B/8/8/4Q3 w - - 0 1",
)

MATE_IN_TWO = (
    "8/8/8/8/3Q4/k7/8/1K6 w - - 0 1",
    "8/8/8/8/8/k7/8/1QK5 w - - 0 1",
    "2k5/8/K7/8/8/8/3P4/4Q3 w - - 0 1",
    "1K1Q4/7k/8/8/8/2r5/4Q3/8 w - - 0 1",
)

MATE_IN_THREE = (
    "1k6/8/1P6/2K5/3R4/8/8/8 w - - 0 1",
    "1Q6/8/6B1/k7/5K2/8/8/8 w - - 0 1",
    "1K6/8/kn6/4Q3/8/6Q1/8/8 w - - 0 1",
    "1Q6/2P5/6k1/1K6/8/8/4Q3/8 w - - 0 1",
)

MATE_IN_FOUR = (
    "8/8/8/8/8/8/8/k3K1Q1 w - - 0 1",
    "8/8/8/8/8/8/8/k3KQ2 w - - 0 1",
)

MATE_IN_FIVE = ("8/8/8/8/8/8/8/k4KQ1 w - - 0 1",)


def _prove(fen: str, mate_in: int) -> tuple[float, tuple[int, ...]]:
    board = Board(parse_fen(fen))
    depth = 2 * mate_in - 1
    context = resolve_context(
        limits=SearchLimits(depth=depth),
        params=ParamRegistry(),
        evaluate=material_evaluate,
        mode=SearchMode.PROOF,
    )
    result = iterative_search(board, context)
    return (result.score, result.pv)


def _assert_mate(fen: str, mate_in: int) -> None:
    score, pv = _prove(fen, mate_in)
    depth = 2 * mate_in - 1
    assert score >= MATE_THRESHOLD, (fen, score)
    assert pv, fen
    assert int(MATE_SCORE - score) <= depth, (fen, score)
    board = Board(parse_fen(fen))
    for move in pv:
        assert any(same_move(move, legal) for legal in generate_legal(board)), (fen, pv)
        board.make(move)
    assert board.undo_depth == len(pv)
    while board.undo_depth:
        board.unmake()


@pytest.mark.parametrize("fen", MATE_IN_ONE)
def test_mate_in_one(fen: str) -> None:
    _assert_mate(fen, 1)


@pytest.mark.parametrize("fen", MATE_IN_TWO)
def test_mate_in_two(fen: str) -> None:
    _assert_mate(fen, 2)


@pytest.mark.parametrize("fen", MATE_IN_THREE)
def test_mate_in_three(fen: str) -> None:
    _assert_mate(fen, 3)


@pytest.mark.slow
@pytest.mark.parametrize("fen", MATE_IN_FOUR)
def test_curated_mate_in_four(fen: str) -> None:
    _assert_mate(fen, 4)


@pytest.mark.slow
@pytest.mark.parametrize("fen", MATE_IN_FIVE)
def test_curated_mate_in_five(fen: str) -> None:
    _assert_mate(fen, 5)


def test_pv_moves_are_reported_in_uci() -> None:
    score, pv = _prove(MATE_IN_ONE[0], 1)
    assert score >= MATE_THRESHOLD
    assert move_to_uci(pv[0]) == "a1a8"
