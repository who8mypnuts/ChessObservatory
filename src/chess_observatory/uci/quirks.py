"""Per-engine adapter quirks (Phase 3, step 4).

Real engines deviate from the UCI specification in small, well-known ways. The
flags here are data, not branches: the registry attaches a :class:`Quirks`
value to each engine and the client consults it. Every flag has a matching
``FakeEngine`` variant so the adapter's behaviour is tested, not assumed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from typing import Any

from chess_observatory.errors import EngineConfigError


@dataclass(frozen=True, slots=True)
class Quirks:
    """Deviations an engine needs the adapter to tolerate."""

    slow_stop: bool = False
    """Wait for ``bestmove`` after ``stop`` instead of assuming an immediate stop."""

    no_multipv: bool = False
    """The engine does not support MultiPV; never send the option."""

    no_wdl: bool = False
    """The engine never emits ``wdl``; do not expect it in results."""

    quoting: bool = False
    """Quote string option values, as some engines expect."""

    no_uci_new_game: bool = False
    """The engine rejects ``ucinewgame``; reset with ``isready`` instead."""

    needs_isready_after_stop: bool = False
    """Synchronise with ``isready`` after ``stop`` before reusing the engine."""

    max_threads: int | None = None
    """Hard cap on the thread option, when the engine advertises a smaller limit."""

    def merged(self, overrides: Mapping[str, Any]) -> Quirks:
        """Return a copy with validated overrides applied."""
        known = {field.name for field in fields(self)}
        unknown = set(overrides) - known
        if unknown:
            raise EngineConfigError(
                f"Unknown engine quirk(s): {', '.join(sorted(unknown))}.",
                hint="Use one of: " + ", ".join(sorted(known)) + ".",
            )
        return replace(self, **overrides)

    def to_dict(self) -> dict[str, object]:
        """Plain mapping for diagnostics and round-trip tests."""
        return {field.name: getattr(self, field.name) for field in fields(self)}


DEFAULT_QUIRKS = Quirks()
