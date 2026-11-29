"""Search presets: Fast/Balanced/Deep/Proof/Analysis/Experiment (Phase 2, step 13)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from chess_observatory.core.position import BoardView
from chess_observatory.search.engine import SearchContext, SearchMode, resolve_context
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import ParamRegistry


@dataclass(frozen=True, slots=True)
class SearchPreset:
    """A named search effort with an explicit determinism contract."""

    name: str
    movetime_ms: float
    max_depth: int
    mode: SearchMode
    overrides: dict[str, float] = field(default_factory=dict)


PRESETS: dict[str, SearchPreset] = {
    "fast": SearchPreset("fast", 300.0, 4, SearchMode.TIME_BEST),
    "balanced": SearchPreset("balanced", 3000.0, 8, SearchMode.TIME_BEST),
    "deep": SearchPreset("deep", 0.0, 16, SearchMode.NODE_DETERMINISTIC),
    "proof": SearchPreset(
        "proof",
        0.0,
        20,
        SearchMode.PROOF,
        {
            "search.pvs": False,
            "search.aspiration": False,
            "search.null_move": False,
            "search.lmr": False,
            "search.lmp": False,
            "search.futility": False,
            "search.razoring": False,
            "search.see_pruning": False,
            "search.check_extension": False,
            "search.delta_prune": False,
        },
    ),
    "analysis": SearchPreset("analysis", 5000.0, 64, SearchMode.TIME_BEST),
    "experiment": SearchPreset("experiment", 0.0, 12, SearchMode.NODE_DETERMINISTIC),
}


def resolve_preset(name: str) -> SearchPreset:
    """Return the preset called ``name``; unknown names are errors."""
    try:
        return PRESETS[name]
    except KeyError:
        raise KeyError(f"unknown search preset {name!r}") from None


def context_for(
    name: str,
    *,
    evaluate: Callable[[BoardView], float],
    params: ParamRegistry | None = None,
) -> SearchContext:
    """Build a search context for a preset, keeping the preset's effort."""
    preset = resolve_preset(name)
    registry = (params or ParamRegistry()).with_values(preset.overrides)
    limits = SearchLimits(
        movetime_ms=preset.movetime_ms,
        depth=preset.max_depth,
        soft_hard_ratio=float(registry["search.soft_hard_ratio"].default),
        move_overhead_ms=float(registry["search.move_overhead_ms"].default),
    )
    return resolve_context(
        limits=limits,
        params=registry,
        evaluate=evaluate,
        max_depth=preset.max_depth,
        mode=preset.mode,
    )
