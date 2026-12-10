# Position API (Phase 1, bare minimum)

The rules core is deliberately small: immutable snapshots plus a mutable
working board. Everything above `core/` sees `Position`, never `Board`.

## Values

- `squares.py` — `0 == a1`, `63 == h8`; bitboard helpers; knight/king/pawn
  tables; ray, `BETWEEN` and `LINE` tables.
- `pieces.py` — `Color`, `PieceType`, packed piece codes `1..12`
  (`colour * 6 + type`, `0` empty).
- `moves.py` — packed 32-bit moves (`from`, `to`, promotion, flags) and UCI
  rendering/parsing.
- `position.py` — frozen `Position` snapshot: 13 piece bitboards, per-colour
  occupancy, 64-byte mailbox, side, castling, en passant, clocks.
- `zobrist.py` — deterministic splitmix64 keys; `compute_key` is the reference.

## Mutable core

- `board.Board` — mutable working board with an incremental Zobrist key.
  `Board.from_fen`, `Board.start`, `Board.to_position`, `make_move`,
  `unmake_move`, `legal_moves`.
- `make.py` — `make_move`/`unmake_move` over `Undo` records.
- `attacks.py` — `attackers_to`, `is_square_attacked`, `build_attack_map`,
  absolute pins, checks.
- `movegen.py` — pseudo-legal and legal generation, terminal predicates, and
  `perft`.
- `fen.py` — strict/permissive parsing and emission.

## Example

```python
from chess_observatory.core.board import Board
from chess_observatory.core.fen import emit_fen
from chess_observatory.core.perft import perft

board = Board.start()
assert emit_fen(board) == "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
assert perft(board, 3) == 8902
```

## Deliberately deferred

SAN, PGN, counterfactual edits, full x-ray/discovered-check attack map and SEE
are Phase 1 steps 9–12 but are not part of this bare-minimum slice. The attack
map's venue is fixed: additions go into `core/attacks.py`, never a second
implementation.
