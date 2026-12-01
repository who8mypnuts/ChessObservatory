"""Async UCI subprocess client (Phase 3, step 2).

One client owns one engine process. It performs the handshake, records the
advertised options, maps logical settings through :class:`EngineSpec`, runs
searches under strict timeouts, and escalates ``SIGTERM`` → ``SIGKILL`` when an
engine refuses to stop. Output is decoded with ``errors="replace"`` so a stray
non-UTF-8 byte cannot kill an analysis run.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self, TextIO

from chess_observatory.errors import (
    EngineCrashError,
    EngineProtocolError,
    EngineTimeoutError,
)
from chess_observatory.search.limits import SearchLimits
from chess_observatory.uci.protocol import (
    BestMove,
    EngineId,
    Info,
    OptionSpec,
    ReadyOk,
    UciOk,
    Unknown,
    format_go,
    format_position,
    parse_line,
)
from chess_observatory.uci.registry import EngineSpec

DEFAULT_START_TIMEOUT = 5.0
DEFAULT_COMMAND_TIMEOUT = 30.0
DEFAULT_STOP_TIMEOUT = 2.0
DEFAULT_KILL_TIMEOUT = 1.0
STDERR_TAIL = 40


@dataclass(frozen=True, slots=True)
class EngineCapabilities:
    """What an engine advertised during the handshake."""

    name: str | None = None
    author: str | None = None
    options: Mapping[str, OptionSpec] = field(default_factory=dict)

    def supports(self, option: str) -> bool:
        """Whether the engine advertises ``option``."""
        return option in self.options


@dataclass(frozen=True, slots=True)
class EngineResult:
    """The normalised result of one search."""

    bestmove: BestMove | None
    info: tuple[Info, ...]
    elapsed_ms: float
    capabilities: EngineCapabilities
    stderr: tuple[str, ...] = ()

    @property
    def best_move(self) -> str | None:
        """The best move, or ``None`` for ``bestmove 0000``."""
        if self.bestmove is None or self.bestmove.move == "0000":
            return None
        return self.bestmove.move

    @property
    def last_info(self) -> Info | None:
        """The final ``info`` line, which usually carries the deepest PV."""
        return self.info[-1] if self.info else None


class UciClient:
    """A single engine process driven through the UCI protocol."""

    def __init__(
        self,
        spec: EngineSpec,
        *,
        start_timeout: float = DEFAULT_START_TIMEOUT,
        command_timeout: float = DEFAULT_COMMAND_TIMEOUT,
        stop_timeout: float = DEFAULT_STOP_TIMEOUT,
        kill_timeout: float = DEFAULT_KILL_TIMEOUT,
        cwd: Path | None = None,
        on_info: Callable[[Info], None] | None = None,
    ) -> None:
        self.spec = spec
        self.start_timeout = start_timeout
        self.command_timeout = command_timeout
        self.stop_timeout = stop_timeout
        self.kill_timeout = kill_timeout
        self._cwd = cwd
        self._on_info = on_info
        self._process: asyncio.subprocess.Process | None = None
        self._stdout_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._uciok = asyncio.Event()
        self._readyok = asyncio.Event()
        self._bestmove = asyncio.Event()
        self._exited = asyncio.Event()
        self._lock = asyncio.Lock()
        self._last_bestmove: BestMove | None = None
        self._infos: list[Info] = []
        self._id_name: str | None = None
        self._id_author: str | None = None
        self._options: dict[str, OptionSpec] = {}
        self._stderr: deque[str] = deque(maxlen=STDERR_TAIL)
        self._unknown: deque[str] = deque(maxlen=STDERR_TAIL)
        self._restarts = 0
        self._started = False
        self._searching = False

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    @property
    def started(self) -> bool:
        """Whether the process is running and the handshake completed."""
        return self._started and self._process is not None and self._process.returncode is None

    @property
    def restarts(self) -> int:
        """How many times the client has restarted the process."""
        return self._restarts

    @property
    def capabilities(self) -> EngineCapabilities:
        """The handshake snapshot, including every advertised option."""
        return EngineCapabilities(
            name=self._id_name,
            author=self._id_author,
            options=dict(self._options),
        )

    async def start(self) -> EngineCapabilities:
        """Launch the process and complete ``uci``/``isready``."""
        if self.started:
            return self.capabilities
        argv = self.spec.launch_argv()
        path = Path(argv[0])
        cwd = self._cwd or path.parent
        self._exited.clear()
        self._process = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd),
        )
        self._stdout_task = asyncio.create_task(self._read_stdout())
        self._stderr_task = asyncio.create_task(self._read_stderr())
        try:
            await self._handshake()
        except Exception:
            await self.close()
            raise
        self._started = True
        return self.capabilities

    async def _handshake(self) -> None:
        self._uciok.clear()
        self._readyok.clear()
        self._id_name = None
        self._id_author = None
        self._options.clear()
        await self._send("uci")
        await self._wait_for(self._uciok, self.start_timeout, "uciok")
        await self._send("isready")
        await self._wait_for(self._readyok, self.start_timeout, "readyok")

    async def restart(self) -> EngineCapabilities:
        """Close and relaunch the process; the next command uses the new one."""
        await self.close()
        self._restarts += 1
        return await self.start()

    async def close(self) -> None:
        """Stop the process with quit → terminate → kill escalation."""
        process = self._process
        if process is None:
            return
        if process.returncode is None:
            try:
                await self._send("quit")
                await asyncio.wait_for(process.wait(), timeout=self.kill_timeout)
            except TimeoutError, EngineCrashError:
                process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), timeout=self.kill_timeout)
                except TimeoutError:
                    process.kill()
                    await process.wait()
        for task in (self._stdout_task, self._stderr_task):
            if task is not None:
                task.cancel()
        await asyncio.gather(
            *(task for task in (self._stdout_task, self._stderr_task) if task is not None),
            return_exceptions=True,
        )
        if process.stdin is not None:
            process.stdin.close()
        self._process = None
        self._stdout_task = None
        self._stderr_task = None
        self._started = False

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    # ------------------------------------------------------------------ #
    # Commands
    # ------------------------------------------------------------------ #
    async def set_option(self, name: str, value: str | int | float | bool) -> None:
        """Send one ``setoption``, refusing options the engine never advertised."""
        if name not in self._options:
            raise EngineProtocolError(
                f"Engine {self.spec.id!r} does not advertise option {name!r}.",
                hint="Check the engine's uci option list or its option_map.",
                context={"engine": self.spec.id, "option": name},
            )
        await self._send(f"setoption name {name} value {self._format_value(value)}")

    async def configure(
        self,
        *,
        threads: int | None = None,
        hash_mb: int | None = None,
        multipv: int | None = None,
        syzygy_path: str | None = None,
        strict: bool = False,
    ) -> tuple[str, ...]:
        """Map logical settings to the engine's real option names.

        Missing options are skipped unless ``strict`` is set, because engines
        legitimately differ. Returns the option names that were applied.
        """
        requested: list[tuple[str, str | int]] = []
        if threads is not None:
            capped = threads
            if self.spec.quirks.max_threads is not None:
                capped = min(capped, self.spec.quirks.max_threads)
            requested.append(("threads", capped))
        if hash_mb is not None:
            requested.append(("hash_mb", hash_mb))
        if multipv is not None and not self.spec.quirks.no_multipv:
            requested.append(("multipv", multipv))
        if syzygy_path is not None:
            requested.append(("syzygy_path", syzygy_path))

        applied: list[str] = []
        for logical, value in requested:
            option = self.spec.option_for(logical)
            if option is None:
                if strict:
                    raise EngineProtocolError(
                        f"Engine {self.spec.id!r} has no mapping for {logical!r}.",
                        hint="Add it to option_map in engines.toml.",
                    )
                continue
            if option not in self._options:
                if strict:
                    raise EngineProtocolError(
                        f"Engine {self.spec.id!r} does not advertise {option!r}.",
                        hint="Remove the mapping or upgrade the engine.",
                    )
                continue
            await self.set_option(option, value)
            applied.append(option)
        return tuple(applied)

    async def new_game(self) -> None:
        """Reset the engine between games, respecting the ``no_uci_new_game`` quirk."""
        if not self.spec.quirks.no_uci_new_game:
            await self._send("ucinewgame")
        self._readyok.clear()
        await self._send("isready")
        await self._wait_for(self._readyok, self.command_timeout, "readyok")

    async def analyse(
        self,
        fen: str | None,
        limits: SearchLimits,
        *,
        moves: Sequence[str] = (),
        multipv: int | None = None,
    ) -> EngineResult:
        """Run one search and return its normalised result."""
        async with self._lock:
            if not self.started:
                await self.start()
            if (
                multipv is not None
                and multipv > 1
                and not self.spec.quirks.no_multipv
                and self.capabilities.supports("MultiPV")
            ):
                await self.set_option("MultiPV", multipv)
            self._infos.clear()
            self._last_bestmove = None
            self._bestmove.clear()
            await self._send(format_position(fen, moves))
            started = time.monotonic()
            self._searching = True
            await self._send(format_go(limits))
            try:
                await self._wait_for(self._bestmove, self._timeout_for(limits), "bestmove")
            except EngineTimeoutError:
                await self._abort_search()
                raise
            finally:
                self._searching = False
            elapsed = (time.monotonic() - started) * 1000.0
            return EngineResult(
                bestmove=self._last_bestmove,
                info=tuple(self._infos),
                elapsed_ms=elapsed,
                capabilities=self.capabilities,
                stderr=tuple(self._stderr),
            )

    async def stop(self) -> None:
        """Ask a running search to stop and wait for its ``bestmove``."""
        if not self.started or not self._searching:
            return
        await self._send("stop")
        timeout = self.stop_timeout * 2.0 if self.spec.quirks.slow_stop else self.stop_timeout
        await self._wait_for(self._bestmove, timeout, "bestmove")
        if self.spec.quirks.needs_isready_after_stop:
            self._readyok.clear()
            await self._send("isready")
            await self._wait_for(self._readyok, self.stop_timeout, "readyok")

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _timeout_for(self, limits: SearchLimits) -> float | None:
        if limits.infinite:
            return None
        if limits.movetime_ms > 0.0:
            return limits.movetime_ms / 1000.0 + self.command_timeout
        if limits.wtime_ms > 0.0 or limits.btime_ms > 0.0:
            budget = max(limits.wtime_ms, limits.btime_ms) / 1000.0
            return budget + self.command_timeout
        return self.command_timeout

    async def _abort_search(self) -> None:
        try:
            await self._send("stop")
            await self._wait_for(self._bestmove, self.stop_timeout, "bestmove")
        except EngineCrashError, EngineTimeoutError, EngineProtocolError:
            await self.close()

    def _format_value(self, value: str | int | float | bool) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, str) and self.spec.quirks.quoting:
            return f'"{value}"'
        return str(value)

    async def _send(self, line: str) -> None:
        process = self._process
        if process is None or process.stdin is None or process.returncode is not None:
            raise EngineCrashError(
                f"Engine {self.spec.id!r} is not running.",
                context={"engine": self.spec.id},
            )
        try:
            process.stdin.write((line + "\n").encode("utf-8"))
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError) as exc:
            raise EngineCrashError(
                f"Engine {self.spec.id!r} closed its input.",
                context={"engine": self.spec.id, "command": line},
            ) from exc

    async def _wait_for(
        self,
        event: asyncio.Event,
        timeout: float | None,
        what: str,
    ) -> None:
        event_task = asyncio.create_task(event.wait())
        exit_task = asyncio.create_task(self._exited.wait())
        done, pending = await asyncio.wait(
            {event_task, exit_task},
            timeout=timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        if event_task in done and event.is_set():
            return
        if exit_task in done:
            raise EngineCrashError(
                f"Engine {self.spec.id!r} exited before {what}.",
                hint="Check the engine log and stderr tail.",
                context={"engine": self.spec.id, "stderr": "\n".join(self._stderr)},
            )
        raise EngineTimeoutError(
            f"Engine {self.spec.id!r} did not send {what} within {timeout}s.",
            hint="Raise the timeout or check whether the engine is hung.",
            context={"engine": self.spec.id, "stderr": "\n".join(self._stderr)},
        )

    async def _read_stdout(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        try:
            while True:
                raw = await process.stdout.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                message = parse_line(line)
                if message is None:
                    continue
                self._dispatch(message)
        finally:
            self._exited.set()

    def _dispatch(self, message: object) -> None:
        if isinstance(message, Info):
            self._infos.append(message)
            if self._on_info is not None:
                self._on_info(message)
        elif isinstance(message, BestMove):
            self._last_bestmove = message
            self._bestmove.set()
        elif isinstance(message, UciOk):
            self._uciok.set()
        elif isinstance(message, ReadyOk):
            self._readyok.set()
        elif isinstance(message, EngineId):
            if message.name is not None:
                self._id_name = message.name
            if message.author is not None:
                self._id_author = message.author
        elif isinstance(message, OptionSpec):
            self._options[message.name] = message
        elif isinstance(message, Unknown):
            self._unknown.append(message.raw)

    async def _read_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        while True:
            raw = await process.stderr.readline()
            if not raw:
                break
            self._stderr.append(raw.decode("utf-8", errors="replace").rstrip())


def describe_process(process: asyncio.subprocess.Process) -> str:
    """Diagnostic string for logs and error contexts."""
    return f"pid={process.pid} returncode={process.returncode}"


def write_lines(stream: TextIO, lines: Sequence[str]) -> None:
    """Write protocol lines to a text stream, flushing after each one."""
    for line in lines:
        print(line, file=stream, flush=True)
