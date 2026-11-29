"""Parallel root splitting: deterministic merge and parity with the serial root."""

from __future__ import annotations

from chess_observatory.core.fen import parse_fen
from chess_observatory.core.make import Board
from chess_observatory.search.engine import iterative_search, resolve_context
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.parallel import RootResult, merge_root_results, search_parallel
from chess_observatory.search.params import ParamRegistry

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


def test_merge_is_stable_at_equal_depth() -> None:
    root_order = [10, 20, 30, 40]
    results = [
        RootResult(move=40, score=5.0, line=(40,), nodes=1),
        RootResult(move=20, score=5.0, line=(20,), nodes=1),
        RootResult(move=30, score=9.0, line=(30,), nodes=1),
        RootResult(move=10, score=1.0, line=(10,), nodes=1),
    ]
    merged = merge_root_results(results, root_order)
    assert [result.move for result in merged] == [30, 20, 40, 10]


def test_parallel_root_matches_the_serial_root_at_depth_two() -> None:
    board = Board(parse_fen(START))
    context = resolve_context(
        limits=SearchLimits(depth=2),
        params=ParamRegistry(),
        evaluate=material_evaluate,
    )
    serial = iterative_search(board, context, max_depth=2)
    parallel = search_parallel(board, context, workers=2, depth=2)
    assert parallel.score == serial.score
    assert parallel.pv == serial.pv
    assert parallel.depth == 2
    assert board.undo_depth == 0


def test_parallel_carries_registry_overrides_into_workers() -> None:
    registry = ParamRegistry().with_values({"search.lmr": 0.0, "search.null_move": 0.0})
    board = Board(parse_fen(START))
    context = resolve_context(
        limits=SearchLimits(depth=2),
        params=registry,
        evaluate=material_evaluate,
    )
    serial = iterative_search(board, context, max_depth=2)
    parallel = search_parallel(board, context, workers=2, depth=2, params=registry)
    assert parallel.score == serial.score
    assert parallel.pv == serial.pv
