"""UCI server: handshake, options, position setup and a depth-limited search."""

from __future__ import annotations

import io

from chess_observatory.core.moves import move_to_uci
from chess_observatory.search.params import ParamRegistry
from chess_observatory.uci.server import UciEngine


def _engine() -> tuple[UciEngine, io.StringIO]:
    output = io.StringIO()
    return UciEngine(output_stream=output), output


def test_handshake_advertises_every_registry_option() -> None:
    engine, output = _engine()
    assert engine.handle("uci") is True
    text = output.getvalue()
    assert "id name ChessObservatory Own Engine" in text
    assert "option name search.hash_mb type spin" in text
    assert "option name search.delta_prune type check" in text
    for param in ParamRegistry().sorted_params():
        assert f"option name {param.name} type" in text, param.name
    assert "uciok" in text


def test_isready_and_setoption() -> None:
    engine, output = _engine()
    assert engine.handle("isready") is True
    assert "readyok" in output.getvalue()
    assert engine.handle("setoption name search.delta_prune value false") is True
    assert engine.params["search.delta_prune"].default == 0.0
    assert engine.handle("setoption name Hash value 64") is True
    assert engine.params["search.hash_mb"].default == 64.0


def test_position_startpos_applies_moves() -> None:
    engine, _output = _engine()
    assert engine.handle("position startpos moves e2e4 e7e5") is True
    assert engine.board.fullmove == 2
    assert len(engine.history) == 2


def test_go_depth_two_returns_info_and_bestmove() -> None:
    engine, output = _engine()
    assert engine.handle("position startpos moves e2e4 e7e5") is True
    assert engine.handle("go depth 2") is True
    engine.wait()
    text = output.getvalue()
    assert "info depth 2" in text
    assert "bestmove " in text
    assert engine.result is not None
    assert engine.result.depth == 2
    assert engine.result.pv
    assert move_to_uci(engine.result.pv[0]) in text


def test_quit_stops_the_loop() -> None:
    engine, _output = _engine()
    assert engine.handle("quit") is False
