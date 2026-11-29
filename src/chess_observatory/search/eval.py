"""A small, deterministic material evaluator for the own engine.

Phase 4 owns the real feature-registry evaluator. This module exists so the
Phase 2 search, CLI, UCI server and tests have a dependency-free default that is
stable across processes.
"""

from __future__ import annotations

from chess_observatory.core.attacks import PIECE_VALUES
from chess_observatory.core.pieces import Color, PieceType
from chess_observatory.core.position import BoardView

EVAL_PIECES = (
    PieceType.PAWN,
    PieceType.KNIGHT,
    PieceType.BISHOP,
    PieceType.ROOK,
    PieceType.QUEEN,
)


def material_balance(board: BoardView, color: Color) -> float:
    """Material score for ``color`` in centipawns."""
    total = 0.0
    for piece_type in EVAL_PIECES:
        total += PIECE_VALUES[piece_type] * (
            board.pieces(color, piece_type).bit_count()
            - board.pieces(color.opposite, piece_type).bit_count()
        )
    return total


def material_evaluate(board: BoardView) -> float:
    """Material evaluation from the side-to-move perspective.

    A small tempo bonus keeps equal positions from looking perfectly flat while
    remaining deterministic.
    """
    return material_balance(board, board.side) + 10.0
