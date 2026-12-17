"""Read one variable from the environment or a .env file, without loading the whole file.

Order: process environment, then ``.env`` in this checkout, then ``.env`` in the main
checkout (worktrees live in ``<main>/.worktrees/<name>``). Values are never logged.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def env_files() -> list[Path]:
    cands = [ROOT / ".env"]
    if ROOT.parent.name == ".worktrees":
        cands.append(ROOT.parents[1] / ".env")
    return cands


def env_value(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    for env in env_files():
        if env.is_file():
            for line in env.read_text(encoding="utf-8").splitlines():
                if line.startswith(name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None
