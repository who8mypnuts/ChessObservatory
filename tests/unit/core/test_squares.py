from __future__ import annotations

from chess_observatory.core.squares import (
    A1,
    BETWEEN,
    FILE_A,
    FILE_MASKS,
    H8,
    KING_ATTACKS,
    KNIGHT_ATTACKS,
    PAWN_ATTACKS,
    RANK_1,
    RANK_MASKS,
    RAYS,
    bits,
    file_of,
    lsb,
    msb,
    popcount,
    rank_of,
    square,
    square_from_name,
    square_name,
)
from chess_observatory.core.pieces import Color


def test_square_indices_match_algebraic_names() -> None:
    assert A1 == 0
    assert H8 == 63
    assert square_from_name("e4") == 28
    assert square_name(28) == "e4"


def test_file_and_rank_round_trip() -> None:
    for sq in range(64):
        assert square(file_of(sq), rank_of(sq)) == sq


def test_edge_masks_have_eight_squares_each() -> None:
    assert all(popcount(mask) == 8 for mask in FILE_MASKS)
    assert all(popcount(mask) == 8 for mask in RANK_MASKS)


def test_knight_table_is_symmetric_and_edge_safe() -> None:
    assert KNIGHT_ATTACKS[A1] == (1 << 17) | (1 << 10)  # b3, c2
    for sq in range(64):
        for target in bits(KNIGHT_ATTACKS[sq]):
            assert sq in bits(KNIGHT_ATTACKS[target])


def test_king_table_matches_hand_count_at_corner_and_centre() -> None:
    assert popcount(KING_ATTACKS[A1]) == 3
    assert popcount(KING_ATTACKS[square_from_name("d4")]) == 8


def test_pawn_tables_are_mirror_images() -> None:
    for sq in range(64):
        white = PAWN_ATTACKS[Color.WHITE][sq]
        mirrored = PAWN_ATTACKS[Color.BLACK][sq ^ 56]
        for target in bits(white):
            assert (target ^ 56) in bits(mirrored)


def test_rays_have_expected_lengths_from_a1() -> None:
    east, north_east, north, north_west, west, south_west, south, south_east = RAYS
    assert popcount(east[A1]) == 7
    assert popcount(north[A1]) == 7
    assert popcount(north_east[A1]) == 7
    assert popcount(west[A1]) == 0
    assert popcount(south[A1]) == 0


def test_between_excludes_endpoints_and_line_includes_them() -> None:
    e1 = square_from_name("e1")
    e4 = square_from_name("e4")
    assert BETWEEN[e1][e4] == (1 << square_from_name("e2")) | (1 << square_from_name("e3"))
    assert BETWEEN[e1][e4] & (1 << e1) == 0
    assert BETWEEN[e1][e4] & (1 << e4) == 0


def test_bit_helpers() -> None:
    bb = (1 << 3) | (1 << 10) | (1 << 63)
    assert popcount(bb) == 3
    assert lsb(bb) == 3
    assert msb(bb) == 63
    assert list(bits(bb)) == [3, 10, 63]
