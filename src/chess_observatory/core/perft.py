"""Perft entry points.

The implementation lives with move generation so the hot loop stays in one
module; this file is the stable import path for tests, benchmarks and CLI.
"""

from __future__ import annotations

from chess_observatory.core.board import Board
from chess_observatory.core.movegen import perft, perft_divide

__all__ = ["perft", "perft_divide", "perft_fen"]


def perft_fen(fen: str, depth: int) -> int:
    """Run perft from a FEN string."""

    return perft(Board.from_fen(fen), depth)
