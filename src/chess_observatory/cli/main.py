"""``chess-obs`` entry point.

Commands are thin: parse, load configuration, call one subsystem, render. All
real work lives in the package so the GUI, the CLI and plugins share it.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from chess_observatory import __version__
from chess_observatory.cli.doctor import render as render_doctor
from chess_observatory.config import (
    config_to_dict,
    load_config,
    parse_override,
    to_toml,
)
from chess_observatory.core.fen import STARTING_FEN, parse_fen
from chess_observatory.core.make import Board
from chess_observatory.core.moves import move_to_uci
from chess_observatory.errors import ChessObservatoryError, CLIError
from chess_observatory.health import run_checks
from chess_observatory.logging import configure_logging, get_logger
from chess_observatory.paths import config_file
from chess_observatory.search.engine import iterative_search, resolve_context
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import ParamRegistry, parse_param_value
from chess_observatory.search.presets import context_for
from chess_observatory.serialization import dumps


def build_parser() -> argparse.ArgumentParser:
    """The complete CLI surface for this phase."""
    parser = argparse.ArgumentParser(
        prog="chess-obs",
        description="A computational chess research workstation.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        help="Use this configuration file instead of the default.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    doctor = subparsers.add_parser("doctor", help="diagnose the environment")
    doctor.add_argument("--json", action="store_true", help="print the report as JSON")

    ui = subparsers.add_parser("ui", help="open the workspace")
    ui.add_argument(
        "--smoke",
        action="store_true",
        help="open the window, process one event cycle, and exit (for CI).",
    )
    ui.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="override one configuration value (repeatable).",
    )

    config = subparsers.add_parser("config", help="inspect configuration")
    config_sub = config.add_subparsers(dest="config_command", required=True, metavar="ACTION")

    show = config_sub.add_parser("show", help="print the effective configuration")
    show.add_argument("--json", action="store_true", help="print JSON including value sources")
    show.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="override one configuration value (repeatable).",
    )
    config_sub.add_parser("path", help="print the configuration file path")

    search = subparsers.add_parser("search", help="search a position with the own engine")
    search.add_argument("--fen", default="startpos", help="FEN to search, or 'startpos'.")
    search.add_argument(
        "--preset", choices=["fast", "balanced", "deep", "proof", "analysis", "experiment"]
    )
    search.add_argument("--depth", type=int, default=0, help="depth limit")
    search.add_argument("--movetime", type=float, default=0.0, help="movetime in milliseconds")
    search.add_argument("--nodes", type=int, default=0, help="node limit")
    search.add_argument("--multipv", type=int, default=0, help="number of principal variations")
    search.add_argument(
        "--param",
        dest="params",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="override one engine parameter (repeatable).",
    )
    search.add_argument("--json", action="store_true", help="print the result as JSON")

    subparsers.add_parser("uci", help="run the own engine as a UCI server")
    subparsers.add_parser("version", help="print the version")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "doctor":
            return _command_doctor(as_json=bool(args.json))
        if args.command == "ui":
            return _command_ui(
                path=_config_path(args),
                overrides=_parse_overrides(list(args.overrides)),
                smoke=bool(args.smoke),
            )
        if args.command == "config":
            return _command_config(args, path=_config_path(args))
        if args.command == "search":
            return _command_search(args)
        if args.command == "uci":
            return _command_uci()
        if args.command == "version":
            print(f"chess-obs {__version__}")
            return 0
        raise CLIError(f"Unknown command {args.command!r}.")
    except ChessObservatoryError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Canceled.", file=sys.stderr)
        return 130


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def _command_search(args: argparse.Namespace) -> int:
    fen = STARTING_FEN if args.fen == "startpos" else str(args.fen)
    board = Board(parse_fen(fen))
    registry = ParamRegistry()
    for item in args.params:
        name, separator, raw = item.partition("=")
        if not separator or not name:
            raise CLIError(f"Expected NAME=VALUE for --param, got {item!r}.")
        try:
            param = registry.get_param(name)
            registry = registry.with_values({name: parse_param_value(param, raw)})
        except (KeyError, ValueError) as exc:
            raise CLIError(f"Invalid --param {item!r}: {exc}") from exc

    if args.preset:
        context = context_for(args.preset, evaluate=material_evaluate, params=registry)
    else:
        limits = SearchLimits(
            movetime_ms=float(args.movetime),
            depth=int(args.depth),
            nodes=int(args.nodes),
            soft_hard_ratio=float(registry["search.soft_hard_ratio"].default),
            move_overhead_ms=float(registry["search.move_overhead_ms"].default),
        )
        context = resolve_context(
            limits=limits,
            params=registry,
            evaluate=material_evaluate,
        )

    if args.depth or args.movetime or args.nodes or args.multipv:
        limits = replace(
            context.limits,
            depth=int(args.depth) or context.limits.depth,
            movetime_ms=float(args.movetime) or context.limits.movetime_ms,
            nodes=int(args.nodes) or context.limits.nodes,
        )
        context = replace(
            context,
            limits=limits,
            max_depth=int(args.depth) or context.max_depth,
            multipv=int(args.multipv) or context.multipv,
        )

    result = iterative_search(board, context, effort=args.preset or "custom")
    if args.json:
        print(dumps(result))
        return 0
    pv = " ".join(move_to_uci(move) for move in result.pv)
    print(
        f"score {result.score:.0f} depth {result.depth} seldepth {result.seldepth} "
        f"nodes {result.nodes} nps {result.nps:.0f} time {result.elapsed_ms:.0f}ms"
    )
    print(f"pv {pv}")
    for line in result.lines:
        line_pv = " ".join(move_to_uci(move) for move in line.pv)
        print(f"multipv {line.rank} score {line.score:.0f} pv {line_pv}")
    return 0


def _command_uci() -> int:
    from chess_observatory.uci.server import main as uci_main

    return uci_main()


def _command_doctor(*, as_json: bool) -> int:
    report = run_checks()
    if as_json:
        print(dumps(report.to_dict()))
    else:
        print(render_doctor(report))
    return report.exit_code


def _command_ui(*, path: Path | None, overrides: dict[str, str], smoke: bool) -> int:
    loaded = load_config(path, cli_overrides=overrides)
    setup = configure_logging(loaded.config.app.log_level)
    logger = get_logger("cli.ui")
    logger.info(
        "opening workspace version=%s theme=%s log=%s",
        __version__,
        loaded.config.ui.theme,
        setup.log_file,
    )
    try:
        from chess_observatory.ui.launch import run as run_ui
    except ImportError as exc:
        raise CLIError(
            "The graphical interface is unavailable.",
            hint="Run 'uv sync' to install PySide6, then try again.",
            context={"error": str(exc)},
        ) from exc

    if smoke:
        run_ui(loaded.config, smoke=True)
        print("UI smoke test: ok")
        return 0
    return run_ui(loaded.config)


def _command_config(args: argparse.Namespace, *, path: Path | None) -> int:
    action = args.config_command
    if action == "path":
        print(path if path is not None else config_file())
        return 0

    loaded = load_config(path, cli_overrides=_parse_overrides(list(args.overrides)))
    if bool(args.json):
        print(
            dumps(
                {
                    "path": loaded.path,
                    "config": config_to_dict(loaded.config),
                    "sources": dict(loaded.sources),
                }
            )
        )
        return 0

    overridden = [key for key, source in sorted(loaded.sources.items()) if source != "default"]
    print("# Chess Observatory configuration")
    print(f"# file: {loaded.path}{'' if loaded.path.exists() else ' (missing; defaults in use)'}")
    print(f"# overrides: {', '.join(overridden) if overridden else 'none (defaults)'}")
    print()
    print(to_toml(loaded.config), end="")
    return 0


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _config_path(args: argparse.Namespace) -> Path | None:
    if args.config:
        return Path(args.config).expanduser()
    from_env = os.environ.get("CHESS_OBS_CONFIG")
    if from_env:
        return Path(from_env).expanduser()
    return None


def _parse_overrides(raw: list[str]) -> dict[str, str]:
    return dict(parse_override(item) for item in raw)


if __name__ == "__main__":
    raise SystemExit(main())
