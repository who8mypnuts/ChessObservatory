"""Square indices, bitboard helpers, and precomputed attack geometry.

The board is a flat 0..63 index space: ``0 == a1`` and ``63 == h8``.
Bitboards are plain Python integers, one bit per square.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

Square = int
Bitboard = int

A1: Final = 0
B1: Final = 1
C1: Final = 2
D1: Final = 3
E1: Final = 4
F1: Final = 5
G1: Final = 6
H1: Final = 7
A8: Final = 56
B8: Final = 57
C8: Final = 58
D8: Final = 59
E8: Final = 60
F8: Final = 61
G8: Final = 62
H8: Final = 63

FILE_A: Final = 0x0101010101010101
FILE_B: Final = FILE_A << 1
FILE_C: Final = FILE_A << 2
FILE_D: Final = FILE_A << 3
FILE_E: Final = FILE_A << 4
FILE_F: Final = FILE_A << 5
FILE_G: Final = FILE_A << 6
FILE_H: Final = FILE_A << 7
FILE_MASKS: Final = (FILE_A, FILE_B, FILE_C, FILE_D, FILE_E, FILE_F, FILE_G, FILE_H)

RANK_1: Final = 0x00000000000000FF
RANK_2: Final = RANK_1 << 8
RANK_3: Final = RANK_1 << 16
RANK_4: Final = RANK_1 << 24
RANK_5: Final = RANK_1 << 32
RANK_6: Final = RANK_1 << 40
RANK_7: Final = RANK_1 << 48
RANK_8: Final = RANK_1 << 56
RANK_MASKS: Final = (RANK_1, RANK_2, RANK_3, RANK_4, RANK_5, RANK_6, RANK_7, RANK_8)

# Direction order: E, NE, N, NW, W, SW, S, SE.
DIRECTIONS: Final = (
    (1, 0),
    (1, 1),
    (0, 1),
    (-1, 1),
    (-1, 0),
    (-1, -1),
    (0, -1),
    (1, -1),
)
BISHOP_DIRECTIONS: Final = (1, 3, 5, 7)
ROOK_DIRECTIONS: Final = (0, 2, 4, 6)
QUEEN_DIRECTIONS: Final = tuple(range(8))


def square(file_index: int, rank_index: int) -> Square:
    """Return the square index for a zero-based file and rank."""

    if not (0 <= file_index < 8 and 0 <= rank_index < 8):
        raise ValueError(f"file/rank out of range: {file_index}, {rank_index}")
    return rank_index * 8 + file_index


def file_of(sq: Square) -> int:
    """Return the zero-based file of *sq* (a=0, h=7)."""

    return sq & 7


def rank_of(sq: Square) -> int:
    """Return the zero-based rank of *sq* (rank 1 = 0)."""

    return sq >> 3


def on_board(file_index: int, rank_index: int) -> bool:
    """Return whether a file/rank pair names a square."""

    return 0 <= file_index < 8 and 0 <= rank_index < 8


def bit(sq: Square) -> Bitboard:
    """Return the one-bit mask for *sq*."""

    return 1 << sq


def popcount(bb: Bitboard) -> int:
    """Return the number of set bits in *bb*."""

    return bb.bit_count()


def lsb(bb: Bitboard) -> Square:
    """Return the least-significant set bit index.

    Raises:
        ValueError: if *bb* is zero.
    """

    if not bb:
        raise ValueError("lsb() called with an empty bitboard")
    return (bb & -bb).bit_length() - 1


def msb(bb: Bitboard) -> Square:
    """Return the most-significant set bit index.

    Raises:
        ValueError: if *bb* is zero.
    """

    if not bb:
        raise ValueError("msb() called with an empty bitboard")
    return bb.bit_length() - 1


def bits(bb: Bitboard) -> Iterator[Square]:
    """Yield each set-bit index in *bb*, least significant first."""

    while bb:
        sq = (bb & -bb).bit_length() - 1
        yield sq
        bb &= bb - 1


def square_name(sq: Square) -> str:
    """Return the algebraic name of *sq*, for example ``e4``."""

    if not 0 <= sq < 64:
        raise ValueError(f"square out of range: {sq}")
    return f"{chr(ord('a') + file_of(sq))}{rank_of(sq) + 1}"


def square_from_name(name: str) -> Square:
    """Parse an algebraic square name, for example ``e4``."""

    if len(name) != 2 or name[0] not in "abcdefgh" or name[1] not in "12345678":
        raise ValueError(f"invalid square name: {name!r}")
    return square(ord(name[0]) - ord("a"), int(name[1]) - 1)


def _build_knight_attacks() -> tuple[Bitboard, ...]:
    table: list[Bitboard] = []
    for sq in range(64):
        f, r = file_of(sq), rank_of(sq)
        bb = 0
        for df, dr in ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)):
            nf, nr = f + df, r + dr
            if on_board(nf, nr):
                bb |= bit(square(nf, nr))
        table.append(bb)
    return tuple(table)


def _build_king_attacks() -> tuple[Bitboard, ...]:
    table: list[Bitboard] = []
    for sq in range(64):
        f, r = file_of(sq), rank_of(sq)
        bb = 0
        for df, dr in DIRECTIONS:
            nf, nr = f + df, r + dr
            if on_board(nf, nr):
                bb |= bit(square(nf, nr))
        table.append(bb)
    return tuple(table)


def _build_pawn_attacks() -> tuple[tuple[Bitboard, ...], tuple[Bitboard, ...]]:
    white: list[Bitboard] = []
    black: list[Bitboard] = []
    for sq in range(64):
        f, r = file_of(sq), rank_of(sq)
        w = 0
        b = 0
        for df in (-1, 1):
            if on_board(f + df, r + 1):
                w |= bit(square(f + df, r + 1))
            if on_board(f + df, r - 1):
                b |= bit(square(f + df, r - 1))
        white.append(w)
        black.append(b)
    return tuple(white), tuple(black)


def _build_rays() -> tuple[tuple[Bitboard, ...], ...]:
    table: list[tuple[Bitboard, ...]] = []
    for df, dr in DIRECTIONS:
        rays: list[Bitboard] = []
        for sq in range(64):
            bb = 0
            f, r = file_of(sq) + df, rank_of(sq) + dr
            while on_board(f, r):
                bb |= bit(square(f, r))
                f += df
                r += dr
            rays.append(bb)
        table.append(tuple(rays))
    return tuple(table)


def _build_between_and_line() -> tuple[tuple[tuple[Bitboard, ...], ...], tuple[tuple[Bitboard, ...], ...]]:
    between: list[tuple[Bitboard, ...]] = []
    line: list[tuple[Bitboard, ...]] = []
    for a in range(64):
        between_row: list[Bitboard] = []
        line_row: list[Bitboard] = []
        af, ar = file_of(a), rank_of(a)
        for b in range(64):
            if a == b:
                between_row.append(0)
                line_row.append(0)
                continue
            bf, br = file_of(b), rank_of(b)
            df, dr = bf - af, br - ar
            if not (df == 0 or dr == 0 or abs(df) == abs(dr)):
                between_row.append(0)
                line_row.append(0)
                continue
            sf = (df > 0) - (df < 0)
            sr = (dr > 0) - (dr < 0)
            mid = 0
            f, r = af + sf, ar + sr
            while (f, r) != (bf, br):
                mid |= bit(square(f, r))
                f += sf
                r += sr
            whole = mid | bit(a) | bit(b)
            f, r = bf + sf, br + sr
            while on_board(f, r):
                whole |= bit(square(f, r))
                f += sf
                r += sr
            f, r = af - sf, ar - sr
            while on_board(f, r):
                whole |= bit(square(f, r))
                f -= sf
                r -= sr
            between_row.append(mid)
            line_row.append(whole)
        between.append(tuple(between_row))
        line.append(tuple(line_row))
    return tuple(between), tuple(line)


KNIGHT_ATTACKS: Final = _build_knight_attacks()
KING_ATTACKS: Final = _build_king_attacks()
PAWN_ATTACKS: Final = _build_pawn_attacks()
RAYS: Final = _build_rays()
BETWEEN, LINE = _build_between_and_line()
