"""Pseudo-legal and legal move generation.

Legality is decided by making each pseudo-legal move and testing whether the
moving side's king is attacked. That is deliberately simple for Phase 1;
pin/check masks are a later optimisation, not a correctness requirement.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from chess_observatory.core.attacks import (
    bishop_attacks,
    is_square_attacked,
    rook_attacks,
)
from chess_observatory.core.moves import (
    FLAG_CAPTURE,
    FLAG_CASTLE,
    FLAG_DOUBLE_PUSH,
    FLAG_EN_PASSANT,
    FLAG_PROMOTION,
    MoveList,
    make_move,
)
from chess_observatory.core.pieces import Color, PieceType, make_piece
from chess_observatory.core.squares import (
    KING_ATTACKS,
    KNIGHT_ATTACKS,
    PAWN_ATTACKS,
    bit,
    bits,
    rank_of,
)

if TYPE_CHECKING:
    from chess_observatory.core.board import Board

PROMOTION_TYPES = (
    int(PieceType.QUEEN),
    int(PieceType.ROOK),
    int(PieceType.BISHOP),
    int(PieceType.KNIGHT),
)

CASTLE_WHITE_KING = 1
CASTLE_WHITE_QUEEN = 2
CASTLE_BLACK_KING = 4
CASTLE_BLACK_QUEEN = 8


def _add_promotions(moves: MoveList, from_square: int, to_square: int, flags: int) -> None:
    for promo in PROMOTION_TYPES:
        moves.append(make_move(from_square, to_square, promo, flags | FLAG_PROMOTION))


def _generate_pawn_moves(board: Board, moves: MoveList) -> None:
    us = board.side_to_move
    them = us.opposite
    own = board.occupancy[int(us)]
    enemy = board.occupancy[int(them)]
    occupied = own | enemy
    pawns = board.pieces[int(us) * 6 + int(PieceType.PAWN)]
    pawn_attacks = PAWN_ATTACKS[int(us)]
    if us is Color.WHITE:
        forward = 8
        start_rank = 1
        promo_rank = 7
    else:
        forward = -8
        start_rank = 6
        promo_rank = 0
    for square in bits(pawns):
        target = square + forward
        if 0 <= target < 64 and not (occupied & bit(target)):
            if rank_of(target) == promo_rank:
                _add_promotions(moves, square, target, 0)
            else:
                moves.append(make_move(square, target))
            if rank_of(square) == start_rank:
                double_target = square + 2 * forward
                if 0 <= double_target < 64 and not (occupied & bit(double_target)):
                    moves.append(
                        make_move(square, double_target, flags=FLAG_DOUBLE_PUSH)
                    )
        captures = pawn_attacks[square] & enemy
        for target in bits(captures):
            flags = FLAG_CAPTURE
            if rank_of(target) == promo_rank:
                _add_promotions(moves, square, target, flags)
            else:
                moves.append(make_move(square, target, flags=flags))
        if board.ep_square >= 0 and pawn_attacks[square] & bit(board.ep_square):
            moves.append(
                make_move(
                    square,
                    board.ep_square,
                    flags=FLAG_CAPTURE | FLAG_EN_PASSANT,
                )
            )


def _generate_knight_moves(board: Board, moves: MoveList) -> None:
    us = board.side_to_move
    own = board.occupancy[int(us)]
    enemy = board.occupancy[int(us.opposite)]
    knights = board.pieces[int(us) * 6 + int(PieceType.KNIGHT)]
    for square in bits(knights):
        targets = KNIGHT_ATTACKS[square] & ~own
        for target in bits(targets):
            flags = FLAG_CAPTURE if enemy & bit(target) else 0
            moves.append(make_move(square, target, flags=flags))


def _generate_slider_moves(board: Board, moves: MoveList) -> None:
    us = board.side_to_move
    own = board.occupancy[int(us)]
    enemy = board.occupancy[int(us.opposite)]
    occupied = own | enemy
    base = int(us) * 6
    for kind, attack_fn in (
        (PieceType.BISHOP, bishop_attacks),
        (PieceType.ROOK, rook_attacks),
        (PieceType.QUEEN, None),
    ):
        sliders = board.pieces[base + int(kind)]
        for square in bits(sliders):
            if attack_fn is None:
                targets = bishop_attacks(square, occupied) | rook_attacks(square, occupied)
            else:
                targets = attack_fn(square, occupied)
            targets &= ~own
            for target in bits(targets):
                flags = FLAG_CAPTURE if enemy & bit(target) else 0
                moves.append(make_move(square, target, flags=flags))


def _generate_king_moves(board: Board, moves: MoveList) -> None:
    us = board.side_to_move
    them = us.opposite
    own = board.occupancy[int(us)]
    enemy = board.occupancy[int(them)]
    king_board = board.pieces[int(us) * 6 + int(PieceType.KING)]
    if not king_board:
        return
    king = (king_board & -king_board).bit_length() - 1
    targets = KING_ATTACKS[king] & ~own
    for target in bits(targets):
        flags = FLAG_CAPTURE if enemy & bit(target) else 0
        moves.append(make_move(king, target, flags=flags))

    if us is Color.WHITE:
        home = 4
        king_side = CASTLE_WHITE_KING
        queen_side = CASTLE_WHITE_QUEEN
        empty_needed = {king_side: (5, 6), queen_side: (1, 2, 3)}
        safe_needed = {king_side: (4, 5, 6), queen_side: (4, 3, 2)}
        rook_square = {king_side: 7, queen_side: 0}
        castle_to = {king_side: 6, queen_side: 2}
    else:
        home = 60
        king_side = CASTLE_BLACK_KING
        queen_side = CASTLE_BLACK_QUEEN
        empty_needed = {king_side: (61, 62), queen_side: (57, 58, 59)}
        safe_needed = {king_side: (60, 61, 62), queen_side: (60, 59, 58)}
        rook_square = {king_side: 63, queen_side: 56}
        castle_to = {king_side: 62, queen_side: 58}

    if king != home:
        return
    occupied = own | enemy
    rook_code = make_piece(us, PieceType.ROOK)
    for right in (king_side, queen_side):
        if not (board.castling & right):
            continue
        if not (board.mailbox[rook_square[right]] == rook_code):
            continue
        if any(occupied & bit(square) for square in empty_needed[right]):
            continue
        if any(
            is_square_attacked(board, square, them) for square in safe_needed[right]
        ):
            continue
        moves.append(make_move(home, castle_to[right], flags=FLAG_CASTLE))


def generate_pseudo_legal(board: Board) -> MoveList:
    """Generate pseudo-legal moves for the side to move."""

    moves: MoveList = []
    _generate_pawn_moves(board, moves)
    _generate_knight_moves(board, moves)
    _generate_slider_moves(board, moves)
    _generate_king_moves(board, moves)
    return moves


def generate_legal(board: Board) -> MoveList:
    """Generate legal moves for the side to move."""

    us = board.side_to_move
    them = us.opposite
    legal: MoveList = []
    for move in generate_pseudo_legal(board):
        undo = board.make_move(move)
        king_board = board.pieces[int(us) * 6 + int(PieceType.KING)]
        if not king_board:
            board.unmake_move(move, undo)
            continue
        king = (king_board & -king_board).bit_length() - 1
        safe = not is_square_attacked(board, king, them)
        board.unmake_move(move, undo)
        if safe:
            legal.append(move)
    return legal


def is_checkmate(board: Board) -> bool:
    """Return whether the side to move is checkmated."""

    from chess_observatory.core.attacks import in_check

    return in_check(board) and not generate_legal(board)


def is_stalemate(board: Board) -> bool:
    """Return whether the side to move is stalemated."""

    from chess_observatory.core.attacks import in_check

    return not in_check(board) and not generate_legal(board)


def is_insufficient_material(board: Board) -> bool:
    """Return whether neither side can possibly mate."""

    pawns = board.pieces[int(PieceType.PAWN)] | board.pieces[6 + int(PieceType.PAWN)]
    rooks = board.pieces[int(PieceType.ROOK)] | board.pieces[6 + int(PieceType.ROOK)]
    queens = board.pieces[int(PieceType.QUEEN)] | board.pieces[6 + int(PieceType.QUEEN)]
    if pawns or rooks or queens:
        return False
    bishops = board.pieces[int(PieceType.BISHOP)] | board.pieces[6 + int(PieceType.BISHOP)]
    knights = board.pieces[int(PieceType.KNIGHT)] | board.pieces[6 + int(PieceType.KNIGHT)]
    minor_count = bishops.bit_count() + knights.bit_count()
    if minor_count <= 1:
        return True
    if minor_count == 2 and bishops and not knights:
        # With only bishops, even one per side can mate in constructed cases;
        # same-colour bishops are never enough. Phase 1 keeps the conservative
        # rule: all bishops on one colour square is insufficient.
        light = 0x55AA55AA55AA55AA
        dark = 0xAA55AA55AA55AA55
        return (bishops & light) == 0 or (bishops & dark) == 0
    return False


def perft_divide(board: Board, depth: int) -> dict[str, int]:
    """Perft split by first move, keyed by UCI string."""

    from chess_observatory.core.moves import move_to_uci

    if depth == 0:
        return {}
    result: dict[str, int] = {}
    for move in generate_legal(board):
        undo = board.make_move(move)
        result[move_to_uci(move)] = perft(board, depth - 1)
        board.unmake_move(move, undo)
    return result


def perft(board: Board, depth: int) -> int:
    """Count legal move sequences of length *depth* from *board*."""

    if depth == 0:
        return 1
    total = 0
    moves = generate_legal(board)
    if depth == 1:
        return len(moves)
    for move in moves:
        undo = board.make_move(move)
        total += perft(board, depth - 1)
        board.unmake_move(move, undo)
    return total
