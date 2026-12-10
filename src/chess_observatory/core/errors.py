"""Core error hierarchy.

Every failure is named. Nothing in ``core`` swallows an error silently.
"""

from __future__ import annotations


class ChessObservatoryError(Exception):
    """Base class for every project error."""


class CoreError(ChessObservatoryError):
    """Base class for rules-core errors."""


class IllegalMoveError(CoreError):
    """A move is not legal in the given position."""


class InvalidFenError(CoreError):
    """A FEN string is malformed or describes an impossible position."""


class InvalidPositionError(CoreError):
    """A position is missing required material (for example a king)."""
