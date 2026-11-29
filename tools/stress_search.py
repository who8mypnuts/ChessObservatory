#!/usr/bin/env python3
"""Phase 2 stress gate: random positions at depth 6, clean PVs, no exceptions.

Usage::

    uv run python tools/stress_search.py --positions 10000 --depth 6
"""

from __future__ import annotations

import argparse
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import chess

from chess_observatory.core.fen import parse_fen
from chess_observatory.core.make import Board
from chess_observatory.core.movegen import generate_legal
from chess_observatory.core.moves import same_move
from chess_observatory.search.engine import iterative_search, resolve_context
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import ParamRegistry

PIECES = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)


@dataclass(frozen=True, slots=True)
class StressReport:
    """Summary of one stress run."""

    positions: int
    depth: int
    nodes: int
    elapsed_ms: float
    failures: tuple[str, ...]

    @property
    def nps(self) -> float:
        return self.nodes / (self.elapsed_ms / 1000.0) if self.elapsed_ms > 0.0 else 0.0

    @property
    def clean(self) -> bool:
        return not self.failures


def random_fens(count: int, seed: int) -> list[str]:
    """Return ``count`` unique, legal, non-terminal sparse positions."""
    rng = random.Random(seed)
    fens: list[str] = []
    seen: set[str] = set()
    attempts = 0
    while len(fens) < count and attempts < count * 500:
        attempts += 1
        board = chess.Board(None)
        assert board is not None
        squares = rng.sample(range(64), rng.randint(4, 8))
        white_king, black_king = squares[0], squares[1]
        if chess.square_distance(white_king, black_king) <= 1:
            continue
        board.set_piece_at(white_king, chess.Piece(chess.KING, chess.WHITE))
        board.set_piece_at(black_king, chess.Piece(chess.KING, chess.BLACK))
        for square in squares[2:]:
            color = chess.WHITE if rng.random() < 0.5 else chess.BLACK
            board.set_piece_at(square, chess.Piece(rng.choice(PIECES), color))
        board.turn = chess.WHITE if rng.random() < 0.5 else chess.BLACK
        if not board.is_valid() or board.is_game_over():
            continue
        fen = board.fen()
        if fen not in seen:
            seen.add(fen)
            fens.append(fen)
    if len(fens) < count:
        raise RuntimeError(f"only generated {len(fens)} of {count} positions")
    return fens


def pv_is_legal(fen: str, pv: tuple[int, ...]) -> bool:
    """True when ``pv`` is legal move-by-move from ``fen``."""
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


def _stress_chunk(args: tuple[list[str], int]) -> tuple[int, list[str]]:
    """Search one chunk of positions; returns ``(nodes, failures)``."""
    fens, depth = args
    failures: list[str] = []
    nodes = 0
    for fen in fens:
        board = Board(parse_fen(fen))
        context = resolve_context(
            limits=SearchLimits(depth=depth),
            params=ParamRegistry(),
            evaluate=material_evaluate,
        )
        try:
            result = iterative_search(board, context)
        except Exception as exc:
            failures.append(f"{fen}: {type(exc).__name__}: {exc}")
            continue
        nodes += result.nodes
        if board.undo_depth != 0 or not board.is_consistent():
            failures.append(f"{fen}: board not restored")
        elif result.depth < 1:
            failures.append(f"{fen}: no completed depth")
        elif not pv_is_legal(fen, result.pv):
            failures.append(f"{fen}: illegal PV {result.pv!r}")
    return (nodes, failures)


def stress(positions: int, depth: int, seed: int, workers: int = 1) -> StressReport:
    """Search every generated position and collect failures.

    ``workers > 1`` splits the positions into contiguous chunks and merges the
    reports in chunk order, so the failure list stays deterministic.
    """
    fens = random_fens(positions, seed)
    started = time.perf_counter()
    worker_count = max(1, min(workers, len(fens)))
    if worker_count == 1:
        nodes, failures = _stress_chunk((fens, depth))
    else:
        chunk_size = (len(fens) + worker_count - 1) // worker_count
        chunks = [fens[index : index + chunk_size] for index in range(0, len(fens), chunk_size)]
        with ProcessPoolExecutor(max_workers=worker_count) as executor:
            results = list(executor.map(_stress_chunk, [(chunk, depth) for chunk in chunks]))
        nodes = sum(result[0] for result in results)
        failures = [failure for result in results for failure in result[1]]
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return StressReport(
        positions=len(fens),
        depth=depth,
        nodes=nodes,
        elapsed_ms=elapsed_ms,
        failures=tuple(failures),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--positions", type=int, default=10_000)
    parser.add_argument("--depth", type=int, default=6)
    parser.add_argument("--seed", type=int, default=20_261_127)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args(argv)

    report = stress(args.positions, args.depth, args.seed, workers=args.workers)
    print(
        f"stress: {report.positions} positions at depth {report.depth} "
        f"with {args.workers} workers, {report.nodes} nodes, "
        f"{report.elapsed_ms / 1000.0:.1f}s, {report.nps:.0f} nps"
    )
    if report.failures:
        print(f"FAILURES ({len(report.failures)}):")
        for failure in report.failures[:20]:
            print(f"  - {failure}")
        return 1
    print("all positions clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
