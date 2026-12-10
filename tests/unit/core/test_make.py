from __future__ import annotations

from chess_observatory.core.board import Board
from chess_observatory.core.fen import emit_fen
from chess_observatory.core.moves import (
    FLAG_CASTLE,
    FLAG_DOUBLE_PUSH,
    FLAG_EN_PASSANT,
    FLAG_PROMOTION,
    make_move,
    move_flags,
    move_to_uci,
)
from chess_observatory.core.pieces import Color, PieceType, make_piece
from chess_observatory.core.squares import square_from_name


def _uci_moves(board: Board) -> set[str]:
    return {move_to_uci(move) for move in board.legal_moves()}


def test_castling_is_generated_only_when_legal() -> None:
    board = Board.from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    moves = _uci_moves(board)
    assert "e1g1" in moves
    assert "e1c1" in moves
    castle = next(
        move for move in board.legal_moves() if move_to_uci(move) == "e1g1"
    )
    assert move_flags(castle) & FLAG_CASTLE
    undo = board.make_move(castle)
    assert board.piece_at(square_from_name("g1")) == make_piece(Color.WHITE, PieceType.KING)
    assert board.piece_at(square_from_name("f1")) == make_piece(Color.WHITE, PieceType.ROOK)
    board.unmake_move(castle, undo)
    assert emit_fen(board) == "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"


def test_castling_through_attack_is_illegal() -> None:
    board = Board.from_fen("r3k2r/8/8/8/8/8/5r2/R3K2R w KQkq - 0 1")
    moves = _uci_moves(board)
    assert "e1g1" not in moves  # f1 is attacked
    assert "e1c1" in moves


def test_en_passant_capture_and_undo() -> None:
    board = Board.from_fen("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
    ep = next(move for move in board.legal_moves() if move_to_uci(move) == "e5d6")
    assert move_flags(ep) & FLAG_EN_PASSANT
    before = emit_fen(board)
    undo = board.make_move(ep)
    assert board.piece_at(square_from_name("d5")) == 0
    assert board.piece_at(square_from_name("d6")) == make_piece(Color.WHITE, PieceType.PAWN)
    board.unmake_move(ep, undo)
    assert emit_fen(board) == before


def test_promotion_generates_four_choices() -> None:
    board = Board.from_fen("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    moves = _uci_moves(board)
    assert {"a7a8q", "a7a8r", "a7a8b", "a7a8n"} <= moves


def test_double_push_sets_and_clears_en_passant() -> None:
    board = Board.start()
    move = next(move for move in board.legal_moves() if move_to_uci(move) == "e2e4")
    assert move_flags(move) & FLAG_DOUBLE_PUSH
    undo = board.make_move(move)
    assert board.ep_square == square_from_name("e3")
    board.unmake_move(move, undo)
    assert board.ep_square == -1


def test_promotion_make_unmake_restores_pawn() -> None:
    board = Board.from_fen("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    move = make_move(square_from_name("a7"), square_from_name("a8"), int(PieceType.QUEEN), FLAG_PROMOTION)
    undo = board.make_move(move)
    assert board.piece_at(square_from_name("a8")) == make_piece(Color.WHITE, PieceType.QUEEN)
    board.unmake_move(move, undo)
    assert board.piece_at(square_from_name("a8")) == 0
    assert board.piece_at(square_from_name("a7")) == make_piece(Color.WHITE, PieceType.PAWN)
