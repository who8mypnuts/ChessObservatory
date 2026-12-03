"""Unit tests for the full gauntlet execution workflow (Phase 3, step 12).

This file tests the integration of UciClient, TournamentManager, and the overall gauntlet coordination.
"""

import chess

import asyncio
import pytest
from pathlib import Path
from typing import Sequence

from chess_observatory.errors import (
    EngineError,
    EngineTimeoutError,
    EngineCrashError,
)
from chess_observatory.search.limits import SearchLimits
from chess_observatory.uci.client import UciClient
from chess_observatory.uci.manager import UciManager
from chess_observatory.uci.tournament import TournamentManager
from chess_observatory.uci.quirks import Quirks
from chess_observatory.uci.registry import EngineSpec, EngineRegistry

# Re-use the fake engine setup from the base test
from tests.fixtures.fake_engine import _spec, FIXTURE, OPTIONS

@pytest.mark.asyncio
async def test_tournament_manager_initialization_and_readiness() -> None:
    """Test that the manager can correctly initialize and check clients."""
    async def scenario() -> None:
        # Setup with minimal quirks
        spec = _spec(quirks=Quirks())
        client = UciClient(spec)
        await client.start()
        
        registry = EngineRegistry({
            spec.id: spec
        })
        manager = TournamentManager(registry, {spec.id: client})
        
        # Test that manager knows about the participant
        assert manager.registry == registry
        assert len(manager.clients) == 1
        
    await scenario()


@pytest.mark.asyncio
async def test_gauntlet_full_workflow_execution() -> None:
    """
    The main integration test: simulates a full, multi-engine gauntlet run
    and checks that the manager handles success, failure, and state progression.
    """
    async def scenario() -> None:
        # Setup 3 fake engines: one standard, one with slow-stop, one with crashes/quirk
        spec_normal = _spec(quirks=Quirks())
        spec_slow = _spec(quirks=Quirks(slow_stop=True))
        spec_faulty = _spec(quirks=Quirks(no_wdl=True))

        registry = EngineRegistry({
            "fake-normal": spec_normal,
            "fake-slow": spec_slow,
            "fake-faulty": spec_faulty,
        })
        
        # The manager needs initial clients for the gauntlet simulation
        client_normal = UciClient(spec_normal)
        await client_normal.start()
        client_slow = UciClient(spec_slow)
        await client_slow.start()
        client_faulty = UciClient(spec_faulty)
        await client_faulty.start()

        clients: dict[str, UciClient] = {
            "fake-normal": client_normal,
            "fake-slow": client_slow,
            "fake-faulty": client_faulty,
        }
        
        manager = TournamentManager(registry, clients)
        
        # Test 1: Run the gauntlet with functional engines
        limits = SearchLimits(depth=3, movetime_ms=1000)
        gauntlet_result = manager.run_gauntlet(
            engine_ids=["fake-normal", "fake-slow", "fake-faulty"],
            limits=limits,
            max_rounds=5
        )

        assert gauntlet_result["rounds"] is not None
        assert len(gauntlet_result["rounds"]) == 5
        
        # Test 2: Check for correct failure handling in round 1 (using the faulty engine)
        # We expect the faulty engine's result for the first round to contain an error key
        first_round = gauntlet_result["rounds"][0]
        assert "fake-faulty" in first_round
        assert "error" in first_round["fake-faulty"]
        
        # Cleanup
        await client_normal.close()
        await client_slow.close()
        await client_faulty.close()

    await scenario()
