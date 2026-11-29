"""Deterministic root-splitting across worker processes (Phase 2, step 11)."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from chess_observatory.core.attacks import in_check
from chess_observatory.core.make import Board
from chess_observatory.core.movegen import generate_legal
from chess_observatory.core.position import BoardView, Position
from chess_observatory.search.engine import (
    MATE_SCORE,
    PVLine,
    SearchContext,
    SearchMode,
    SearchResult,
    iterative_search,
    resolve_context,
    search_move,
)
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import ParamRegistry
from chess_observatory.search.tt import Bound


@dataclass(frozen=True, slots=True)
class RootResult:
    """One worker's result for one root move."""

    move: int
    score: float
    line: tuple[int, ...]
    nodes: int


def _worker(
    position: Position,
    move: int,
    depth: int,
    limits: SearchLimits,
    mode: SearchMode,
    evaluate: Callable[[BoardView], float],
    param_values: dict[str, float],
) -> RootResult:
    """Search one root move in this process and return its result."""
    board = Board(position)
    context = resolve_context(
        limits=limits,
        params=ParamRegistry.from_dict(param_values),
        evaluate=evaluate,
        max_depth=depth,
        mode=mode,
    )
    score, line = search_move(board, context, move, depth=depth)
    return RootResult(
        move=move, score=score, line=tuple(line), nodes=context.trace.nodes if context.trace else 0
    )


def merge_root_results(results: list[RootResult], root_order: list[int]) -> list[RootResult]:
    """Stable deterministic merge: score descending, then root-move order."""
    rank = {move: index for index, move in enumerate(root_order)}
    return sorted(results, key=lambda result: (-result.score, rank.get(result.move, len(rank))))


def search_parallel(
    board: Board,
    ctx: SearchContext,
    *,
    workers: int = 2,
    depth: int | None = None,
    evaluate: Callable[[BoardView], float] = material_evaluate,
    params: ParamRegistry | None = None,
) -> SearchResult:
    """Split the root across processes and merge at equal depth deterministically.

    The worker processes use ``material_evaluate`` by default; pass another
    module-level function when a custom evaluation is needed. Pass ``params`` to
    carry registry overrides into the workers; without it they use the defaults.
    Per-worker transposition tables are intentionally not shared, so the merge
    is stable only at equal depth.
    """
    params = params or ParamRegistry()
    moves = list(generate_legal(board))
    if not moves:
        score = -MATE_SCORE if in_check(board) else 0.0
        return SearchResult(
            score=score,
            bound=Bound.EXACT,
            pv=(),
            depth=0,
            seldepth=0,
            nodes=0,
            nps=0.0,
            elapsed_ms=0.0,
            tt_stats=(0, 0, 0),
            cutoffs=0,
            pv_changes=0,
            effort="parallel",
            aborted=False,
            lines=(),
        )
    if workers <= 1:
        return iterative_search(board, ctx, effort="parallel", max_depth=depth)

    node_depth = depth if depth is not None else ctx.max_depth
    position = board.to_position()
    param_values = params.to_dict()
    started = time.monotonic() * 1000.0
    with ProcessPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(
                _worker,
                position,
                move,
                node_depth,
                ctx.limits,
                ctx.mode,
                evaluate,
                param_values,
            )
            for move in moves
        ]
        results = [future.result() for future in futures]
    elapsed = time.monotonic() * 1000.0 - started
    merged = merge_root_results(results, moves)
    count = max(1, min(ctx.multipv, len(merged)))
    lines = tuple(
        PVLine(rank=index + 1, score=result.score, pv=result.line)
        for index, result in enumerate(merged[:count])
    )
    best = merged[0]
    nodes = sum(result.nodes for result in results)
    return SearchResult(
        score=best.score,
        bound=Bound.EXACT,
        pv=best.line,
        depth=node_depth,
        seldepth=node_depth,
        nodes=nodes,
        nps=(nodes / (elapsed / 1000.0)) if elapsed > 0.0 else 0.0,
        elapsed_ms=elapsed,
        tt_stats=(0, 0, 0),
        cutoffs=0,
        pv_changes=0,
        effort="parallel",
        aborted=False,
        lines=lines,
    )
