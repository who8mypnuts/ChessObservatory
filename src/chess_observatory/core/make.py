"""Make and unmake moves with compact undo records.

Every field is updated incrementally, including the Zobrist key. Unmake
restores the exact previous state; tests assert the key matches a full
recompute after every move.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from chess_observatory.core.errors import IllegalMoveError
from chess_observatory.core.moves import (
    FLAG_CAPTURE,
    FLAG_CASTLE,
    FLAG_DOUBLE_PUSH,
    FLAG_EN_PASSANT,
    FLAG_PROMOTION,
    Move,
    move_flags,
    move_from,
    move_promo,
    move_to,
)
from chess_observatory.core.pieces import Color, PieceType, make_piece
from chess_observatory.core.squares import file_of
from chess_observatory.core.zobrist import (
    CASTLING_KEYS,
    EP_KEYS,
    SIDE_KEY,
)

if TYPE_CHECKING:
    from chess_observatory.core.board import Board

# Per-square castling rights that survive a move from/to that square.
_CASTLE_CLEAR: list[int] = [15] * 64
_CASTLE_CLEAR[4] &= ~(1 | 2)  # e1: white king
_CASTLE_CLEAR[7] &= ~1  # h1: white kingside rook
_CASTLE_CLEAR[0] &= ~2  # a1: white queenside rook
_CASTLE_CLEAR[60] &= ~(4 | 8)  # e8: black king
_CASTLE_CLEAR[63] &= ~4  # h8: black kingside rook
_CASTLE_CLEAR[56] &= ~8  # a8: black queenside rook
CASTLE_CLEAR: tuple[int, ...] = tuple(_CASTLE_CLEAR)


class Undo(NamedTuple):
    """Everything needed to reverse one move."""

    moved: int
    captured: int
    castling: int
    ep_square: int
    halfmove_clock: int
    fullmove_number: int
    key: int


def _rook_move_squares(to_square: int) -> tuple[int, int]:
    """Return ``(from, to)`` for the rook in a castling move ending on *to*."""

    if file_of(to_square) == 6:  # kingside (g1/g8)
        return to_square + 1, to_square - 1
    return to_square - 2, to_square + 1  # queenside (c1/c8)


def make_move(board: Board, move: Move) -> Undo:
    """Apply *move* to *board* and return its undo record.

    Raises:
        IllegalMoveError: if the move does not name a piece owned by the side
            to move.
    """

    us = board.side_to_move
    them = us.opposite
    from_square = move_from(move)
    to_square = move_to(move)
    flags = move_flags(move)
    moved = board.mailbox[from_square]
    if moved == 0:
        raise IllegalMoveError(f"no piece on {from_square} for move {move}")
    if (moved - 1) // 6 != int(us):
        raise IllegalMoveError(f"side to move owns no piece on {from_square}")

    undo = Undo(
        moved=moved,
        captured=0,
        castling=board.castling,
        ep_square=board.ep_square,
        halfmove_clock=board.halfmove_clock,
        fullmove_number=board.fullmove_number,
        key=board.key,
    )

    captured = 0
    if flags & FLAG_EN_PASSANT:
        capture_square = to_square - 8 if us is Color.WHITE else to_square + 8
        captured = board._remove(capture_square)
    elif flags & FLAG_CAPTURE:
        captured = board._remove(to_square)

    board._remove(from_square)
    if flags & FLAG_PROMOTION:
        promo = move_promo(move)
        board._add(to_square, make_piece(us, PieceType(promo)))
    else:
        board._add(to_square, moved)

    if flags & FLAG_CASTLE:
        rook_from, rook_to = _rook_move_squares(to_square)
        rook = board._remove(rook_from)
        if (rook - 1) % 6 + 1 != int(PieceType.ROOK):
            raise IllegalMoveError("castling move does not find a rook")
        board._add(rook_to, rook)

    old_castling = board.castling
    board.castling &= CASTLE_CLEAR[from_square] & CASTLE_CLEAR[to_square]

    if board.castling != old_castling:
        board.key ^= CASTLING_KEYS[old_castling] ^ CASTLING_KEYS[board.castling]

    old_ep = board.ep_square
    if flags & FLAG_DOUBLE_PUSH:
        board.ep_square = (from_square + to_square) // 2
    else:
        board.ep_square = -1
    if old_ep != board.ep_square:
        if old_ep >= 0:
            board.key ^= EP_KEYS[file_of(old_ep)]
        if board.ep_square >= 0:
            board.key ^= EP_KEYS[file_of(board.ep_square)]

    if flags & FLAG_PROMOTION or flags & FLAG_CAPTURE:
        board.halfmove_clock = 0
    elif (moved - 1) % 6 + 1 == int(PieceType.PAWN):
        board.halfmove_clock = 0
    else:
        board.halfmove_clock += 1

    if us is Color.BLACK:
        board.fullmove_number += 1

    board.side_to_move = them
    board.key ^= SIDE_KEY

    undo = undo._replace(captured=captured)
    return undo


def unmake_move(board: Board, move: Move, undo: Undo) -> None:
    """Reverse *move* on *board* using *undo*."""

    us = board.side_to_move.opposite
    from_square = move_from(move)
    to_square = move_to(move)
    flags = move_flags(move)

    board._remove(to_square)
    board._add(from_square, undo.moved)

    if undo.captured:
        if flags & FLAG_EN_PASSANT:
            capture_square = to_square - 8 if us is Color.WHITE else to_square + 8
        else:
            capture_square = to_square
        board._add(capture_square, undo.captured)

    if flags & FLAG_CASTLE:
        rook_from, rook_to = _rook_move_squares(to_square)
        rook = board._remove(rook_to)
        board._add(rook_from, rook)

    board.castling = undo.castling
    board.ep_square = undo.ep_square
    board.halfmove_clock = undo.halfmove_clock
    board.fullmove_number = undo.fullmove_number
    board.side_to_move = us
    board.key = undo.key
