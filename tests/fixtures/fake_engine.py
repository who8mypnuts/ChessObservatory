#!/usr/bin/env python3
"""A scriptable UCI engine for adapter tests (Phase 3, step 9).

Run it as ``python fake_engine.py --variant normal``. Each variant exercises one
failure mode from plan §8.6: silence, wrong identity, missing options, slow
stops, crashes, garbage lines, huge PVs, mate scores and UTF-8 names. The script
uses only the standard library and never imports the project.
"""

from __future__ import annotations

import argparse
import sys
import time

BESTMOVE = "e2e4"
PONDER = "e7e5"

OPTIONS = [
    "option name Threads type spin default 1 min 1 max 1024",
    "option name Hash type spin default 16 min 1 max 33554432",
    "option name MultiPV type spin default 1 min 1 max 500",
    "option name SyzygyPath type string default <empty>",
    "option name UCI_ShowWDL type check default false",
    "option name Style type string default Normal",
]


def _emit(text: str = "") -> None:
    print(text, flush=True)


def _advertise(variant: str) -> None:
    name = "Fake Ünïcode Engine" if variant == "utf8" else "Fake Engine"
    if variant == "wrong-name":
        name = "Definitely Not Stockfish"
    _emit(f"id name {name}")
    _emit("id author Chess Observatory tests")
    for option in OPTIONS:
        if variant == "missing-option" and "name Hash " in option:
            continue
        if variant == "no-multipv" and "name MultiPV " in option:
            continue
        _emit(option)
    _emit("uciok")


def _info_lines(variant: str, depth: int) -> list[str]:
    lines: list[str] = []
    if variant == "garbage":
        lines.append("info this is not a real uci field")
        lines.append("definitely not a uci line")
    pv = " ".join([BESTMOVE, PONDER] * 100) if variant == "huge-pv" else f"{BESTMOVE} {PONDER}"
    for current in range(1, max(1, depth) + 1):
        score = "score mate 3" if variant == "mate" else f"score cp {current * 5}"
        wdl = "" if variant == "no-wdl" else " wdl 500 400 100"
        lines.append(
            f"info depth {current} seldepth {current + 2} multipv 1 {score}{wdl} "
            f"nodes {current * 1000} nps 500000 hashfull 10 time {current * 10} pv {pv}"
        )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--variant",
        default="normal",
        choices=[
            "normal",
            "silent",
            "wrong-name",
            "missing-option",
            "slow-stop",
            "crash",
            "garbage",
            "huge-pv",
            "mate",
            "utf8",
            "no-wdl",
            "no-multipv",
            "quoting",
            "nomove",
        ],
    )
    args = parser.parse_args(argv)
    variant = args.variant
    options: dict[str, str] = {}
    position = "position startpos"
    pending_stop = False

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        if variant == "silent":
            continue
        if line == "uci":
            _advertise(variant)
        elif line.startswith("setoption"):
            tokens = line.split()
            if "name" in tokens and "value" in tokens:
                start = tokens.index("name") + 1
                split = tokens.index("value")
                options[" ".join(tokens[start:split])] = " ".join(tokens[split + 1 :])
        elif line == "isready":
            _emit("readyok")
        elif line == "ucinewgame":
            continue
        elif line.startswith("position"):
            position = line
        elif line.startswith("go"):
            if variant == "crash":
                for info in _info_lines(variant, 2):
                    _emit(info)
                _emit("info string about to crash")
                return 3
            if "infinite" in line.split() or variant == "slow-stop":
                for info in _info_lines(variant, 3):
                    _emit(info)
                pending_stop = True
            else:
                depth = 4
                tokens = line.split()
                if "depth" in tokens:
                    index = tokens.index("depth")
                    if index + 1 < len(tokens):
                        depth = int(tokens[index + 1])
                for info in _info_lines(variant, depth):
                    _emit(info)
                _emit(f"bestmove {'0000' if variant == 'nomove' else BESTMOVE} ponder {PONDER}")
        elif line == "stop":
            if pending_stop:
                if variant == "slow-stop":
                    time.sleep(0.25)
                _emit(f"bestmove {'0000' if variant == 'nomove' else BESTMOVE} ponder {PONDER}")
                pending_stop = False
        elif line == "getoptions":
            for name, value in sorted(options.items()):
                _emit(f"info string option {name}={value}")
        elif line == "getposition":
            _emit(f"info string {position}")
        elif line == "quit":
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
