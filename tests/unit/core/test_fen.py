from __future__ import annotations

import pytest

from chess_observatory.core.errors import InvalidFenError
from chess_observatory.core.fen import STARTING_FEN, emit_fen, parse_fen
from chess_observatory.core.pieces import Color


def test_starting_fen_round_trips() -> None:
    position = parse_fen(STARTING_FEN)
    assert emit_fen(position) == STARTING_FEN
    assert position.side_to_move is Color.WHITE
    assert position.castling == 15
    assert position.ep_square == -1


def test_kiwipete_round_trips() -> None:
    fen = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
    assert emit_fen(parse_fen(fen)) == fen


def test_en_passant_square_round_trips() -> None:
    fen = "4k3/8/8/8/4P3/8/8/4K3 b - e3 0 2"
    position = parse_fen(fen)
    assert position.ep_square == 20
    assert emit_fen(position) == fen


@pytest.mark.parametrize(
    "fen",
    [
        "8/8/8/8/8/8/8/8 w - - 0 1",  # no kings
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBN w KQkq - 0 1",  # short rank
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR x KQkq - 0 1",  # bad side
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq e4 0 1",  # bad ep rank
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - -1 1",  # negative clock
    ],
)
def test_invalid_fens_raise(fen: str) -> None:
    with pytest.raises(InvalidFenError):
        parse_fen(fen)


def test_permissive_mode_allows_missing_king_but_not_bad_syntax() -> None:
    position = parse_fen("7k/8/8/8/8/8/8/8 w - - 0 1", strict=False)
    assert position.piece_at(63)  # black king on h8
    with pytest.raises(InvalidFenError):
        parse_fen("8/8/8/8/8/8/8/9 w - - 0 1", strict=False)
