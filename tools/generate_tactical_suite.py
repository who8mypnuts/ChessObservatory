#!/usr/bin/env python3
"""Generate the deterministic Phase 2 tactical suite.

The suite is a JSON file of sparse, legal positions in which the side to move
has a forced mate in one, two or three moves. Each entry records the FEN, one
verified mating move, and the exact mate distance. ``python-chess`` is the
oracle here; it is a test-only dependency, so this tool never touches ``src/``.

Usage::

    uv run python tools/generate_tactical_suite.py --count 300
    uv run python tools/generate_tactical_suite.py --check
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any

import chess

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "tests" / "data" / "tactical_suite.json"
DEFAULT_SEED = 20_261_127
PIECE_TYPES = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)


def _mate_move(
    board: chess.Board,
    moves: int,
    memo: dict[tuple[Any, int], chess.Move | None],
) -> chess.Move | None:
    """Return a move that forces mate within ``moves`` full moves, or ``None``."""
    if moves < 1:
        return None
    key = (board._transposition_key(), moves)
    if key in memo:
        return memo[key]

    result: chess.Move | None = None
    for move in list(board.legal_moves):
        board.push(move)
        if board.is_checkmate():
            board.pop()
            result = move
            break
        replies = list(board.legal_moves)
        if replies and moves > 1:
            forced = True
            for reply in replies:
                board.push(reply)
                follow_up = _mate_move(board, moves - 1, memo)
                board.pop()
                if follow_up is None:
                    forced = False
                    break
            if forced:
                board.pop()
                result = move
                break
        board.pop()

    memo[key] = result
    return result


def _exact_mate(
    board: chess.Board, memo: dict[tuple[Any, int], chess.Move | None]
) -> tuple[int, chess.Move] | None:
    """Return ``(moves, mating_move)`` for the shortest forced mate in 1..3."""
    for moves in (1, 2, 3):
        move = _mate_move(board, moves, memo)
        if move is not None:
            return (moves, move)
    return None


def _random_position(rng: random.Random) -> chess.Board | None:
    squares = rng.sample(range(64), rng.randint(4, 7))
    white_king, black_king = squares[0], squares[1]
    if chess.square_distance(white_king, black_king) <= 1:
        return None

    board = chess.Board(None)
    assert board is not None
    board.set_piece_at(white_king, chess.Piece(chess.KING, chess.WHITE))
    board.set_piece_at(black_king, chess.Piece(chess.KING, chess.BLACK))
    for square in squares[2:]:
        color = chess.WHITE if rng.random() < 0.6 else chess.BLACK
        board.set_piece_at(square, chess.Piece(rng.choice(PIECE_TYPES), color))
    board.turn = chess.WHITE if rng.random() < 0.5 else chess.BLACK
    return board if board.is_valid() else None


def generate(count: int, seed: int) -> dict[str, object]:
    """Generate ``count`` labelled mate positions with a fixed seed."""
    rng = random.Random(seed)
    memo: dict[tuple[Any, int], chess.Move | None] = {}
    positions: list[dict[str, object]] = []
    attempts = 0
    max_attempts = count * 400

    while len(positions) < count and attempts < max_attempts:
        attempts += 1
        board = _random_position(rng)
        if board is None:
            continue
        found = _exact_mate(board, memo)
        if found is None:
            continue
        moves, move = found
        positions.append(
            {
                "fen": board.fen(),
                "best_move": move.uci(),
                "mate_in": moves,
            }
        )

    if len(positions) < count:
        raise SystemExit(f"only generated {len(positions)} of {count} positions")

    positions.sort(key=lambda entry: (int(entry["mate_in"]), str(entry["fen"])))
    return {
        "version": 1,
        "seed": seed,
        "generated_by": "tools/generate_tactical_suite.py",
        "oracle": "python-chess",
        "positions": positions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true", help="regenerate and compare with the file")
    args = parser.parse_args(argv)

    suite = generate(args.count, args.seed)
    text = json.dumps(suite, indent=2, sort_keys=False) + "\n"

    if args.check:
        if not args.output.is_file():
            print(f"missing {args.output}", file=sys.stderr)
            return 1
        if args.output.read_text(encoding="utf-8") != text:
            print(f"{args.output} is stale; regenerate it", file=sys.stderr)
            return 1
        print(f"tactical suite: {len(suite['positions'])} positions \u2014 ok")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8")
    counts = {1: 0, 2: 0, 3: 0}
    for entry in suite["positions"]:
        counts[int(entry["mate_in"])] += 1
    print(f"wrote {args.output}: {len(suite['positions'])} positions {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
