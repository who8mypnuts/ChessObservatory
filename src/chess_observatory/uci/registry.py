"""Engine registry: built-in specs, user TOML overrides and discovery (Phase 3, step 3).

Adding an engine means adding a ``[engines.<id>]`` table to
``$XDG_CONFIG_HOME/chess-observatory/engines.toml``. The registry is data, not
code: the UI picker, CLI, consensus runs and tournaments all read it. Binaries
are never bundled; a spec either names an executable on ``PATH`` or an absolute
path supplied by the user.
"""

from __future__ import annotations

import re
import shutil
import tomllib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, fields
from enum import StrEnum
from pathlib import Path
from typing import Any

from chess_observatory.errors import EngineConfigError, EngineNotFoundError
from chess_observatory.paths import config_dir
from chess_observatory.uci.quirks import Quirks

ENGINES_FILE_NAME = "engines.toml"
LOGICAL_OPTIONS = ("threads", "hash_mb", "multipv", "syzygy_path", "ponder")

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_FORBIDDEN_COMMAND_CHARS = set(";|&$><`\n\r")


class EngineKind(StrEnum):
    """Whether the engine is classical or neural."""

    CLASSICAL = "classical"
    NEURAL = "neural"


@dataclass(frozen=True, slots=True)
class EngineSpec:
    """Everything the adapter needs to launch, configure and label one engine."""

    id: str
    name: str
    command: str
    kind: EngineKind = EngineKind.CLASSICAL
    license: str = ""
    homepage: str = ""
    source: str = ""
    needs_gpu: bool = False
    weights_license: str | None = None
    option_map: Mapping[str, str] = field(default_factory=dict)
    quirks: Quirks = field(default_factory=Quirks)
    args: tuple[str, ...] = ()
    download_url: str | None = None
    sha256: str | None = None
    notes: str = ""
    enabled: bool = True

    def validate(self) -> None:
        """Raise :class:`EngineConfigError` when the spec cannot be launched safely."""
        if not _ID_RE.match(self.id):
            raise EngineConfigError(
                f"Invalid engine id {self.id!r}.",
                hint="Use lowercase letters, digits, '-' or '_', starting with a letter or digit.",
            )
        if not self.name.strip():
            raise EngineConfigError(f"Engine {self.id!r} needs a name.")
        if not self.command.strip():
            raise EngineConfigError(
                f"Engine {self.id!r} needs a command.",
                hint="Use a bare executable name found on PATH or an absolute path.",
            )
        if any(char in _FORBIDDEN_COMMAND_CHARS for char in self.command):
            raise EngineConfigError(
                f"Engine {self.id!r} command contains shell metacharacters.",
                hint="Commands are executed without a shell; pass arguments via 'args'.",
            )
        if self.kind is EngineKind.NEURAL and not self.weights_license:
            raise EngineConfigError(
                f"Neural engine {self.id!r} must declare weights_license.",
                hint="State the network weights' license so the UI can show it.",
            )
        if self.sha256 is not None and not _SHA256_RE.match(self.sha256):
            raise EngineConfigError(
                f"Engine {self.id!r} sha256 must be 64 lowercase hex characters."
            )
        if self.download_url is not None and not self.download_url.startswith(
            ("https://", "http://")
        ):
            raise EngineConfigError(f"Engine {self.id!r} download_url must be an http(s) URL.")
        for logical, option in self.option_map.items():
            if not logical or not option:
                raise EngineConfigError(f"Engine {self.id!r} has an empty option_map entry.")

    def resolve(self) -> Path | None:
        """Return the executable path, or ``None`` when it is not installed."""
        candidate = Path(self.command).expanduser()
        if candidate.is_absolute():
            return candidate if candidate.is_file() else None
        found = shutil.which(self.command)
        return Path(found) if found is not None else None

    def require_path(self) -> Path:
        """Return the executable path or raise :class:`EngineNotFoundError`."""
        path = self.resolve()
        if path is None:
            raise EngineNotFoundError(
                f"Engine {self.id!r} is not installed ({self.command!r}).",
                hint=f"Install it, put it on PATH, or set [engines.{self.id}] command in {ENGINES_FILE_NAME}.",
                context={"engine": self.id, "command": self.command},
            )
        return path

    def launch_argv(self) -> tuple[str, ...]:
        """The exact argv used to start the process, without a shell."""
        return (str(self.require_path()), *self.args)

    def option_for(self, logical: str) -> str | None:
        """The engine's real option name for a logical setting, if mapped."""
        return self.option_map.get(logical)

    @classmethod
    def from_mapping(
        cls,
        engine_id: str,
        data: Mapping[str, Any],
        *,
        base: EngineSpec | None = None,
    ) -> EngineSpec:
        """Build a validated spec from a TOML table, optionally over a built-in."""
        allowed = {item.name for item in fields(cls)}
        unknown = set(data) - allowed
        if unknown:
            raise EngineConfigError(
                f"Engine {engine_id!r} has unknown key(s): {', '.join(sorted(unknown))}.",
                hint="Allowed keys: " + ", ".join(sorted(allowed)) + ".",
            )
        payload: dict[str, Any] = dict(data)
        if "kind" in payload:
            try:
                payload["kind"] = EngineKind(str(payload["kind"]))
            except ValueError:
                raise EngineConfigError(
                    f"Engine {engine_id!r} kind must be 'classical' or 'neural'."
                ) from None
        if "quirks" in payload:
            quirks = payload["quirks"]
            if not isinstance(quirks, Mapping):
                raise EngineConfigError(f"Engine {engine_id!r} quirks must be a table.")
            payload["quirks"] = (base.quirks if base else Quirks()).merged(quirks)
        if "args" in payload:
            args = payload["args"]
            if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
                raise EngineConfigError(f"Engine {engine_id!r} args must be a list of strings.")
            payload["args"] = tuple(args)
        if "option_map" in payload:
            option_map = payload["option_map"]
            if not isinstance(option_map, Mapping) or not all(
                isinstance(key, str) and isinstance(value, str) for key, value in option_map.items()
            ):
                raise EngineConfigError(
                    f"Engine {engine_id!r} option_map must map strings to strings."
                )
            merged = dict(base.option_map) if base else {}
            merged.update(option_map)
            payload["option_map"] = merged
        if base is not None:
            payload = {**{item.name: getattr(base, item.name) for item in fields(cls)}, **payload}
        payload["id"] = engine_id
        try:
            spec = cls(**payload)
        except TypeError as exc:
            raise EngineConfigError(f"Invalid engine {engine_id!r}: {exc}") from exc
        spec.validate()
        return spec


