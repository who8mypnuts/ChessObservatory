"""UCI Manager and Orchestrator (Phase 3, step 1).

Handles top-level workflows: gauntlet setup, state persistence, and job management.
"""

from __future__ import annotations

from chess_observatory.uci.tournament import TournamentManager
from chess_observatory.uci.client import UciClient
from chess_observatory.uci.registry import EngineRegistry
from chess_observatory.search.limits import SearchLimits
from chess_observatory.errors import (
    EngineError,
    EngineProtocolError,
    EngineTimeoutError,
)


class UciManager:
    """
    Manages the lifecycle of multiple external engines.
    Acts as the central coordinator for comparison and competition.
    """

    def __init__(self, registry: EngineRegistry) -> None:
        self.registry = registry
        self.clients: dict[str, UciClient] = {}
        self.engine_specs: dict[str, EngineSpec] = {
            spec.id: spec for spec in registry.sorted_specs()
        }

    def setup_engines(self, engine_ids: Sequence[str]) -> None:
        """
        Initializes UciClients for the specified engines.
        This method creates a client for each engine and handles initial connection attempts.
        """
        self.clients.clear()
        for engine_id in engine_ids:
            if engine_id not in self.engine_specs:
                raise EngineProtocolError(
                    f"Unknown engine ID: {engine_id}. Must be listed in the registry.",
                    hint="Check the engine ID spelling or add the engine to the registry."
                )
            spec = self.engine_specs[engine_id]
            try:
                # Using an async run here is a placeholder for the actual async execution
                # In a real CLI context, this setup would be async/asyncio.run
                client = UciClient(spec)
                # Attempt a handshake to ensure connectivity/installation
                client.start()
                self.clients[engine_id] = client
                print(f"Successfully initialized client for {spec.name} ({engine_id}).")
            except EngineError as e:
                print(f"Failed to initialize {spec.name}: {e}")
                # Do not raise here; just skip this engine
                pass

    def run_gauntlet(
        self,
        engine_ids: Sequence[str],
        limits: SearchLimits,
        max_rounds: int = 200,
        opening_book_name: str | None = None,
    ) -> dict:
        """
        Orchestrates and executes the full gauntlet workflow.
        This is the public-facing entry point for competition testing.
        """
        # 1. Setup all required clients (this handles checks and restarts)
        self.setup_engines(engine_ids)
        
        # 2. Delegate the complex logic to the TournamentManager
        from .uci.tournament import TournamentManager
        manager = TournamentManager(self.registry, self.clients)
        return manager.run_gauntlet(
            engine_ids, limits, max_rounds, opening_book_name
        )

# Mock async function for synchronous testing
def run_sync_gauntlet_setup(
    registry: EngineRegistry,
    engine_ids: Sequence[str],
    limits: SearchLimits,
    max_rounds: int = 200
) -> dict:
    """Synchronous wrapper for the main gauntlet execution pathway."""
    # This serves as the synchronous API for the CLI.
    manager = UciManager(registry)
    return manager.run_gauntlet(engine_ids, limits, max_rounds)
