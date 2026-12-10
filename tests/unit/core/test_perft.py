from __future__ import annotations

import pytest

from chess_observatory.core.board import Board
from chess_observatory.core.moves import move_to_uci
from chess_observatory.core.movegen import is_checkmate, is_stalemate, perft, perft_divide

# The standard Chess Programming Wiki perft positions.
PERFT_POSITIONS = {
    "startpos": (
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        [20, 400, 8902, 197281, 4865609],
    ),
    "kiwipete": (
        "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        [48, 2039, 97862, 4085603, 193690690],
    ),
    "position3": (
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        [14, 191, 2812, 43238, 674624],
    ),
    "position4": (
        "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
        [6, 264, 9467, 422333, 15833292],
    ),
    "position5": (
        "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
        [44, 1486, 62379, 2103487, 89941194],
    ),
    "position6": (
        "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
        [46, 2079, 89890, 3894594, 164075551],
    ),
}


@pytest.mark.parametrize("name", PERFT_POSITIONS)
def test_perft_depth_1_to_3(name: str) -> None:
    fen, counts = PERFT_POSITIONS[name]
    board = Board.from_fen(fen)
    for depth in range(1, 4):
        assert perft(board, depth) == counts[depth - 1], f"{name} depth {depth}"


def test_startpos_perft_depth_4() -> None:
    board = Board.start()
    assert perft(board, 4) == 197281


@pytest.mark.slow
def test_startpos_perft_depth_5() -> None:
    board = Board.start()
    assert perft(board, 5) == 4865609


@pytest.mark.slow
@pytest.mark.parametrize("name", [name for name in PERFT_POSITIONS if name != "startpos"])
def test_perft_depth_4_other_positions(name: str) -> None:
    fen, counts = PERFT_POSITIONS[name]
    board = Board.from_fen(fen)
    assert perft(board, 4) == counts[3]


def test_perft_divide_sums_to_total() -> None:
    board = Board.start()
    divide = perft_divide(board, 3)
    assert sum(divide.values()) == perft(board, 3)
    assert set(divide) == {move_to_uci(move) for move in board.legal_moves()}


def test_fools_mate_is_checkmate() -> None:
    board = Board.from_fen(
        "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"
    )
    assert is_checkmate(board)


def test_known_stalemate() -> None:
    board = Board.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert is_stalemate(board)