class EngineRegistry:
    """An immutable collection of engine specs keyed by stable id."""

    __slots__ = ("_specs",)

    def __init__(self, specs: Mapping[str, EngineSpec] | None = None) -> None:
        if specs is None:
            self._specs: dict[str, EngineSpec] = {spec.id: spec for spec in BUILT_IN_ENGINES}
        else:
            self._specs = dict(specs)

    def __contains__(self, engine_id: object) -> bool:
        return isinstance(engine_id, str) and engine_id in self._specs

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self._specs))

    def __len__(self) -> int:
        return len(self._specs)

    def __getitem__(self, engine_id: str) -> EngineSpec:
        return self._specs[engine_id]

    def get(self, engine_id: str, default: EngineSpec | None = None) -> EngineSpec | None:
        """Return the spec for ``engine_id``, or ``default``."""
        return self._specs.get(engine_id, default)

    def sorted_specs(self) -> list[EngineSpec]:
        """Specs in stable id order."""
        return [self._specs[engine_id] for engine_id in sorted(self._specs)]

    def with_spec(self, spec: EngineSpec) -> EngineRegistry:
        """Return a registry with ``spec`` added or replaced."""
        spec.validate()
        return EngineRegistry({**self._specs, spec.id: spec})

    def resolve_all(self) -> dict[str, Path | None]:
        """Map every engine id to its executable path, or ``None`` if absent."""
        return {spec.id: spec.resolve() for spec in self.sorted_specs()}

    def available(self) -> list[EngineSpec]:
        """Enabled specs whose executable is installed."""
        return [spec for spec in self.sorted_specs() if spec.enabled and spec.resolve() is not None]

    def to_dict(self) -> dict[str, dict[str, object]]:
        """Diagnostic view of the registry (not a TOML writer)."""
        return {
            spec.id: {
                "name": spec.name,
                "command": spec.command,
                "kind": spec.kind.value,
                "license": spec.license,
                "enabled": spec.enabled,
            }
            for spec in self.sorted_specs()
        }


def default_registry() -> EngineRegistry:
    """The built-in registry; no binary is bundled."""
    return EngineRegistry()


