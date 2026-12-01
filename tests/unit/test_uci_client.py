"""UCI client against the scriptable fake engine: lifecycle, options, search.

Every test drives a real subprocess, so the fake engine is the oracle for
timeouts, crashes, slow stops and protocol noise (plan §8.6). Async scenarios
run under :func:`asyncio.run`; the project deliberately has no pytest-asyncio.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest

from chess_observatory.errors import (
    EngineCrashError,
    EngineNotFoundError,
    EngineProtocolError,
    EngineTimeoutError,
)
from chess_observatory.search.limits import SearchLimits
from chess_observatory.uci.client import UciClient
from chess_observatory.uci.quirks import Quirks
from chess_observatory.uci.registry import EngineSpec

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "fake_engine.py"
OPTION_MAP = {
    "threads": "Threads",
    "hash_mb": "Hash",
    "multipv": "MultiPV",
    "syzygy_path": "SyzygyPath",
}


def _spec(
    variant: str = "normal",
    *,
    quirks: Quirks | None = None,
    option_map: dict[str, str] | None = None,
) -> EngineSpec:
    return EngineSpec(
        id=f"fake-{variant}",
        name="Fake",
        command=sys.executable,
        args=(str(FIXTURE), "--variant", variant),
        option_map=OPTION_MAP if option_map is None else option_map,
        quirks=quirks or Quirks(),
    )


def _run[T](coro: Coroutine[Any, Any, T], *, timeout: float = 20.0) -> T:
    return asyncio.run(asyncio.wait_for(coro, timeout=timeout))


async def _engine_options(client: UciClient) -> dict[str, str]:
    """Ask the fake engine to echo the options it stored."""
    await client._send("getoptions")
    await asyncio.sleep(0.2)
    seen: dict[str, str] = {}
    for info in client._infos:
        if info.string is not None and info.string.startswith("option "):
            name, _, value = info.string[len("option ") :].partition("=")
            seen[name] = value
    return seen


# --------------------------------------------------------------------------- #
# Handshake
# --------------------------------------------------------------------------- #
def test_handshake_reports_identity_and_options() -> None:
    async def scenario() -> None:
        async with UciClient(_spec()) as client:
            caps = client.capabilities
            assert caps.name == "Fake Engine"
            assert caps.author == "Chess Observatory tests"
            assert caps.supports("Hash")
            assert caps.options["Hash"].max_value == 33554432
            assert caps.options["SyzygyPath"].default == "<empty>"
            assert client.started

    _run(scenario())


def test_utf8_engine_name_decodes() -> None:
    async def scenario() -> None:
        async with UciClient(_spec("utf8")) as client:
            assert client.capabilities.name == "Fake Ünïcode Engine"

    _run(scenario())


def test_missing_binary_raises_not_found_before_spawning() -> None:
    async def scenario() -> None:
        spec = EngineSpec(id="missing", name="Missing", command="/nonexistent/engine")
        with pytest.raises(EngineNotFoundError):
            await UciClient(spec).start()

    _run(scenario())


def test_silent_engine_times_out_on_handshake() -> None:
    async def scenario() -> None:
        client = UciClient(_spec("silent"), start_timeout=0.3, kill_timeout=0.2)
        with pytest.raises(EngineTimeoutError):
            await client.start()
        assert not client.started

    _run(scenario())


# --------------------------------------------------------------------------- #
# Options
# --------------------------------------------------------------------------- #
def test_configure_maps_logical_options_and_reports_applied() -> None:
    async def scenario() -> None:
        async with UciClient(_spec()) as client:
            applied = await client.configure(
                threads=2, hash_mb=64, multipv=3, syzygy_path="/tmp/tb"
            )
            assert applied == ("Threads", "Hash", "MultiPV", "SyzygyPath")
            seen = await _engine_options(client)
            assert seen["Threads"] == "2"
            assert seen["Hash"] == "64"
            assert seen["MultiPV"] == "3"
            assert seen["SyzygyPath"] == "/tmp/tb"

    _run(scenario())


def test_configure_skips_missing_options_unless_strict() -> None:
    async def scenario() -> None:
        async with UciClient(_spec("missing-option")) as client:
            assert await client.configure(hash_mb=64) == ()
            with pytest.raises(EngineProtocolError):
                await client.configure(hash_mb=64, strict=True)
            assert await client.configure(threads=2) == ("Threads",)

    _run(scenario())


def test_configure_skips_multipv_when_not_advertised() -> None:
    async def scenario() -> None:
        async with UciClient(_spec("no-multipv")) as client:
            assert await client.configure(multipv=4) == ()
            result = await client.analyse(None, SearchLimits(depth=2), multipv=4)
            assert result.best_move == "e2e4"

    _run(scenario())


def test_configure_respects_no_multipv_quirk() -> None:
    async def scenario() -> None:
        spec = _spec(quirks=Quirks(no_multipv=True))
        async with UciClient(spec) as client:
            assert await client.configure(multipv=4) == ()
            result = await client.analyse(None, SearchLimits(depth=2), multipv=4)
            assert result.best_move == "e2e4"

    _run(scenario())


def test_threads_are_capped_by_the_quirk() -> None:
    async def scenario() -> None:
        spec = _spec(quirks=Quirks(max_threads=2))
        async with UciClient(spec) as client:
            assert await client.configure(threads=8) == ("Threads",)
            seen = await _engine_options(client)
            assert seen["Threads"] == "2"

    _run(scenario())


def test_set_option_rejects_unadvertised_option() -> None:
    async def scenario() -> None:
        async with UciClient(_spec()) as client:
            with pytest.raises(EngineProtocolError):
                await client.set_option("Nope", 1)

    _run(scenario())


def test_quoting_quirk_wraps_string_values() -> None:
    async def scenario() -> None:
        spec = _spec("quoting", quirks=Quirks(quoting=True))
        async with UciClient(spec) as client:
            await client.configure(syzygy_path="/tmp/tb")
            seen = await _engine_options(client)
            assert seen["SyzygyPath"] == '"/tmp/tb"'
            assert client._format_value(True) == "true"
            assert client._format_value(False) == "false"

    _run(scenario())


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #
def test_analyse_returns_bestmove_and_deepest_info() -> None:
    async def scenario() -> None:
        async with UciClient(_spec()) as client:
            result = await client.analyse(None, SearchLimits(depth=4))
            assert result.best_move == "e2e4"
            assert result.bestmove is not None
            assert result.bestmove.ponder == "e7e5"
            assert result.last_info is not None
            assert result.last_info.depth == 4
            assert result.last_info.pv == ("e2e4", "e7e5")
            assert result.last_info.score is not None
            assert result.elapsed_ms >= 0.0
            assert result.capabilities.supports("Hash")

    _run(scenario())


def test_analyse_with_position_moves_and_mate_score() -> None:
    async def scenario() -> None:
        async with UciClient(_spec("mate")) as client:
            result = await client.analyse(
                "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                SearchLimits(depth=3),
                moves=("e2e4", "e7e5"),
            )
            assert result.last_info is not None
            assert result.last_info.score is not None
            assert result.last_info.score.is_mate
            assert result.last_info.score.mate == 3
            assert result.last_info.score.centipawns() > 0.0

    _run(scenario())


def test_analyse_without_wdl_and_with_huge_pv() -> None:
    async def scenario() -> None:
        async with UciClient(_spec("no-wdl")) as client:
            result = await client.analyse(None, SearchLimits(depth=2))
            assert result.last_info is not None
            assert result.last_info.wdl is None
        async with UciClient(_spec("huge-pv")) as client:
            result = await client.analyse(None, SearchLimits(depth=2))
            assert result.last_info is not None
            assert len(result.last_info.pv) == 200

    _run(scenario())


def test_analyse_survives_garbage_lines() -> None:
    async def scenario() -> None:
        async with UciClient(_spec("garbage")) as client:
            result = await client.analyse(None, SearchLimits(depth=2))
            assert result.best_move == "e2e4"
            assert client._unknown

    _run(scenario())


def test_bestmove_0000_is_reported_as_no_move() -> None:
    async def scenario() -> None:
        async with UciClient(_spec("nomove")) as client:
            result = await client.analyse(None, SearchLimits(depth=2))
            assert result.bestmove is not None
            assert result.bestmove.move == "0000"
            assert result.best_move is None

    _run(scenario())


def test_crashing_engine_raises_crash_error() -> None:
    async def scenario() -> None:
        async with UciClient(_spec("crash")) as client:
            with pytest.raises(EngineCrashError):
                await client.analyse(None, SearchLimits(depth=2))

    _run(scenario())


def test_stop_finishes_an_infinite_search() -> None:
    async def scenario() -> None:
        async with UciClient(_spec(), stop_timeout=2.0) as client:
            task = asyncio.create_task(client.analyse(None, SearchLimits(infinite=True)))
            await asyncio.sleep(0.2)
            await client.stop()
            result = await task
            assert result.best_move == "e2e4"

    _run(scenario())


def test_slow_stop_waits_for_bestmove() -> None:
    async def scenario() -> None:
        spec = _spec("slow-stop", quirks=Quirks(slow_stop=True))
        async with UciClient(spec, stop_timeout=2.0) as client:
            task = asyncio.create_task(client.analyse(None, SearchLimits(depth=3)))
            await asyncio.sleep(0.2)
            await client.stop()
            result = await task
            assert result.best_move == "e2e4"

    _run(scenario())


def test_search_timeout_aborts_and_leaves_engine_usable() -> None:
    async def scenario() -> None:
        spec = _spec("slow-stop", quirks=Quirks(slow_stop=True))
        client = UciClient(spec, command_timeout=0.3, stop_timeout=2.0)
        await client.start()
        with pytest.raises(EngineTimeoutError):
            await client.analyse(None, SearchLimits(depth=1))
        assert client.started
        await client.new_game()
        await client.close()

    _run(scenario())


def test_restart_relaunches_the_process() -> None:
    async def scenario() -> None:
        client = UciClient(_spec())
        await client.start()
        await client.restart()
        assert client.restarts == 1
        assert client.started
        result = await client.analyse(None, SearchLimits(depth=2))
        assert result.best_move == "e2e4"
        await client.close()

    _run(scenario())


def test_new_game_round_trips_isready() -> None:
    async def scenario() -> None:
        async with UciClient(_spec()) as client:
            await client.new_game()
            result = await client.analyse(None, SearchLimits(depth=2))
            assert result.best_move == "e2e4"

    _run(scenario())
