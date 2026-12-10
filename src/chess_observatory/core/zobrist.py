"""Zobrist hashing with splitmix64 and a fixed seed.

Keys are deterministic across processes and machines. The incremental key
maintained by :class:`Board` must always equal :func:`compute_key`.
"""

from __future__ import annotations

from typing import Final

from chess_observatory.core.pieces import Color
from chess_observatory.core.squares import bits, file_of

_MASK64: Final = (1 << 64) - 1
_SEED: Final = 0x9E3779B97F4A7C15


def _splitmix64(state: int) -> tuple[int, int]:
    state = (state + _SEED) & _MASK64
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK64
    return state, (z ^ (z >> 31)) & _MASK64


def _build_tables() -> tuple[tuple[tuple[int, ...], ...], int, tuple[int, ...], tuple[int, ...]]:
    state = 0x123456789ABCDEF0
    piece_keys: list[tuple[int, ...]] = []
    for _ in range(12):
        row: list[int] = []
        for _ in range(64):
            state, value = _splitmix64(state)
            row.append(value)
        piece_keys.append(tuple(row))
    state, side_key = _splitmix64(state)
    castling_keys: list[int] = []
    for _ in range(16):
        state, value = _splitmix64(state)
        castling_keys.append(value)
    ep_keys: list[int] = []
    for _ in range(8):
        state, value = _splitmix64(state)
        ep_keys.append(value)
    return tuple(piece_keys), side_key, tuple(castling_keys), tuple(ep_keys)


PIECE_KEYS, SIDE_KEY, CASTLING_KEYS, EP_KEYS = _build_tables()


def compute_key(position: object) -> int:  # noqa: ANN401 - structural input
    """Compute the Zobrist key of a :class:`Position` or :class:`Board`.

    The helper intentionally accepts a structural object (both expose
    ``pieces``, ``side_to_move``, ``castling`` and ``ep_square``) so the board
    and its immutable snapshot share one implementation.
    """

    key = 0
    pieces = position.pieces  # type: ignore[attr-defined]
    for code in range(1, 13):
        for square in bits(pieces[code]):
            key ^= PIECE_KEYS[code - 1][square]
    side = position.side_to_move  # type: ignore[attr-defined]
    if side == Color.BLACK:
        key ^= SIDE_KEY
    key ^= CASTLING_KEYS[position.castling]  # type: ignore[attr-defined]
    ep_square = position.ep_square  # type: ignore[attr-defined]
    if ep_square >= 0:
        key ^= EP_KEYS[file_of(ep_square)]
    return key & _MASK64
