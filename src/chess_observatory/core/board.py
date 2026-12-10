"""Mutable working board for search and make/unmake.

The immutable :class:`~chess_observatory.core.position.Position` is the public
value type. ``Board`` exists so the hot loop can avoid reallocating tuples on
every ply.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from chess_observatory.core.errors import InvalidPositionError
from chess_observatory.core.moves import Move
from chess_observatory.core.pieces import Color, PieceType, make_piece
from chess_observatory.core.position import Position, position_from_board_fields
from chess_observatory.core.squares import bit, lsb
from chess_observatory.core.zobrist import PIECE_KEYS, compute_key

if TYPE_CHECKING:
    from chess_observatory.core.make import Undo


class Board:
    """A mutable position with an incremental Zobrist key."""

    __slots__ = (
        "pieces",
        "occupancy",
        "mailbox",
        "side_to_move",
        "castling",
        "ep_square",
        "halfmove_clock",
        "fullmove_number",
        "variant_note",
        "key",
    )

    def __init__(self, position: Position) -> None:
        self.pieces: list[int] = list(position.pieces)
        self.occupancy: list[int] = [position.occupancy[0], position.occupancy[1]]
        self.mailbox: bytearray = bytearray(position.mailbox)
        self.side_to_move: Color = position.side_to_move
        self.castling: int = position.castling
        self.ep_square: int = position.ep_square
        self.halfmove_clock: int = position.halfmove_clock
        self.fullmove_number: int = position.fullmove_number
        self.variant_note: str = position.variant_note
        self.key: int = compute_key(self)

    @classmethod
    def start(cls) -> Board:
        """Return the standard initial position."""

        from chess_observatory.core.fen import STARTING_FEN, parse_fen

        return cls(parse_fen(STARTING_FEN))

    @classmethod
    def from_fen(cls, fen: str, *, strict: bool = True) -> Board:
        """Build a board from FEN."""

        from chess_observatory.core.fen import parse_fen

        return cls(parse_fen(fen, strict=strict))

    @classmethod
    def from_position(cls, position: Position) -> Board:
        """Copy a snapshot into a mutable board."""

        return cls(position)

    def to_position(self) -> Position:
        """Take an immutable snapshot of the current board."""

        return position_from_board_fields(
            self.pieces,
            self.occupancy,
            self.mailbox,
            self.side_to_move,
            self.castling,
            self.ep_square,
            self.halfmove_clock,
            self.fullmove_number,
            self.variant_note,
        )

    @property
    def occupied(self) -> int:
        return self.occupancy[0] | self.occupancy[1]

    def piece_at(self, square: int) -> int:
        return self.mailbox[square]

    def king_square(self, color: Color) -> int:
        king_board = self.pieces[int(color) * 6 + int(PieceType.KING)]
        if not king_board:
            raise InvalidPositionError(f"{color.name.lower()} has no king")
        return lsb(king_board)

    def pieces_of(self, color: Color, kind: PieceType) -> int:
        return self.pieces[int(color) * 6 + int(kind)]

    def legal_moves(self) -> list[Move]:
        from chess_observatory.core.movegen import generate_legal

        return generate_legal(self)

    def make_move(self, move: Move) -> Undo:
        """Apply *move* and return an undo record."""

        from chess_observatory.core.make import make_move

        return make_move(self, move)

    def unmake_move(self, move: Move, undo: Undo) -> None:
        """Undo a move previously applied with :meth:`make_move`."""

        from chess_observatory.core.make import unmake_move

        unmake_move(self, move, undo)

    def _remove(self, square: int) -> int:
        """Remove and return the piece on *square*, updating bitboards/key."""

        code = self.mailbox[square]
        if code == 0:
            raise InvalidPositionError(f"cannot remove a piece from empty square {square}")
        bb = bit(square)
        self.pieces[code] &= ~bb
        self.occupancy[(code - 1) // 6] &= ~bb
        self.mailbox[square] = 0
        self.key ^= PIECE_KEYS[code - 1][square]
        return code

    def _add(self, square: int, code: int) -> None:
        """Put *code* on *square*, updating bitboards/key."""

        if self.mailbox[square] != 0:
            raise InvalidPositionError(f"square {square} is already occupied")
        bb = bit(square)
        self.pieces[code] |= bb
        self.occupancy[(code - 1) // 6] |= bb
        self.mailbox[square] = code
        self.key ^= PIECE_KEYS[code - 1][square]


def empty_board() -> Board:
    """Return a board with no pieces, for tests and editors."""

    return Board(
        Position(
            pieces=(0,) * 13,
            occupancy=(0, 0),
            mailbox=bytes(64),
            side_to_move=Color.WHITE,
            castling=0,
            ep_square=-1,
            halfmove_clock=0,
            fullmove_number=1,
        )
    )


def board_with_piece(square: int, color: Color, kind: PieceType) -> Board:
    """Return an otherwise-empty board carrying one piece."""

    board = empty_board()
    board._add(square, make_piece(color, kind))
    return board
