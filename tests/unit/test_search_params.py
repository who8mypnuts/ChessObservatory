"""Parameter registry: defaults, validation, round-trip and generated docs."""

from __future__ import annotations

from pathlib import Path

import pytest

from chess_observatory.search.params import (
    DEFAULT_PARAMS,
    Determinism,
    Param,
    ParamRegistry,
    ParamTier,
    ParamType,
    parse_param_value,
)

EXPECTED_DEFAULTS = {
    "search.max_depth": (32.0, 1.0, 100.0),
    "search.multipv": (1.0, 1.0, 32.0),
    "search.hash_mb": (256.0, 16.0, 1024.0),
    "search.threads": (1.0, 1.0, 16.0),
    "search.delta_prune": (1.0, None, None),
    "search.qsearch_checks": (1.0, None, None),
    "search.pvs": (1.0, None, None),
    "search.aspiration": (1.0, None, None),
    "search.aspiration_delta": (50.0, 10.0, 500.0),
    "search.null_move": (1.0, None, None),
    "search.lmr": (1.0, None, None),
    "search.lmp": (1.0, None, None),
    "search.futility": (1.0, None, None),
    "search.razoring": (1.0, None, None),
    "search.see_pruning": (1.0, None, None),
    "search.check_extension": (1.0, None, None),
    "search.singular_extensions": (0.0, None, None),
    "search.mate_distance": (1.0, None, None),
    "search.draw_detection": (1.0, None, None),
    "search.contempt": (0.0, -1000.0, 1000.0),
    "search.soft_hard_ratio": (0.75, 0.1, 1.0),
    "search.move_overhead_ms": (0.0, 0.0, 5000.0),
}


def test_registry_declares_the_phase_2_knobs() -> None:
    registry = ParamRegistry()
    assert set(DEFAULT_PARAMS) == set(EXPECTED_DEFAULTS)
    assert "search.max_depth" in registry
    assert len(registry) == len(EXPECTED_DEFAULTS)
    for name in EXPECTED_DEFAULTS:
        assert registry.get(name) is not None, name


def test_with_values_validates_and_overrides_defaults() -> None:
    registry = ParamRegistry().with_values({"search.max_depth": 7, "search.delta_prune": 0})
    assert registry["search.max_depth"].default == 7.0
    assert registry["search.delta_prune"].default == 0.0
    with pytest.raises(ValueError):
        ParamRegistry().with_values({"search.max_depth": 0})


def test_defaults_and_ranges_are_reported() -> None:
    registry = ParamRegistry()
    max_depth = registry["search.max_depth"]
    assert max_depth.default == 32.0
    assert max_depth.min == 1.0
    assert max_depth.max == 100.0
    assert max_depth.step == 1.0
    assert max_depth.tier is ParamTier.INTERMEDIATE
    assert max_depth.determinism is Determinism.ALWAYS
    assert max_depth.restart_required is False
    delta = registry["search.delta_prune"]
    assert delta.type is ParamType.BOOL
    assert delta.determinism is Determinism.ALWAYS
    assert delta.restart_required is False


def test_threads_are_hardware_dependent_and_restart_required() -> None:
    registry = ParamRegistry()
    threads = registry["search.threads"]
    assert threads.determinism is Determinism.HARDWARE_DEPENDENT
    assert threads.restart_required is True


def test_validate_accepts_values_inside_the_range() -> None:
    registry = ParamRegistry()
    assert registry.validate("search.max_depth", 64) == 64.0
    assert registry.validate("search.threads", 4) == 4.0


def test_validate_accepts_boundaries() -> None:
    registry = ParamRegistry()
    assert registry.validate("search.max_depth", 1) == 1.0
    assert registry.validate("search.max_depth", 100) == 100.0


def test_validate_rejects_values_outside_the_range() -> None:
    registry = ParamRegistry()
    with pytest.raises(ValueError, match="below the minimum"):
        registry.validate("search.max_depth", 0)
    with pytest.raises(ValueError, match="above the maximum"):
        registry.validate("search.max_depth", 101)
    with pytest.raises(KeyError):
        registry["search.does_not_exist"]


def test_parse_param_value_accepts_boolean_words() -> None:
    param = ParamRegistry()["search.pvs"]
    assert parse_param_value(param, "true") == 1.0
    assert parse_param_value(param, "OFF") == 0.0
    assert parse_param_value(param, "0") == 0.0


def test_parse_param_value_rejects_wrong_types() -> None:
    registry = ParamRegistry()
    with pytest.raises(ValueError):
        parse_param_value(registry["search.max_depth"], "1.5")
    with pytest.raises(ValueError):
        parse_param_value(registry["search.pvs"], "maybe")
    with pytest.raises(ValueError):
        parse_param_value(registry["search.contempt"], "nan")


def test_clamp_pushes_values_into_range() -> None:
    param = Param("search.max_depth", default=32.0, min=1.0, max=100.0)
    assert param.clamp(500.0) == 100.0
    assert param.clamp(-3.0) == 1.0
    assert param.validate(7.0) == 7.0


def test_to_dict_and_from_dict_round_trip() -> None:
    registry = ParamRegistry()
    again = ParamRegistry.from_dict(registry.to_dict())
    assert again.to_dict() == registry.to_dict()
    assert again["search.max_depth"].default == registry["search.max_depth"].default
    assert again["search.delta_prune"].default == registry["search.delta_prune"].default
    # Metadata must survive: a round-trip cannot turn booleans into ints.
    assert again.sorted_params() == registry.sorted_params()


def test_render_markdown_lists_every_registered_parameter() -> None:
    registry = ParamRegistry()
    markdown = registry.render_markdown()
    for name, (default, _min, _max) in EXPECTED_DEFAULTS.items():
        param = registry[name]
        assert name in markdown
        assert f"`{name}`" in markdown
        assert str(int(default)) in markdown
        assert param.doc in markdown
    assert "## Parameters" in markdown
    assert "## Reproducibility" in markdown
    assert "first-class, inspectable subsystem" in markdown
    assert "true" in markdown and "hardware_dependent" in markdown


def test_generated_docs_are_current() -> None:
    """``docs/search.md`` must be exactly what the registry renders today."""
    docs = Path(__file__).resolve().parents[2] / "docs" / "search.md"
    assert docs.read_text(encoding="utf-8") == ParamRegistry().render_markdown()


def test_registry_is_frozen_style_immutable_by_convention() -> None:
    registry = ParamRegistry()
    assert list(iter(registry)) == sorted(DEFAULT_PARAMS)
    assert len(registry) == len(DEFAULT_PARAMS)
