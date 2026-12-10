from __future__ import annotations

import pytest

from chess_observatory.core.moves import (
    FLAG_CAPTURE,
    FLAG_CASTLE,
    FLAG_EN_PASSANT,
    FLAG_PROMOTION,
    is_capture,
    is_castle,
    is_en_passant,
    is_promotion,
    make_move,
    move_from,
    move_promo,
    move_to,
    move_to_uci,
)
from chess_observatory.core.pieces import (
    Color,
    PieceType,
    make_piece,
    piece_char,
    piece_color,
    piece_from_char,
    piece_type,
)


def test_piece_round_trip_for_all_codes() -> None:
    for color in Color:
        for kind in PieceType:
            code = make_piece(color, kind)
            assert piece_color(code) is color
            assert piece_type(code) is kind
            assert piece_from_char(piece_char(code)) == code


def test_piece_chars_follow_fen_case() -> None:
    assert piece_char(make_piece(Color.WHITE, PieceType.KING)) == "K"
    assert piece_char(make_piece(Color.BLACK, PieceType.KING)) == "k"


def test_empty_piece_has_no_colour_or_type() -> None:
    with pytest.raises(ValueError):
        piece_color(0)
    with pytest.raises(ValueError):
        piece_type(0)


def test_move_packing_round_trip() -> None:
    move = make_move(12, 28, 0, FLAG_CAPTURE | FLAG_EN_PASSANT)
    assert move_from(move) == 12
    assert move_to(move) == 28
    assert move_promo(move) == 0
    assert is_capture(move)
    assert is_en_passant(move)
    assert not is_castle(move)
    assert not is_promotion(move)


def test_promotion_move_round_trip_and_uci() -> None:
    move = make_move(52, 60, int(PieceType.QUEEN), FLAG_PROMOTION)
    assert move_promo(move) == int(PieceType.QUEEN)
    assert is_promotion(move)
    assert move_to_uci(move) == "e7e8q"


def test_uci_rendering_for_plain_and_castle_moves() -> None:
    assert move_to_uci(make_move(4, 12)) == "e1e2"
    assert move_to_uci(make_move(4, 6, flags=FLAG_CASTLE)) == "e1g1"


def test_invalid_promotion_and_flags_are_rejected() -> None:
    with pytest.raises(ValueError):
        make_move(0, 1, promo=int(PieceType.KING))
    with pytest.raises(ValueError):
        make_move(0, 1, flags=1 << 7)
