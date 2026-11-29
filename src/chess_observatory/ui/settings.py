"""UI control metadata derived from the search parameter registry.

The designed settings panel arrives in Phase 6. This module already exposes the
metadata the panel will bind to, so the CLI, UCI options, docs and UI cannot
drift apart (Phase 2 gate: every parameter appears in all four surfaces).
"""

from __future__ import annotations

from dataclasses import dataclass

from chess_observatory.search.params import Param, ParamRegistry, ParamType


@dataclass(frozen=True, slots=True)
class ParamControl:
    """One registry parameter rendered as a settings control."""

    name: str
    label: str
    kind: str
    default: float
    minimum: float | None
    maximum: float | None
    step: float
    tier: str
    determinism: str
    restart_required: bool
    doc: str


def _label(name: str) -> str:
    """Human-readable label from the final dotted segment of a parameter name."""
    short = name.rsplit(".", 1)[-1]
    return short.replace("_", " ").title()


def _kind(param: Param) -> str:
    """Widget kind (``switch``, ``spin`` or ``slider``) for a parameter type."""
    if param.type is ParamType.BOOL:
        return "switch"
    if param.type is ParamType.INT:
        return "spin"
    return "slider"


def parameter_controls(registry: ParamRegistry | None = None) -> tuple[ParamControl, ...]:
    """Return one control description per registered parameter, sorted by name."""
    registry = registry or ParamRegistry()
    return tuple(
        ParamControl(
            name=param.name,
            label=_label(param.name),
            kind=_kind(param),
            default=float(param.default),
            minimum=param.min,
            maximum=param.max,
            step=float(param.step),
            tier=param.tier.value,
            determinism=param.determinism.value,
            restart_required=param.restart_required,
            doc=param.doc,
        )
        for param in registry.sorted_params()
    )
