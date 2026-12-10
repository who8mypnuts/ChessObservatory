"""Colours, piece types, and piece encoding.

A piece is an integer code in ``1..12``: ``colour * 6 + piece_type``.
Zero means an empty square.
"""

from __future__ import annotations

from enum import IntEnum
from typing import Final


class Color(IntEnum):
    """Side to move / piece owner."""

    WHITE = 0
    BLACK = 1

    @property
    def opposite(self) -> Color:
        return Color.BLACK if self is Color.WHITE else Color.WHITE


class PieceType(IntEnum):
    """Piece kind, independent of colour."""

    PAWN = 1
    KNIGHT = 2
    BISHOP = 3
    ROOK = 4
    QUEEN = 5
    KING = 6


EMPTY: Final = 0

WHITE_PAWN: Final = 1
WHITE_KNIGHT: Final = 2
WHITE_BISHOP: Final = 3
WHITE_ROOK: Final = 4
WHITE_QUEEN: Final = 5
WHITE_KING: Final = 6
BLACK_PAWN: Final = 7
BLACK_KNIGHT: Final = 8
BLACK_BISHOP: Final = 9
BLACK_ROOK: Final = 10
BLACK_QUEEN: Final = 11
BLACK_KING: Final = 12

PIECE_CHARS: Final = ".PNBRQKpnbrqk"
CHAR_TO_PIECE: Final = {char: code for code, char in enumerate(PIECE_CHARS) if char != "."}


def make_piece(color: Color, piece_type: PieceType) -> int:
    """Pack a colour and piece type into a piece code."""

    return int(color) * 6 + int(piece_type)


def piece_color(piece: int) -> Color:
    """Return the colour of *piece*.

    Raises:
        ValueError: for the empty-square code.
    """

    if piece == EMPTY:
        raise ValueError("the empty square has no colour")
    return Color((piece - 1) // 6)


def piece_type(piece: int) -> PieceType:
    """Return the type of *piece*.

    Raises:
        ValueError: for the empty-square code.
    """

    if piece == EMPTY:
        raise ValueError("the empty square has no piece type")
    return PieceType((piece - 1) % 6 + 1)


def piece_char(piece: int) -> str:
    """Return the FEN character for *piece* (``.`` for empty)."""

    if not 0 <= piece < len(PIECE_CHARS):
        raise ValueError(f"invalid piece code: {piece}")
    return PIECE_CHARS[piece]


def piece_from_char(char: str) -> int:
    """Return the piece code for a FEN character (``.`` is empty)."""

    try:
        return CHAR_TO_PIECE[char]
    except KeyError as exc:
        raise ValueError(f"invalid piece character: {char!r}") from exc
