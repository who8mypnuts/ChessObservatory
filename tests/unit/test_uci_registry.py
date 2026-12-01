"""Engine registry: built-ins, TOML overrides, validation and discovery."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from chess_observatory.errors import EngineConfigError, EngineNotFoundError
from chess_observatory.uci.quirks import Quirks
from chess_observatory.uci.registry import (
    BUILT_IN_ENGINES,
    EngineKind,
    EngineRegistry,
    EngineSpec,
    default_registry,
    load_registry,
)


def test_default_registry_contains_the_documented_engines() -> None:
    registry = default_registry()
    assert list(registry) == ["berserk", "ethereal", "igel", "lc0", "rubichess", "stockfish"]
    assert len(registry) == len(BUILT_IN_ENGINES)
    assert registry["stockfish"].license == "GPL-3.0"
    assert registry["lc0"].kind is EngineKind.NEURAL
    assert registry["lc0"].needs_gpu is True
    assert registry["lc0"].weights_license


def test_spec_resolves_absolute_and_path_commands() -> None:
    spec = EngineSpec(id="python", name="Python", command=sys.executable)
    assert spec.resolve() == Path(sys.executable)
    assert spec.launch_argv() == (sys.executable,)
    missing = EngineSpec(id="missing", name="Missing", command="/nonexistent/engine")
    assert missing.resolve() is None
    with pytest.raises(EngineNotFoundError):
        missing.require_path()


def test_spec_validation_rejects_unsafe_or_incomplete_entries() -> None:
    with pytest.raises(EngineConfigError):
        EngineSpec(id="Bad Id", name="x", command="x").validate()
    with pytest.raises(EngineConfigError):
        EngineSpec(id="ok", name="x", command="engine; rm -rf /").validate()
    with pytest.raises(EngineConfigError):
        EngineSpec(id="neural", name="x", command="x", kind=EngineKind.NEURAL).validate()
    with pytest.raises(EngineConfigError):
        EngineSpec(id="ok", name="x", command="x", sha256="not-a-hash").validate()
    with pytest.raises(EngineConfigError):
        EngineSpec(id="ok", name="x", command="x", download_url="ftp://x").validate()


def test_quirks_merge_and_reject_unknown_flags() -> None:
    merged = Quirks(slow_stop=True).merged({"no_wdl": True})
    assert merged.slow_stop is True
    assert merged.no_wdl is True
    with pytest.raises(EngineConfigError):
        Quirks().merged({"made_up": True})


def test_load_registry_merges_user_overrides(tmp_path: Path) -> None:
    path = tmp_path / "engines.toml"
    path.write_text(
        """
[engines.stockfish]
command = "/bin/echo"

[engines.my-engine]
name = "My Engine"
command = "/bin/echo"
license = "MIT"
source = "https://example.com/source"
args = ["--variant", "normal"]

[engines.my-engine.quirks]
slow_stop = true

[engines.my-engine.option_map]
threads = "CPU"
""",
        encoding="utf-8",
    )
    registry = load_registry(path)
    stockfish = registry["stockfish"]
    assert stockfish.command == "/bin/echo"
    assert stockfish.name == "Stockfish"
    assert stockfish.option_map["hash_mb"] == "Hash"
    custom = registry["my-engine"]
    assert custom.name == "My Engine"
    assert custom.args == ("--variant", "normal")
    assert custom.quirks.slow_stop is True
    assert custom.option_for("threads") == "CPU"


def test_missing_registry_file_returns_the_base(tmp_path: Path) -> None:
    registry = load_registry(tmp_path / "absent.toml")
    assert len(registry) == len(BUILT_IN_ENGINES)


def test_registry_rejects_unknown_keys_and_bad_values(tmp_path: Path) -> None:
    path = tmp_path / "engines.toml"
    path.write_text("[engines.x]\nname = 'X'\ncommand = 'x'\nnope = 1\n", encoding="utf-8")
    with pytest.raises(EngineConfigError):
        load_registry(path)
    path.write_text("other = 1\n", encoding="utf-8")
    with pytest.raises(EngineConfigError):
        load_registry(path)
    path.write_text("[engines.x]\nname = 'X'\ncommand = 'x'\nkind = 'magic'\n", encoding="utf-8")
    with pytest.raises(EngineConfigError):
        load_registry(path)


def test_available_filters_missing_and_disabled_engines(tmp_path: Path) -> None:
    registry = EngineRegistry()
    installed = EngineSpec(id="installed", name="Installed", command=sys.executable)
    disabled = EngineSpec(id="disabled", name="Disabled", command=sys.executable, enabled=False)
    missing = EngineSpec(id="missing", name="Missing", command="/nonexistent/engine")
    for spec in (installed, disabled, missing):
        registry = registry.with_spec(spec)
    assert [spec.id for spec in registry.available()] == ["installed"]
    assert registry.resolve_all()["missing"] is None
