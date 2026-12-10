from __future__ import annotations

import random

from chess_observatory.core.board import Board
from chess_observatory.core.zobrist import compute_key


def _play_random_game(seed: int, plies: int) -> None:
    rng = random.Random(seed)
    board = Board.start()
    for _ in range(plies):
        moves = board.legal_moves()
        if not moves:
            break
        move = rng.choice(moves)
        board.make_move(move)
        assert board.key == compute_key(board.to_position())


def test_incremental_key_equals_recompute_over_random_games() -> None:
    for seed in range(10):
        _play_random_game(seed, 80)


def test_key_changes_after_every_move() -> None:
    board = Board.start()
    seen = {board.key}
    for move in board.legal_moves()[:20]:
        before = board.key
        undo = board.make_move(move)
        assert board.key != before
        assert board.key not in seen
        seen.add(board.key)
        board.unmake_move(move, undo)


def test_unmake_restores_key_and_fields() -> None:
    board = Board.start()
    original = board.to_position()
    original_key = board.key
    for move in board.legal_moves():
        undo = board.make_move(move)
        board.unmake_move(move, undo)
        assert board.to_position() == original
        assert board.key == original_key
