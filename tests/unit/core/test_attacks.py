from __future__ import annotations

from chess_observatory.core.attacks import (
    attackers_to,
    build_attack_map,
    is_square_attacked,
    pinned_pieces,
)
from chess_observatory.core.board import Board
from chess_observatory.core.pieces import Color
from chess_observatory.core.squares import bits, square_from_name


def board_from(fen: str) -> Board:
    return Board.from_fen(fen)


def test_back_rank_rook_check_is_detected() -> None:
    board = board_from("4k3/8/8/8/8/8/4R3/4K3 b - - 0 1")
    assert is_square_attacked(board, square_from_name("e8"), Color.WHITE)
    attack_map = build_attack_map(board)
    assert attack_map.in_check
    assert list(bits(attack_map.checkers)) == [square_from_name("e2")]


def test_attackers_to_returns_both_sides() -> None:
    board = board_from("4k3/8/8/3n4/4P3/8/8/4K3 w - - 0 1")
    white, black = attackers_to(board, square_from_name("d5"))
    assert white == 1 << square_from_name("e4")  # the white pawn attacks d5
    assert black == 0
    white, black = attackers_to(board, square_from_name("e4"))
    assert white == 0
    assert black == 0


def test_pawn_attack_sources_are_correct() -> None:
    board = board_from("4k3/8/8/8/8/3p4/4P3/4K3 w - - 0 1")
    # The black pawn on d3 attacks e2 (and c2); the white pawn on e2 attacks
    # d3 (and f3), so both squares are attacked by pawns.
    assert is_square_attacked(board, square_from_name("d3"), Color.WHITE)
    assert is_square_attacked(board, square_from_name("e2"), Color.BLACK)


def test_absolute_pin_of_black_rook() -> None:
    # White rook e2, black rook e7, kings on e1/e8: both rooks are pinned.
    board = board_from("4k3/4r3/8/8/8/8/4R3/4K3 w - - 0 1")
    assert pinned_pieces(board, Color.BLACK) == 1 << square_from_name("e7")
    assert pinned_pieces(board, Color.WHITE) == 1 << square_from_name("e2")


def test_no_false_pin_when_two_pieces_interpose() -> None:
    board = board_from("4k3/4r3/8/8/8/4N3/4R3/4K3 w - - 0 1")
    assert pinned_pieces(board, Color.BLACK) == 0


def test_attack_map_counts_every_square() -> None:
    board = Board.start()
    attack_map = build_attack_map(board)
    assert len(attack_map.attackers) == 64
    assert not attack_map.in_check
    assert attack_map.king_square == square_from_name("e1")