def load_registry(
    path: Path | None = None,
    *,
    base: EngineRegistry | None = None,
) -> EngineRegistry:
    """Load user engine overrides, merging them over the built-ins.

    A missing file is not an error: the built-in registry is fully functional.
    Unknown top-level keys and unknown engine keys are errors so a typo does not
    silently disable an engine.
    """
    registry = base or default_registry()
    target = path or config_dir() / ENGINES_FILE_NAME
    if not target.exists():
        return registry
    try:
        raw = tomllib.loads(target.read_text(encoding="utf-8"))
    except OSError as exc:
        raise EngineConfigError(
            f"Cannot read engine registry {target}: {exc.strerror or exc}.",
            hint="Check the path and its permissions.",
            context={"path": str(target)},
        ) from exc
    except tomllib.TOMLDecodeError as exc:
        raise EngineConfigError(
            f"Invalid TOML in {target}: {exc}",
            hint="Engine entries live under [engines.<id>] tables.",
            context={"path": str(target)},
        ) from exc
    unknown = set(raw) - {"engines"}
    if unknown:
        raise EngineConfigError(
            f"Unknown top-level key(s) in {target}: {', '.join(sorted(unknown))}.",
            hint="Only the [engines] table is accepted.",
        )
    engines = raw.get("engines", {})
    if not isinstance(engines, Mapping):
        raise EngineConfigError(f"'engines' in {target} must be a table.")
    for engine_id, entry in engines.items():
        if not isinstance(engine_id, str) or not isinstance(entry, Mapping):
            raise EngineConfigError(
                f"Each [engines.<id>] entry in {target} must be a table with a string id."
            )
        spec = EngineSpec.from_mapping(engine_id, entry, base=registry.get(engine_id))
        registry = registry.with_spec(spec)
    return registry


def _stockfish() -> EngineSpec:
    return EngineSpec(
        id="stockfish",
        name="Stockfish",
        command="stockfish",
        license="GPL-3.0",
        homepage="https://stockfishchess.org/",
        source="https://github.com/official-stockfish/Stockfish",
        option_map={
            "threads": "Threads",
            "hash_mb": "Hash",
            "multipv": "MultiPV",
            "syzygy_path": "SyzygyPath",
            "ponder": "Ponder",
        },
    )


BUILT_IN_ENGINES: tuple[EngineSpec, ...] = (
    _stockfish(),
    EngineSpec(
        id="berserk",
        name="Berserk",
        command="berserk",
        license="GPL-3.0",
        homepage="https://github.com/jhonnold/berserk",
        source="https://github.com/jhonnold/berserk",
        option_map={
            "threads": "Threads",
            "hash_mb": "Hash",
            "multipv": "MultiPV",
            "syzygy_path": "SyzygyPath",
        },
    ),
    EngineSpec(
        id="ethereal",
        name="Ethereal",
        command="ethereal",
        license="GPL-3.0",
        homepage="https://github.com/AndyGrant/Ethereal",
        source="https://github.com/AndyGrant/Ethereal",
        option_map={
            "threads": "Threads",
            "hash_mb": "Hash",
            "multipv": "MultiPV",
            "syzygy_path": "SyzygyPath",
        },
    ),
    EngineSpec(
        id="rubichess",
        name="RubiChess",
        command="rubichess",
        license="GPL-3.0",
        homepage="https://github.com/Matthies/RubiChess",
        source="https://github.com/Matthies/RubiChess",
        option_map={
            "threads": "Threads",
            "hash_mb": "Hash",
            "multipv": "MultiPV",
            "syzygy_path": "SyzygyPath",
        },
    ),
    EngineSpec(
        id="igel",
        name="Igel",
        command="igel",
        license="GPL-3.0",
        homepage="https://github.com/vshcherbyna/igel",
        source="https://github.com/vshcherbyna/igel",
        option_map={
            "threads": "Threads",
            "hash_mb": "Hash",
            "multipv": "MultiPV",
            "syzygy_path": "SyzygyPath",
        },
    ),
    EngineSpec(
        id="lc0",
        name="Lc0",
        command="lc0",
        kind=EngineKind.NEURAL,
        license="GPL-3.0",
        homepage="https://lczero.org/",
        source="https://github.com/LeelaChessZero/lc0",
        needs_gpu=True,
        weights_license="Network-specific; see the network card",
        option_map={
            "threads": "Threads",
            "multipv": "MultiPV",
            "syzygy_path": "SyzygyPath",
        },
        quirks=Quirks(slow_stop=True, no_wdl=True),
        notes="Neural engine; network weights are downloaded separately.",
    ),
)
