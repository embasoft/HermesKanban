"""Hermes import helpers.

The service runs from this standalone repo but deliberately reuses the installed
Hermes Kanban DB module as the single source of truth.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def ensure_hermes_importable() -> Path | None:
    """Put the local Hermes checkout on sys.path when it is not installed.

    A Hermes source checkout commonly lives at ~/.hermes/hermes-agent and may
    already be injected in Hermes sessions. The start script can run outside
    that environment, so path resolution is explicit and predictable.

    Returns the checkout directory when one is found, so a missing checkout
    can be reported separately from an import error inside that checkout.
    """
    candidates = []
    env_root = os.environ.get("HERMES_AGENT_ROOT")
    if env_root:
        candidates.append(Path(env_root).expanduser())

    hermes_home = os.environ.get("HERMES_HOME")
    if hermes_home:
        hh = Path(hermes_home).expanduser()
        candidates.extend([
            hh / "hermes-agent",
            hh.parent / "hermes-agent",
            hh.parent.parent / ".hermes" / "hermes-agent",
        ])

    user = os.environ.get("USER")
    if user:
        candidates.append(Path("/home") / user / ".hermes" / "hermes-agent")

    candidates.extend(
        [
            Path.home() / ".hermes" / "hermes-agent",
            Path.home() / ".local" / "share" / "hermes-agent",
        ]
    )
    for candidate in candidates:
        if (candidate / "hermes_cli" / "kanban_db.py").is_file():
            s = str(candidate)
            if s not in sys.path:
                sys.path.insert(0, s)
            return candidate
    return None


_hermes_checkout = ensure_hermes_importable()

try:  # path setup above is intentional; import is the public re-export
    from hermes_cli import kanban_db  # type: ignore
except Exception as exc:  # pragma: no cover - depends on host install
    if _hermes_checkout is None:
        raise RuntimeError(
            "Could not import hermes_cli.kanban_db. Set HERMES_AGENT_ROOT to the "
            "Hermes Agent checkout that contains hermes_cli/kanban_db.py."
        ) from exc
    raise RuntimeError(
        "Found Hermes Agent checkout at "
        f"{_hermes_checkout}, but importing hermes_cli.kanban_db failed: {exc}"
    ) from exc

__all__ = ["kanban_db"]
