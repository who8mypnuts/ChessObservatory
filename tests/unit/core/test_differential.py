"""Differential harness against python-chess (test-only oracle).

CI runs a handful of seeded games. The full local run can raise the numbers
with ``CHESS_OBS_DIFFERENTIAL_GAMES`` and ``CHESS_OBS_DIFFERENTIAL_PLIES``.
"""

from __future__ import annotations

import os
import random

import pytest

from chess_observatory.core.board import Board
from chess_observatory.core.fen import emit_fen
from chess_observatory.core.moves import move_to_uci

chess = pytest.importorskip("chess", reason="python-chess is the test oracle")

POSITIONS = [
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
    "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
]


def _game_count() -> int:
    return int(os.environ.get("CHESS_OBS_DIFFERENTIAL_GAMES", "3"))


def _ply_count() -> int:
    return int(os.environ.get("CHESS_OBS_DIFFERENTIAL_PLIES", "80"))


def _pick_our_move(board: Board, uci: str) -> int:
    for move in board.legal_moves():
        if move_to_uci(move) == uci:
            return move
    raise AssertionError(f"python-chess produced a move we did not generate: {uci}")


@pytest.mark.parametrize("fen", POSITIONS)
def test_legal_moves_and_fen_match_python_chess(fen: str) -> None:
    rng = random.Random(hash(fen) & 0xFFFFFFFF)
    reference = chess.Board(fen)
    ours = Board.from_fen(fen)

    for _ in range(_game_count()):
        while not reference.is_game_over(claim_draw=False) and reference.ply() < _ply_count():
            expected = {move.uci() for move in reference.legal_moves}
            actual = {move_to_uci(move) for move in ours.legal_moves()}
            assert actual == expected, f"position {emit_fen(ours)}"
            if not expected:
                break
            uci = rng.choice(sorted(expected))
            ours.make_move(_pick_our_move(ours, uci))
            reference.push_uci(uci)
            assert emit_fen(ours) == reference.fen(en_passant="fen"), uci
        # Reset for the next game in the matrix.
        reference = chess.Board(fen)
        ours = Board.from_fen(fen)


def test_terminal_status_matches_python_chess() -> None:
    for fen in POSITIONS:
        reference = chess.Board(fen)
        ours = Board.from_fen(fen)
        rng = random.Random(7)
        while not reference.is_game_over(claim_draw=False) and reference.ply() < 200:
            moves = sorted(move.uci() for move in reference.legal_moves)
            if not moves:
                break
            uci = rng.choice(moves)
            ours.make_move(_pick_our_move(ours, uci))
            reference.push_uci(uci)
        assert bool(ours.legal_moves()) == bool(reference.legal_moves)
