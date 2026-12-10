"""Chess Observatory.

Phase 1 ships the rules core: squares, pieces, packed moves, position
snapshots, Zobrist keys, attacks, legal move generation, make/unmake, FEN and
perft. Higher layers (search, analysis, UI) are deliberately absent.
"""

from chess_observatory.core.fen import emit_fen, parse_fen
from chess_observatory.core.position import Position

__all__ = ["Position", "emit_fen", "parse_fen"]
__version__ = "0.0.0"
