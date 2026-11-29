"""Minimal UCI server exposing the own engine (Phase 2, step 12).

The server is deliberately synchronous per command but runs ``go`` on a worker
thread so ``stop`` and ``quit`` can cancel a search. Options are generated from
the same parameter registry as the CLI, settings metadata and docs.
"""

from __future__ import annotations

import sys
import threading
from dataclasses import replace
from typing import TextIO

from chess_observatory.core.fen import STARTING_FEN, parse_fen
from chess_observatory.core.make import Board
from chess_observatory.core.movegen import legal_move_from_uci
from chess_observatory.core.moves import move_to_uci
from chess_observatory.search.engine import (
    MATE_SCORE,
    MATE_THRESHOLD,
    SearchMode,
    SearchResult,
    iterative_search,
    resolve_context,
)
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import (
    Param,
    ParamRegistry,
    ParamType,
    parse_param_value,
)

ALIASES = {
    "hash": "search.hash_mb",
    "threads": "search.threads",
    "multipv": "search.multipv",
}


def _format_default(param: Param) -> str:
    """Render a parameter default the way UCI expects it."""
    if param.type is ParamType.BOOL:
        return "true" if param.default else "false"
    number = float(param.default)
    return str(int(number)) if number.is_integer() else str(number)


def _option_line(param: Param) -> str:
    """Render one ``option name ...`` line for the ``uci`` handshake."""
    if param.type is ParamType.BOOL:
        kind = "check"
        extra = ""
    elif param.type is ParamType.INT:
        kind = "spin"
        extra = ""
        if param.min is not None:
            extra += f" min {int(param.min)}"
        if param.max is not None:
            extra += f" max {int(param.max)}"
    else:
        kind = "string"
        extra = ""
    return f"option name {param.name} type {kind} default {_format_default(param)}{extra}"


def _score_text(score: float) -> str:
    """Format an internal score as UCI ``cp`` or ``mate`` text."""
    if abs(score) >= MATE_THRESHOLD:
        plies = int(MATE_SCORE - abs(score))
        mate = plies if score > 0 else -plies
        return f"mate {mate}"
    return f"cp {round(score)}"


