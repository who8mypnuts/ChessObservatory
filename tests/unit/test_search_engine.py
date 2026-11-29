"""Own engine: negamax, alpha-beta, qsearch, mate scores, principal line."""

from __future__ import annotations

from dataclasses import replace
from threading import Event

from chess_observatory.core.fen import parse_fen
from chess_observatory.core.make import Board
from chess_observatory.core.movegen import generate_legal, in_check, legal_move_from_uci
from chess_observatory.core.moves import move_to
from chess_observatory.core.squares import parse_square
from chess_observatory.search.engine import (
    MATE_SCORE,
    SearchContext,
    iterative_search,
    negamax,
    qsearch,
    resolve_context,
    search,
)
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import ParamRegistry
from chess_observatory.search.tt import Bound, TranspositionTable, TTEntry

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
MATE_POSITION = "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1"


def _context() -> SearchContext:
    return SearchContext(
        limits=SearchLimits(depth=2),
        tt=TranspositionTable(capacity=4096),
        evaluate=lambda position: 0.0,
        max_depth=2,
    )


def _move_of(move: int) -> int:
    return int(move_to(move))


def test_qsearch_reports_mate_for_an_checkmated_side_to_move() -> None:
    board = Board(parse_fen(MATE_POSITION))
    board.make(legal_move_from_uci(board, "a1a8"))
    assert in_check(board)
    score = qsearch(board, float("-inf"), float("inf"), ply=1, ctx=_context())
    assert score == -MATE_SCORE + 1


def test_search_finds_mate_in_one() -> None:
    board = Board(parse_fen(MATE_POSITION))
    score, line = search(board, _context())
    assert score > 0.0
    assert len(line) == 1
    assert _move_of(line[0]) == parse_square("a8")


def test_search_on_the_start_position_returns_a_legal_principal_line() -> None:
    board = Board(parse_fen(START))
    score, line = search(board, _context())
    assert isinstance(score, float)
    assert line
    assert line[0] in list(generate_legal(board))
    assert board.undo_depth == 0


def test_negamax_returns_a_float_score() -> None:
    board = Board(parse_fen(START))
    assert isinstance(negamax(board, float("-inf"), float("inf"), 2, 0, _context()), float)


def test_transposition_table_is_reused_across_searches() -> None:
    board = Board(parse_fen(START))
    ctx = _context()
    first_score, _first_line = search(board, ctx)
    second_score, _second_line = search(board, ctx)
    stores, hits, _misses = ctx.tt.stats
    assert stores > 0
    assert hits > 0
    assert first_score == second_score
    assert board.undo_depth == 0


def test_evaluate_uses_the_context_value() -> None:
    ctx = _context()
    board = Board(parse_fen(START))
    assert ctx.evaluate(board) == 0.0


def test_resolve_context_maps_registry_knobs_into_the_engine() -> None:
    context = resolve_context(
        limits=SearchLimits(depth=2),
        params=ParamRegistry(),
        evaluate=lambda position: 0.0,
        is_draw=None,
    )
    assert context.max_depth == 2
    assert context.tt.capacity > 0
    assert context.tt.size == 0
    assert context.delta_prune is True
    assert context.pvs is True
    assert context.trace is not None
    assert context.trace.max_records == 32


def test_resolve_context_reads_custom_registry_values() -> None:
    params = ParamRegistry().with_values(
        {
            "search.max_depth": 7,
            "search.hash_mb": 64,
            "search.delta_prune": 0,
            "search.pvs": 0,
            "search.multipv": 3,
        }
    )
    context = resolve_context(
        limits=SearchLimits(),
        params=params,
        evaluate=lambda position: 0.0,
    )
    assert context.max_depth == 7
    assert context.tt.capacity > 0
    assert context.delta_prune is False
    assert context.pvs is False
    assert context.multipv == 3


def test_resolve_context_honours_a_depth_override() -> None:
    context = resolve_context(
        limits=SearchLimits(depth=2),
        params=ParamRegistry(),
        evaluate=lambda position: 0.0,
        max_depth=7,
    )
    assert context.max_depth == 7


def test_tt_lower_bound_cuts_off_above_beta() -> None:
    board = Board(parse_fen(START))
    ctx = _context()
    ctx.tt.store(TTEntry(key=board.key, depth=2, flag=Bound.LOWER, value=500.0))
    assert negamax(board, float("-inf"), 400.0, 2, 0, ctx) == 500.0


def test_tt_upper_bound_cuts_off_below_alpha() -> None:
    board = Board(parse_fen(START))
    ctx = _context()
    ctx.tt.store(TTEntry(key=board.key, depth=2, flag=Bound.UPPER, value=-500.0))
    assert negamax(board, -400.0, float("inf"), 2, 0, ctx) == -500.0


def test_iterative_search_reports_a_complete_result() -> None:
    board = Board(parse_fen(START))
    ctx = resolve_context(
        limits=SearchLimits(depth=2),
        params=ParamRegistry(),
        evaluate=material_evaluate,
    )
    result = iterative_search(board, ctx, effort="test")
    assert result.depth == 2
    assert result.pv
    assert result.pv[0] in list(generate_legal(board))
    assert result.nodes > 0
    assert result.aborted is False
    assert result.lines[0].pv == result.pv
    assert board.undo_depth == 0


def test_iterative_search_stops_at_the_node_limit() -> None:
    board = Board(parse_fen(START))
    ctx = resolve_context(
        limits=SearchLimits(nodes=80, depth=20),
        params=ParamRegistry(),
        evaluate=material_evaluate,
    )
    result = iterative_search(board, ctx)
    assert result.aborted is True
    assert result.nodes >= 80
    assert result.depth >= 0


def test_iterative_search_honours_cancellation() -> None:
    board = Board(parse_fen(START))
    cancel = Event()
    cancel.set()
    ctx = resolve_context(
        limits=SearchLimits(depth=20),
        params=ParamRegistry(),
        evaluate=material_evaluate,
    )
    result = iterative_search(board, replace(ctx, cancel=cancel))
    assert result.aborted is True
    assert result.depth == 0


def test_iterative_search_detects_insufficient_material() -> None:
    board = Board(parse_fen("4k3/8/8/8/8/8/8/4K3 w - - 0 1"))
    ctx = resolve_context(
        limits=SearchLimits(depth=2),
        params=ParamRegistry(),
        evaluate=material_evaluate,
    )
    assert iterative_search(board, ctx).score == 0.0


def test_iterative_search_detects_the_fifty_move_rule() -> None:
    board = Board(parse_fen("4k3/8/8/8/8/8/R7/4K3 w - - 100 80"))
    ctx = resolve_context(
        limits=SearchLimits(depth=2),
        params=ParamRegistry(),
        evaluate=material_evaluate,
    )
    assert iterative_search(board, ctx).score == 0.0


def test_iterative_search_reports_multipv_lines() -> None:
    board = Board(parse_fen(START))
    params = ParamRegistry().with_values({"search.multipv": 3})
    ctx = resolve_context(
        limits=SearchLimits(depth=2),
        params=params,
        evaluate=material_evaluate,
    )
    result = iterative_search(board, ctx)
    assert len(result.lines) == 3
    assert [line.rank for line in result.lines] == [1, 2, 3]
