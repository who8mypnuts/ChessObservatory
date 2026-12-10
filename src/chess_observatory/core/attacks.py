"""Attack geometry: the single implementation of "what attacks this square".

Bare-minimum Phase 1 provides attackers, checks and absolute pins. X-ray,
discovered-check candidates and SEE-backed safe-to-occupy are later work; when
they arrive they belong here, not in a second copy of the geometry.
"""

from __future__ import annotations

from dataclasses import dataclass

from chess_observatory.core.pieces import Color, PieceType
from chess_observatory.core.squares import (
    BISHOP_DIRECTIONS,
    KING_ATTACKS,
    KNIGHT_ATTACKS,
    PAWN_ATTACKS,
    QUEEN_DIRECTIONS,
    RAYS,
    ROOK_DIRECTIONS,
    bit,
    lsb,
    msb,
)

# Imported lazily at type level to avoid a cycle; both Position and Board expose
# the structural attributes used below.
EngineView = object


def _piece_board(engine: EngineView, color: Color, kind: PieceType) -> int:
    pieces = engine.pieces  # type: ignore[attr-defined]
    return int(pieces[int(color) * 6 + int(kind)])


def _occupancy(engine: EngineView) -> int:
    occupancy = engine.occupancy  # type: ignore[attr-defined]
    return int(occupancy[0]) | int(occupancy[1])


def _nearest(blockers: int, direction: int) -> int:
    """Return the blocker nearest the origin along *direction*."""

    # Directions 0..3 (E, NE, N, NW) increase the square index; 4..7 decrease.
    return lsb(blockers) if direction < 4 else msb(blockers)


def _ray_attacks(square: int, occupied: int, directions: tuple[int, ...]) -> int:
    attacks = 0
    for direction in directions:
        ray = RAYS[direction][square]
        blockers = ray & occupied
        if blockers:
            first = _nearest(blockers, direction)
            attacks |= ray ^ RAYS[direction][first]
        else:
            attacks |= ray
    return attacks


def bishop_attacks(square: int, occupied: int) -> int:
    """Return the squares a bishop on *square* attacks with *occupied*."""

    return _ray_attacks(square, occupied, BISHOP_DIRECTIONS)


def rook_attacks(square: int, occupied: int) -> int:
    """Return the squares a rook on *square* attacks with *occupied*."""

    return _ray_attacks(square, occupied, ROOK_DIRECTIONS)


def queen_attacks(square: int, occupied: int) -> int:
    """Return the squares a queen on *square* attacks with *occupied*."""

    return _ray_attacks(square, occupied, QUEEN_DIRECTIONS)


def attackers_to_color(engine: EngineView, square: int, by_color: Color) -> int:
    """Return the bitboard of *by_color* pieces attacking *square*."""

    occupied = _occupancy(engine)
    attackers = 0
    pawns = _piece_board(engine, by_color, PieceType.PAWN)
    if pawns:
        source_squares = PAWN_ATTACKS[int(by_color.opposite)][square]
        attackers |= source_squares & pawns
    knights = _piece_board(engine, by_color, PieceType.KNIGHT)
    if knights:
        attackers |= KNIGHT_ATTACKS[square] & knights
    king = _piece_board(engine, by_color, PieceType.KING)
    if king:
        attackers |= KING_ATTACKS[square] & king
    bishops = _piece_board(engine, by_color, PieceType.BISHOP) | _piece_board(
        engine, by_color, PieceType.QUEEN
    )
    if bishops:
        attackers |= bishop_attacks(square, occupied) & bishops
    rooks = _piece_board(engine, by_color, PieceType.ROOK) | _piece_board(
        engine, by_color, PieceType.QUEEN
    )
    if rooks:
        attackers |= rook_attacks(square, occupied) & rooks
    return attackers