class UciEngine:
    """One UCI session."""

    def __init__(
        self, *, input_stream: TextIO | None = None, output_stream: TextIO | None = None
    ) -> None:
        """Bind the session to a pair of text streams, defaulting to stdio."""
        self._input = input_stream or sys.stdin
        self._output = output_stream or sys.stdout
        self.params = ParamRegistry()
        self.board = Board(parse_fen(STARTING_FEN))
        self.history: list[int] = []
        self.limits = SearchLimits()
        self.cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._result: SearchResult | None = None

    # ------------------------------------------------------------------ #
    # I/O
    # ------------------------------------------------------------------ #
    def _write(self, text: str) -> None:
        """Write one protocol line and flush immediately."""
        print(text, file=self._output, flush=True)

    def _info(self, text: str) -> None:
        """Write a human-readable ``info string`` line."""
        self._write(f"info string {text}")

    def wait(self) -> None:
        """Wait for the current search thread to finish."""
        if self._thread is not None:
            self._thread.join()

    @property
    def result(self) -> SearchResult | None:
        """The last completed search result."""
        return self._result

    # ------------------------------------------------------------------ #
    # Commands
    # ------------------------------------------------------------------ #
    def handle(self, line: str) -> bool:
        """Handle one command line; return ``False`` to stop the loop."""
        command = line.strip()
        if not command:
            return True
        head, _, rest = command.partition(" ")
        if head == "uci":
            self._write("id name ChessObservatory Own Engine")
            self._write("id author Chess Observatory")
            for param in self.params.sorted_params():
                self._write(_option_line(param))
            self._write("uciok")
        elif head == "isready":
            self._write("readyok")
        elif head == "setoption":
            self._setoption(rest)
        elif head == "ucinewgame":
            self.board = Board(parse_fen(STARTING_FEN))
            self.history.clear()
        elif head == "position":
            self._position(rest)
        elif head == "go":
            self._go(rest)
        elif head == "stop":
            self.cancel.set()
            self.wait()
        elif head == "quit":
            self.cancel.set()
            self.wait()
            return False
        elif head == "d":
            self._info(str(self.board.to_position()))
        else:
            self._info(f"unknown command {head!r}")
        return True

    def _setoption(self, rest: str) -> None:
        """Apply a ``setoption name ... value ...`` command to the registry."""
        tokens = rest.split()
        if "name" not in tokens or "value" not in tokens:
            return
        name_start = tokens.index("name") + 1
        value_start = tokens.index("value")
        if name_start >= value_start:
            return
        name = " ".join(tokens[name_start:value_start])
        value_text = " ".join(tokens[value_start + 1 :])
        key = ALIASES.get(name.lower(), name)
        param = self.params.get(key)
        if param is None:
            self._info(f"unknown option {name!r}")
            return
        try:
            value = parse_param_value(param, value_text)
            self.params = self.params.with_values({key: value})
        except (ValueError, KeyError) as exc:
            self._info(f"invalid value for {name!r}: {exc}")

    def _position(self, rest: str) -> None:
        """Apply a ``position startpos|fen ... [moves ...]`` command."""
        tokens = rest.split()
        if not tokens:
            return
        history_keys: list[int] = []
        if tokens[0] == "startpos":
            position = parse_fen(STARTING_FEN)
            index = 1
        elif tokens[0] == "fen":
            try:
                moves_index = tokens.index("moves")
            except ValueError:
                moves_index = len(tokens)
            fen = " ".join(tokens[1:moves_index])
            position = parse_fen(fen)
            index = moves_index
        else:
            return
        board = Board(position)
        if index < len(tokens) and tokens[index] == "moves":
            for text in tokens[index + 1 :]:
                try:
                    move = legal_move_from_uci(board, text)
                except Exception as exc:
                    self._info(f"illegal move {text!r}: {exc}")
                    break
                history_keys.append(board.key)
                board.make(move)
        self.board = board
        self.history = history_keys

    def _go(self, rest: str) -> None:
        """Cancel any running search and start a new one on a worker thread."""
        if self._thread is not None and self._thread.is_alive():
            self.cancel.set()
            self.wait()
        self.cancel = threading.Event()
        self.limits = self._parse_go(rest)
        mode = SearchMode.TIME_BEST if self.limits.time_dependent else SearchMode.NODE_DETERMINISTIC
        if self.limits.infinite:
            mode = SearchMode.TIME_BEST
        self._thread = threading.Thread(
            target=self._run_search,
            args=(mode,),
            name="chess-obs-uci-search",
            daemon=True,
        )
        self._thread.start()

    def _parse_go(self, rest: str) -> SearchLimits:
        """Translate UCI ``go`` arguments into :class:`SearchLimits`."""
        values: dict[str, float] = {}
        flags = {"infinite": False, "ponder": False}
        tokens = rest.split()
        index = 0
        while index < len(tokens):
            token = tokens[index]
            if token in {"infinite", "ponder"}:
                flags[token] = True
                index += 1
                continue
            if index + 1 < len(tokens):
                try:
                    values[token] = float(tokens[index + 1])
                    index += 2
                    continue
                except ValueError:
                    pass
            index += 1
        return SearchLimits(
            movetime_ms=values.get("movetime", 0.0),
            wtime_ms=values.get("wtime", 0.0),
            btime_ms=values.get("btime", 0.0),
            winc_ms=values.get("winc", 0.0),
            binc_ms=values.get("binc", 0.0),
            depth=int(values.get("depth", 0.0)),
            nodes=int(values.get("nodes", 0.0)),
            mate=int(values.get("mate", 0.0)),
            infinite=flags["infinite"],
            soft_hard_ratio=float(self.params["search.soft_hard_ratio"].default),
            move_overhead_ms=float(self.params["search.move_overhead_ms"].default),
        )

    def _run_search(self, mode: SearchMode) -> None:
        """Run the search for the current position and emit ``info``/``bestmove``."""
        context = resolve_context(
            limits=self.limits,
            params=self.params,
            evaluate=material_evaluate,
            max_depth=self.limits.effective_depth(int(self.params["search.max_depth"].default)),
            mode=mode,
            history_keys=tuple(self.history),
        )
        context = replace(context, cancel=self.cancel)
        try:
            result = iterative_search(self.board, context, effort="uci")
        except Exception as exc:
            self._info(f"search failed: {exc}")
            self._write("bestmove 0000")
            return
        self._result = result
        for line in result.lines:
            pv = " ".join(move_to_uci(move) for move in line.pv)
            self._write(
                f"info depth {result.depth} seldepth {result.seldepth} "
                f"multipv {line.rank} score {_score_text(line.score)} "
                f"nodes {result.nodes} nps {int(result.nps)} time {int(result.elapsed_ms)} pv {pv}"
            )
        best = move_to_uci(result.pv[0]) if result.pv else "0000"
        self._write(f"bestmove {best}")

    def run(self) -> int:
        """Read commands until ``quit`` or EOF."""
        for line in self._input:
            try:
                if not self.handle(line):
                    break
            except Exception as exc:
                self._info(f"error: {exc}")
        self.cancel.set()
        self.wait()
        return 0


def main() -> int:
    """Entry point for ``chess-obs uci``."""
    return UciEngine().run()
