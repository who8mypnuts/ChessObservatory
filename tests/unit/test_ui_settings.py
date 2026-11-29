"""UI metadata: every engine parameter has exactly one settings control."""

from __future__ import annotations

from chess_observatory.search.params import ParamRegistry, ParamType
from chess_observatory.ui.settings import parameter_controls


def test_every_parameter_has_exactly_one_control() -> None:
    registry = ParamRegistry()
    controls = parameter_controls(registry)
    assert [control.name for control in controls] == [
        param.name for param in registry.sorted_params()
    ]
    assert len({control.name for control in controls}) == len(controls) == len(registry)


def test_control_kinds_follow_parameter_types() -> None:
    registry = ParamRegistry()
    kinds = {control.name: control.kind for control in parameter_controls(registry)}
    for param in registry.sorted_params():
        if param.type is ParamType.BOOL:
            assert kinds[param.name] == "switch"
        elif param.type is ParamType.INT:
            assert kinds[param.name] == "spin"
        else:
            assert kinds[param.name] == "slider"


def test_controls_carry_labels_ranges_and_docs() -> None:
    registry = ParamRegistry()
    for control in parameter_controls(registry):
        param = registry[control.name]
        assert control.label
        assert control.doc == param.doc
        assert control.default == param.default
        assert control.minimum == param.min
        assert control.maximum == param.max
        assert control.step == param.step
        assert control.tier == param.tier.value
        assert control.determinism == param.determinism.value
        assert control.restart_required == param.restart_required
