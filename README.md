# Chess Observatory

Go ahead, be a chess nerd.

A computational chess research workstation: an instrument for *why* a position
works, not just who is winning.

## Quick start

```bash
./setup.sh            # diagnose, install, verify, and print the launch command
./setup.sh --check    # diagnose only; change nothing
./setup.sh --run      # set up, then start the local server
```

The bootstrap targets Linux, Python 3.14+, [uv](https://docs.astral.sh/uv/),
Node.js 22 LTS and npm. It never uses `sudo`; missing system requirements are
reported with the exact package-manager command.

When it finishes, start the workspace with:

```bash
uv run chess-obs serve
```

Then open <http://127.0.0.1:8765> in a current Chromium or Firefox. The backend
runs locally, binds to `127.0.0.1`, and serves the React workspace; it is not a
hosted service.

See `planning_docs/` for the implementation plan and design decisions.
