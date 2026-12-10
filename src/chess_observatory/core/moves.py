"""Packed 32-bit moves.

Layout::

    bits  0..5   from square
    bits  6..11  to square
    bits 12..14  promotion piece type (0 = none)
    bits 15..19  flags

The encoding is deliberately small and plain so it can be stored in arrays and
passed across a kernel boundary later.
"""

from __future__ import annotations

from typing import Final

from chess_observatory.core.pieces import PieceType
from chess_observatory.core.squares import square_name

Move = int

FROM_MASK: Final = 0x3F
TO_SHIFT: Final = 6
PROMO_SHIFT: Final = 12
PROMO_MASK: Final = 0x7
FLAG_SHIFT: Final = 15

FLAG_CAPTURE: Final = 1 << 0
FLAG_EN_PASSANT: Final = 1 << 1
FLAG_CASTLE: Final = 1 << 2
FLAG_DOUBLE_PUSH: Final = 1 << 3
FLAG_PROMOTION: Final = 1 << 4

_PROMO_CHARS: Final = {int(PieceType.KNIGHT): "n", int(PieceType.BISHOP): "b", int(PieceType.ROOK): "r", int(PieceType.QUEEN): "q"}
_CHAR_TO_PROMO: Final = {"n": int(PieceType.KNIGHT), "b": int(PieceType.BISHOP), "r": int(PieceType.ROOK), "q": int(PieceType.QUEEN)}


def make_move(from_square: int, to_square: int, promo: int = 0, flags: int = 0) -> Move:
    """Pack a move."""

    if not (0 <= from_square < 64 and 0 <= to_square < 64):
        raise ValueError("move squares must be in 0..63")
    if promo and promo not in _PROMO_CHARS:
        raise ValueError(f"invalid promotion piece type: {promo}")
    if flags & ~0x1F:
        raise ValueError(f"unknown move flags: {flags}")
    return from_square | (to_square << TO_SHIFT) | (promo << PROMO_SHIFT) | (flags << FLAG_SHIFT)


def move_from(move: Move) -> int:
    """Return the origin square of *move*."""

    return move & FROM_MASK


def move_to(move: Move) -> int:
    """Return the destination square of *move*."""

    return (move >> TO_SHIFT) & FROM_MASK


def move_promo(move: Move) -> int:
    """Return the promotion piece type of *move*, or 0."""

    return (move >> PROMO_SHIFT) & PROMO_MASK


def move_flags(move: Move) -> int:
    """Return the flag bits of *move*."""

    return move >> FLAG_SHIFT


def is_capture(move: Move) -> bool:
    return bool(move_flags(move) & FLAG_CAPTURE)


def is_en_passant(move: Move) -> bool:
    return bool(move_flags(move) & FLAG_EN_PASSANT)


def is_castle(move: Move) -> bool:
    return bool(move_flags(move) & FLAG_CASTLE)


def is_double_push(move: Move) -> bool:
    return bool(move_flags(move) & FLAG_DOUBLE_PUSH)


def is_promotion(move: Move) -> bool:
    return bool(move_flags(move) & FLAG_PROMOTION)


def move_to_uci(move: Move) -> str:
    """Render *move* in UCI notation, for example ``e2e4`` or ``e7e8q``."""

    text = f"{square_name(move_from(move))}{square_name(move_to(move))}"
    promo = move_promo(move)
    if promo:
        text += _PROMO_CHARS[promo]
    return text


def move_from_uci(uci: str) -> Move:
    """Parse a plain UCI move (flags are filled in by the caller).

    This helper only decodes geometry and promotion; it does not validate
    legality or infer capture/castle/en-passant flags.
    """

    if len(uci) not in (4, 5):
        raise ValueError(f"invalid UCI move: {uci!r}")
    try:
        from_square = (ord(uci[0]) - ord("a")) + (int(uci[1]) - 1) * 8
        to_square = (ord(uci[2]) - ord("a")) + (int(uci[3]) - 1) * 8
    except (ValueError, IndexError) as exc:
        raise ValueError(f"invalid UCI move: {uci!r}") from exc
    if not (0 <= from_square < 64 and 0 <= to_square < 64):
        raise ValueError(f"invalid UCI move: {uci!r}")
    promo = 0
    if len(uci) == 5:
        try:
            promo = _CHAR_TO_PROMO[uci[4].lower()]
        except KeyError as exc:
            raise ValueError(f"invalid promotion in UCI move: {uci!r}") from exc
    return make_move(from_square, to_square, promo)


MoveList = list[Move]
