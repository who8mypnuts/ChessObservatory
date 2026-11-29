"""Draw detection for the own engine (Phase 2, step 5)."""

from __future__ import annotations

from collections.abc import Sequence

from chess_observatory.core.pieces import Color, PieceType
from chess_observatory.core.position import BoardView
from chess_observatory.core.squares import file_of, rank_of, squares

FIFTY_MOVE_HALFMOVES = 100


def insufficient_material(board: BoardView) -> bool:
    """True for dead positions where neither side can force mate."""
    for color in Color:
        if board.pieces(color, PieceType.PAWN):
            return False
        if board.pieces(color, PieceType.ROOK) or board.pieces(color, PieceType.QUEEN):
            return False

    white_knights = board.pieces(Color.WHITE, PieceType.KNIGHT).bit_count()
    white_bishops = board.pieces(Color.WHITE, PieceType.BISHOP).bit_count()
    black_knights = board.pieces(Color.BLACK, PieceType.KNIGHT).bit_count()
    black_bishops = board.pieces(Color.BLACK, PieceType.BISHOP).bit_count()
    white_minors = white_knights + white_bishops
    black_minors = black_knights + black_bishops

    if white_minors == 0 and black_minors == 0:
        return True
    if white_minors <= 1 and black_minors == 0:
        return True
    if black_minors <= 1 and white_minors == 0:
        return True

    # K+B vs K+B with both bishops on the same colour complex is dead.
    if white_knights == 0 and black_knights == 0 and white_bishops == 1 and black_bishops == 1:
        white_square = next(squares(board.pieces(Color.WHITE, PieceType.BISHOP)))
        black_square = next(squares(board.pieces(Color.BLACK, PieceType.BISHOP)))
        return (file_of(white_square) + rank_of(white_square)) % 2 == (
            file_of(black_square) + rank_of(black_square)
        ) % 2
    return False


def repetition_count(key: int, path: Sequence[int], history_keys: Sequence[int] = ()) -> int:
    """How many times ``key`` already appears in the ancestor/history keys."""
    return path.count(key) + list(history_keys).count(key)


def is_draw(
    board: BoardView,
    key: int,
    *,
    path: Sequence[int] = (),
    history_keys: Sequence[int] = (),
) -> bool:
    """Fifty-move, insufficient-material or twofold-repetition draw."""
    if board.halfmove >= FIFTY_MOVE_HALFMOVES:
        return True
    if insufficient_material(board):
        return True
    return repetition_count(key, path, history_keys) >= 1
