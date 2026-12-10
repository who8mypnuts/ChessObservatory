"""Shared test factories."""

from __future__ import annotations

import pytest

from chess_observatory.core.board import Board
from chess_observatory.core.fen import parse_fen
from chess_observatory.core.position import Position


@pytest.fixture
def pos():
    """Return a factory: ``pos(fen) -> Position``."""

    def factory(fen: str, *, strict: bool = True) -> Position:
        return parse_fen(fen, strict=strict)

    return factory


@pytest.fixture
def board():
    """Return a factory: ``board(fen) -> Board``."""

    def factory(fen: str, *, strict: bool = True) -> Board:
        return Board.from_fen(fen, strict=strict)

    return factory