def attackers_to(engine: EngineView, square: int) -> tuple[int, int]:
    """Return ``(white_attackers, black_attackers)`` for *square*."""

    return (
        attackers_to_color(engine, square, Color.WHITE),
        attackers_to_color(engine, square, Color.BLACK),
    )


def is_square_attacked(engine: EngineView, square: int, by_color: Color) -> bool:
    """Return whether *by_color* attacks *square*."""

    return attackers_to_color(engine, square, by_color) != 0


def pinned_pieces(engine: EngineView, color: Color) -> int:
    """Return the absolute pins of *color* (pieces shielding their own king).

    A pin exists when exactly one friendly piece sits between *color*'s king
    and an enemy slider on the same rank, file or diagonal.
    """

    king_board = _piece_board(engine, color, PieceType.KING)
    if not king_board:
        return 0
    king = lsb(king_board)
    occupied = _occupancy(engine)
    enemy = color.opposite
    own_occupied = int(engine.occupancy[int(color)])  # type: ignore[attr-defined]
    enemy_rook_queen = _piece_board(engine, enemy, PieceType.ROOK) | _piece_board(
        engine, enemy, PieceType.QUEEN
    )
    enemy_bishop_queen = _piece_board(engine, enemy, PieceType.BISHOP) | _piece_board(
        engine, enemy, PieceType.QUEEN
    )
    pinned = 0
    for direction in QUEEN_DIRECTIONS:
        blockers = RAYS[direction][king] & occupied
        if not blockers:
            continue
        first = _nearest(blockers, direction)
        if not (own_occupied & bit(first)):
            continue
        further = blockers & ~bit(first)
        if not further:
            continue
        second = _nearest(further, direction)
        enemy_piece = engine.mailbox[second]  # type: ignore[attr-defined]
        if not enemy_piece:
            continue
        if (enemy_piece - 1) // 6 != int(enemy):
            continue
        kind = (enemy_piece - 1) % 6 + 1
        slider_mask = (
            enemy_bishop_queen if direction in BISHOP_DIRECTIONS else enemy_rook_queen
        )
        if slider_mask & bit(second) and kind in (
            int(PieceType.BISHOP),
            int(PieceType.ROOK),
            int(PieceType.QUEEN),
        ):
            pinned |= bit(first)
    return pinned


@dataclass(frozen=True, slots=True)
class AttackMap:
    """Bare-minimum attack map for a position.

    Attributes:
        attackers: 64 ``(white, black)`` attacker bitboard pairs.
        pinned_white: white pieces absolutely pinned.
        pinned_black: black pieces absolutely pinned.
        checkers: enemy pieces giving check to the side to move.
        king_square: square of the side-to-move king.
    """

    attackers: tuple[tuple[int, int], ...]
    pinned_white: int
    pinned_black: int
    checkers: int
    king_square: int

    @property
    def in_check(self) -> bool:
        return self.checkers != 0

    def attackers_of(self, square: int, color: Color) -> int:
        return self.attackers[square][int(color)]


def build_attack_map(engine: EngineView) -> AttackMap:
    """Build the attack map for a board or position."""

    side = engine.side_to_move  # type: ignore[attr-defined]
    king_board = _piece_board(engine, side, PieceType.KING)
    king_square = lsb(king_board) if king_board else -1
    checkers = (
        attackers_to_color(engine, king_square, side.opposite) if king_square >= 0 else 0
    )
    return AttackMap(
        attackers=tuple(attackers_to(engine, square) for square in range(64)),
        pinned_white=pinned_pieces(engine, Color.WHITE),
        pinned_black=pinned_pieces(engine, Color.BLACK),
        checkers=checkers,
        king_square=king_square,
    )


def in_check(engine: EngineView) -> bool:
    """Return whether the side to move is in check."""

    side = engine.side_to_move  # type: ignore[attr-defined]
    king_board = _piece_board(engine, side, PieceType.KING)
    if not king_board:
        return False
    return is_square_attacked(engine, lsb(king_board), side.opposite)
