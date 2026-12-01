"""UCI protocol parsing: info, bestmove, options, ids and command formatting."""

from __future__ import annotations

from chess_observatory.search.engine import MATE_SCORE
from chess_observatory.search.limits import SearchLimits
from chess_observatory.uci.protocol import (
    BestMove,
    EngineId,
    Info,
    OptionSpec,
    ReadyOk,
    Score,
    ScoreBound,
    UciOk,
    Unknown,
    format_go,
    format_position,
    parse_line,
)


def test_parse_full_info_line() -> None:
    message = parse_line(
        "info depth 20 seldepth 31 multipv 2 score cp 35 lowerbound "
        "nodes 12345 nps 600000 hashfull 120 time 2050 pv e2e4 e7e5 g1f3"
    )
    assert isinstance(message, Info)
    assert message.depth == 20
    assert message.seldepth == 31
    assert message.multipv == 2
    assert message.score == Score(cp=35, bound=ScoreBound.LOWER)
    assert message.nodes == 12345
    assert message.nps == 600000
    assert message.hashfull == 120
    assert message.time_ms == 2050
    assert message.pv == ("e2e4", "e7e5", "g1f3")


def test_parse_mate_score_keeps_sign() -> None:
    message = parse_line("info depth 8 score mate -3 pv h7h8q")
    assert isinstance(message, Info)
    assert message.score is not None
    assert message.score.is_mate
    assert message.score.mate == -3
    assert message.score.centipawns() < 0
    assert abs(message.score.centipawns()) > MATE_SCORE - 10


def test_parse_wdl_and_string() -> None:
    wdl = parse_line("info depth 12 score cp 0 wdl 500 400 100")
    assert isinstance(wdl, Info)
    assert wdl.wdl == (500, 400, 100)
    text = parse_line("info string engine ready: ünïcode")
    assert isinstance(text, Info)
    assert text.string == "engine ready: ünïcode"


def test_parse_bestmove_and_none() -> None:
    assert parse_line("bestmove e2e4 ponder e7e5") == BestMove(
        raw="bestmove e2e4 ponder e7e5", move="e2e4", ponder="e7e5"
    )
    assert parse_line("bestmove 0000") == BestMove(raw="bestmove 0000", move="0000")


def test_parse_ids() -> None:
    assert parse_line("id name Stockfish 17") == EngineId(
        raw="id name Stockfish 17", name="Stockfish 17"
    )
    assert parse_line("id author the Stockfish team") == EngineId(
        raw="id author the Stockfish team", author="the Stockfish team"
    )


def test_parse_option_types() -> None:
    spin = parse_line("option name Hash type spin default 16 min 1 max 33554432")
    assert spin == OptionSpec(
        raw="option name Hash type spin default 16 min 1 max 33554432",
        name="Hash",
        type="spin",
        default="16",
        min_value=1,
        max_value=33554432,
    )
    combo = parse_line("option name Style type combo default Normal var Solid var Normal var Risky")
    assert isinstance(combo, OptionSpec)
    assert combo.values == ("Solid", "Normal", "Risky")
    text = parse_line("option name SyzygyPath type string default <empty>")
    assert isinstance(text, OptionSpec)
    assert text.default == "<empty>"


def test_parse_control_messages_and_garbage() -> None:
    assert parse_line("uciok") == UciOk(raw="uciok")
    assert parse_line("readyok") == ReadyOk(raw="readyok")
    assert parse_line("") is None
    assert parse_line("   ") is None
    assert parse_line("totally not uci") == Unknown(raw="totally not uci")
    assert isinstance(parse_line("info nonsense token"), Info)


def test_format_position() -> None:
    assert format_position(None) == "position startpos"
    assert format_position(None, ["e2e4", "e7e5"]) == "position startpos moves e2e4 e7e5"
    fen = "8/8/8/8/8/8/4K3/4k3 w - - 0 1"
    assert format_position(fen, ["e2e3"]) == f"position fen {fen} moves e2e3"


def test_format_go_from_limits() -> None:
    assert format_go(SearchLimits(depth=6)) == "go depth 6"
    assert format_go(SearchLimits(movetime_ms=250.0)) == "go movetime 250"
    assert (
        format_go(SearchLimits(wtime_ms=60_000.0, btime_ms=60_000.0, winc_ms=1_000.0))
        == "go wtime 60000 btime 60000 winc 1000"
    )
    assert format_go(SearchLimits(infinite=True)) == "go infinite"
    assert format_go(SearchLimits()) == "go infinite"
