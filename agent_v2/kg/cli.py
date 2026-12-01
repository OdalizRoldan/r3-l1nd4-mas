"""Command-line entry for the v2 KG builder and validator (spec 007 M3).

Run from the repository root with an isolated interpreter (data is untrusted):

    uv run python -I agent_v2/kg/cli.py s4 ...        # S4 trace topology (aggregate)
    uv run --with tree-sitter-language-pack python -I agent_v2/kg/cli.py build ...
    uv run python -I agent_v2/kg/cli.py validate ...
    uv run python -I agent_v2/kg/cli.py load ... [--execute]

See agent_v2/kg/README.md for the full pipeline and exact arguments.
"""
from __future__ import annotations

import sys
from pathlib import Path

if __name__ == "__main__":  # `python -I` does not put the repo root on sys.path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

COMMANDS = ("s4", "build", "validate", "load")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in COMMANDS:
        print(f"usage: cli.py {{{'|'.join(COMMANDS)}}} [options]", file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "s4":
        from agent_v2.kg.sources.s4_traces import main as run
    elif cmd == "build":
        from agent_v2.kg.build import main as run
    elif cmd == "validate":
        from agent_v2.kg.validator.validate import main as run
    else:
        from agent_v2.kg.load import main as run
    return run(rest)


if __name__ == "__main__":
    raise SystemExit(main())
