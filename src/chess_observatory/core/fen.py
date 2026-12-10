"""FEN parsing and emission.

``parse_fen`` is strict by default: it rejects malformed counts, missing kings,
and impossible en-passant ranks. ``strict=False`` still validates syntax but
tolerates missing kings, which the counterfactual editor will need later.
"""

from __future__ import annotations

from typing import Final

from chess_observatory.core.errors import InvalidFenError
from chess_observatory.core.pieces import (
    EMPTY,
    Color,
    PieceType,
    piece_char,
    piece_color,
    piece_from_char,
    piece_type,
)
from chess_observatory.core.position import Position
from chess_observatory.core.squares import rank_of, square_name

STARTING_FEN: Final = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

_CASTLE_CHARS: Final = (("K", 1), ("Q", 2), ("k", 4), ("q", 8))


def parse_fen(fen: str, *, strict: bool = True) -> Position:
    """Parse a FEN string into an immutable position.

    Raises:
        InvalidFenError: if the string is malformed or, in strict mode, the
            position is impossible.
    """

    fields = fen.strip().split()
    if len(fields) != 6:
        raise InvalidFenError(f"expected 6 FEN fields, found {len(fields)}: {fen!r}")
    placement, side_field, castling_field, ep_field, halfmove_field, fullmove_field = fields

    pieces = [0] * 13
    mailbox = bytearray(64)
    ranks = placement.split("/")
    if len(ranks) != 8:
        raise InvalidFenError(f"expected 8 ranks in FEN, found {len(ranks)}")

    for rank_index, row in enumerate(reversed(ranks)):
        file_index = 0
        for char in row:
            if char.isdigit():
                count = int(char)
                if count == 0:
                    raise InvalidFenError("zero-length FEN run")
                file_index += count
                if file_index > 8:
                    raise InvalidFenError(f"rank {rank_index + 1} overflows: {row!r}")
                continue
            if char not in "PNBRQKpnbrqk":
                raise InvalidFenError(f"invalid piece character: {char!r}")
            if file_index >= 8:
                raise InvalidFenError(f"rank {rank_index + 1} overflows: {row!r}")
            sq = rank_index * 8 + file_index
            code = piece_from_char(char)
            pieces[code] |= 1 << sq
            mailbox[sq] = code
            file_index += 1
        if file_index != 8:
            raise InvalidFenError(f"rank {rank_index + 1} has {file_index} squares, not 8")

    occupancy = [0, 0]
    for code in range(1, 13):
        occupancy[(code - 1) // 6] |= pieces[code]

    if side_field == "w":
        side = Color.WHITE
    elif side_field == "b":
        side = Color.BLACK
    else:
        raise InvalidFenError(f"invalid side-to-move field: {side_field!r}")

    if castling_field == "-":
        castling = 0
    else:
        castling = 0
        seen = set()
        for char in castling_field:
            if char in seen:
                raise InvalidFenError(f"duplicate castling right: {char!r}")
            seen.add(char)
            for symbol, mask in _CASTLE_CHARS:
                if char == symbol:
                    castling |= mask
                    break
            else:
                raise InvalidFenError(f"invalid castling field: {castling_field!r}")
        _validate_castling_placement(pieces, castling, strict=strict)

    if ep_field == "-":
        ep_square = -1
    else:
        try:
            ep_file = ord(ep_field[0]) - ord("a")
            ep_rank = int(ep_field[1]) - 1
        except (ValueError, IndexError) as exc:
            raise InvalidFenError(f"invalid en-passant field: {ep_field!r}") from exc
        if not (0 <= ep_file < 8 and 0 <= ep_rank < 8) or len(ep_field) != 2:
            raise InvalidFenError(f"invalid en-passant field: {ep_field!r}")
        ep_square = ep_rank * 8 + ep_file
        expected_rank = 5 if side is Color.WHITE else 2
        if ep_rank != expected_rank:
            if strict:
                raise InvalidFenError(
                    f"en-passant square {ep_field!r} is on the wrong rank for {side.name.lower()}"
                )
        if strict and (mailbox[ep_square] != EMPTY):
            raise InvalidFenError(f"en-passant target {ep_field!r} is occupied")

    try:
        halfmove_clock = int(halfmove_field)
        fullmove_number = int(fullmove_field)
    except ValueError as exc:
        raise InvalidFenError("halfmove and fullmove fields must be integers") from exc
    if halfmove_clock < 0:
        raise InvalidFenError("halfmove clock cannot be negative")
    if fullmove_number < 1:
        raise InvalidFenError("fullmove number must be at least 1")

    if strict:
        _validate_position(pieces, mailbox)

    return Position(
        pieces=tuple(pieces),
        occupancy=(occupancy[0], occupancy[1]),
        mailbox=bytes(mailbox),
        side_to_move=side,
        castling=castling,
        ep_square=ep_square,
        halfmove_clock=halfmove_clock,
        fullmove_number=fullmove_number,
    )


def _validate_castling_placement(pieces: list[int], castling: int, *, strict: bool) -> None:
    if not strict:
        return
    checks = (
        (1, 4, 7, "K"),  # e1, h1
        (2, 4, 0, "Q"),  # e1, a1
        (4, 60, 63, "k"),  # e8, h8
        (8, 60, 56, "q"),  # e8, a8
    )
    for mask, king_square, rook_square, label in checks:
        if castling & mask:
            king_code = 6 if label.isupper() else 12
            rook_code = 4 if label.isupper() else 10
            if not (pieces[king_code] & (1 << king_square)):
                raise InvalidFenError(f"castling right {label!r} has no king on its home square")
            if not (pieces[rook_code] & (1 << rook_square)):
                raise InvalidFenError(f"castling right {label!r} has no rook on its home square")


def _validate_position(pieces: list[int], mailbox: bytearray) -> None:
    if not pieces[6]:
        raise InvalidFenError("white has no king")
    if not pieces[12]:
        raise InvalidFenError("black has no king")
    for code in (6, 12):
        if pieces[code].bit_count() > 1:
            raise InvalidFenError("a side has more than one king")
    for sq in range(64):
        code = mailbox[sq]
        if not code:
            continue
        kind = piece_type(code)
        if kind is PieceType.PAWN and rank_of(sq) in (0, 7):
            raise InvalidFenError("pawn on the first or last rank")


def emit_fen(position: object) -> str:  # noqa: ANN401 - structural input
    """Render a :class:`Position` or :class:`Board` as FEN."""

    mailbox = position.mailbox  # type: ignore[attr-defined]
    rows: list[str] = []
    for rank_index in range(7, -1, -1):
        empty = 0
        row: list[str] = []
        for file_index in range(8):
            code = int(mailbox[rank_index * 8 + file_index])
            if code == EMPTY:
                empty += 1
                continue
            if empty:
                row.append(str(empty))
                empty = 0
            row.append(piece_char(code))
        if empty:
            row.append(str(empty))
        rows.append("".join(row))

    side = position.side_to_move  # type: ignore[attr-defined]
    side_char = "w" if side is Color.WHITE else "b"

    castling = int(position.castling)  # type: ignore[attr-defined]
    castling_text = "".join(symbol for symbol, mask in _CASTLE_CHARS if castling & mask) or "-"

    ep_square = int(position.ep_square)  # type: ignore[attr-defined]
    ep_text = square_name(ep_square) if ep_square >= 0 else "-"

    halfmove = int(position.halfmove_clock)  # type: ignore[attr-defined]
    fullmove = int(position.fullmove_number)  # type: ignore[attr-defined]
    return f"{'/'.join(rows)} {side_char} {castling_text} {ep_text} {halfmove} {fullmove}"


def piece_name(code: int) -> str:
    """Human-readable piece name, useful in errors and tests."""

    if code == EMPTY:
        return "empty"
    return f"{piece_color(code).name.lower()} {piece_type(code).name.lower()}"
