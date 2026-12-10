"""Immutable position snapshots.

A :class:`Position` is the value type other layers receive. It never mutates;
search and make/unmake use :class:`chess_observatory.core.board.Board`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from chess_observatory.core.errors import InvalidPositionError
from chess_observatory.core.moves import Move
from chess_observatory.core.pieces import Color, PieceType, piece_color, piece_type
from chess_observatory.core.squares import bits, lsb

if TYPE_CHECKING:
    from collections.abc import Sequence

CASTLE_WHITE_KING: int = 1
CASTLE_WHITE_QUEEN: int = 2
CASTLE_BLACK_KING: int = 4
CASTLE_BLACK_QUEEN: int = 8
CASTLE_ALL: int = 15


@dataclass(frozen=True, slots=True)
class Position:
    """An immutable chess position.

    Attributes:
        pieces: 13-entry tuple; index 0 is unused, indices 1..12 are piece
            bitboards.
        occupancy: per-colour occupancy, indexed by ``Color``.
        mailbox: 64 bytes, one piece code per square (0 = empty).
        side_to_move: side to play.
        castling: four-bit castling-rights mask.
        ep_square: en-passant target square, or ``-1``.
        halfmove_clock: plies since the last pawn move or capture.
        fullmove_number: starts at 1, increments after Black's move.
        variant_note: free-form provenance for non-standard snapshots.
    """

    pieces: tuple[int, ...]
    occupancy: tuple[int, int]
    mailbox: bytes
    side_to_move: Color
    castling: int
    ep_square: int
    halfmove_clock: int
    fullmove_number: int
    variant_note: str = ""

    @property
    def occupied(self) -> int:
        """All occupied squares."""

        return self.occupancy[0] | self.occupancy[1]

    def piece_at(self, square: int) -> int:
        """Return the piece code on *square* (0 = empty)."""

        return self.mailbox[square]

    def king_square(self, color: Color) -> int:
        """Return the square of *color*'s king.

        Raises:
            InvalidPositionError: if there is no king of that colour.
        """

        board = self.pieces[int(color) * 6 + int(PieceType.KING)]
        if not board:
            raise InvalidPositionError(f"{color.name.lower()} has no king")
        return lsb(board)

    def copy(self) -> Position:
        """Return the position itself; snapshots are immutable."""

        return self

    def pieces_of(self, color: Color, kind: PieceType) -> int:
        """Return the bitboard for one colour/type pair."""

        return self.pieces[int(color) * 6 + int(kind)]

    def all_pieces(self, color: Color) -> tuple[int, ...]:
        """Return bitboards for every piece type of *color*."""

        base = int(color) * 6
        return self.pieces[base + 1 : base + 7]

    def occupied_squares(self) -> Sequence[int]:
        """Return all occupied square indices."""

        return tuple(bits(self.occupied))

    def __str__(self) -> str:  # pragma: no cover - debugging convenience
        from chess_observatory.core.fen import emit_fen

        return emit_fen(self)


def position_from_board_fields(
    pieces: Sequence[int],
    occupancy: Sequence[int],
    mailbox: bytes | bytearray,
    side_to_move: Color,
    castling: int,
    ep_square: int,
    halfmove_clock: int,
    fullmove_number: int,
    variant_note: str = "",
) -> Position:
    """Build a snapshot from raw board fields.

    This is the single conversion point used by :class:`Board`; keeping it here
    avoids a circular import while preserving immutability outside ``core``.
    """

    return Position(
        pieces=tuple(pieces),
        occupancy=(int(occupancy[0]), int(occupancy[1])),
        mailbox=bytes(mailbox),
        side_to_move=side_to_move,
        castling=castling,
        ep_square=ep_square,
        halfmove_clock=halfmove_clock,
        fullmove_number=fullmove_number,
        variant_note=variant_note,
    )


def piece_color_safe(piece: int) -> Color | None:
    """Return the colour of *piece*, or ``None`` for an empty square."""

    if piece == 0:
        return None
    return piece_color(piece)


def piece_type_safe(piece: int) -> PieceType | None:
    """Return the type of *piece*, or ``None`` for an empty square."""

    if piece == 0:
        return None
    return piece_type(piece)


def legal_moves_of(position: Position) -> list[Move]:
    """Generate legal moves for an immutable snapshot."""

    from chess_observatory.core.board import Board
    from chess_observatory.core.movegen import generate_legal

    return generate_legal(Board.from_position(position))


# Re-exported so callers can keep a single core import for common values.
LegalMoveList = list[Move]
