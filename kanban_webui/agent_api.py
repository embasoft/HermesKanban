"""Stable access to the Hermes Kanban API.

Hermes Agent split ``hermes_cli.kanban_db`` into submodules and re-exports only
part of the old surface. This module resolves every symbol the WebUI needs:
first on ``hermes_cli.kanban_db``, otherwise on the submodule that owns it.
Importing this module is the startup check. A missing symbol raises before the
server accepts requests. Callers use this module and do not touch ``kanban_db``.
"""
from __future__ import annotations

import importlib
from typing import Any

from .hermes_imports import kanban_db

# None means the symbol is still expected on the kanban_db facade. A module
# name is the fallback after the facade, and the name used in the error.
_SYMBOLS: dict[str, str | None] = {
    "DEFAULT_CLAIM_TTL_SECONDS": None,
    "DEFAULT_FAILURE_LIMIT": "hermes_cli.kanban_db_dispatch",
    "VALID_WORKSPACE_KINDS": None,
    "Comment": None,
    "Event": None,
    "Run": None,
    "Task": None,
    "_INITIALIZED_PATHS": "hermes_cli.kanban_db_connect",
    "_canonical_assignee": None,
    "_end_run": None,
    "_normalize_board_slug": None,
    "add_comment": None,
    "add_notify_sub": "hermes_cli.kanban_db_notify",
    "archive_task": None,
    "assign_task": None,
    "block_task": None,
    "board_exists": None,
    "board_stats": None,
    "build_worker_context": None,
    "claim_task": None,
    "complete_task": None,
    "connect": "hermes_cli.kanban_db_connect",
    "create_board": None,
    "create_task": None,
    "dispatch_once": "hermes_cli.kanban_db_dispatch",
    "gc_events": None,
    "gc_worker_logs": None,
    "get_current_board": None,
    "get_task": None,
    "heartbeat_claim": None,
    "heartbeat_worker": "hermes_cli.kanban_db_dispatch",
    "init_db": "hermes_cli.kanban_db_connect",
    "kanban_db_path": None,
    "kanban_home": None,
    "known_assignees": None,
    "link_tasks": None,
    "list_boards": None,
    "list_comments": None,
    "list_events": None,
    "list_notify_subs": "hermes_cli.kanban_db_notify",
    "list_profiles_on_disk": None,
    "list_runs": None,
    "list_tasks": None,
    "read_board_metadata": None,
    "read_worker_log": None,
    "recompute_ready": None,
    "remove_board": None,
    "remove_notify_sub": "hermes_cli.kanban_db_notify",
    "set_current_board": None,
    "task_age": None,
    "unblock_task": None,
    "unlink_tasks": None,
    "worker_log_path": None,
    "write_board_metadata": None,
    "write_txn": "hermes_cli.kanban_db_connect",
}


def missing_symbol_message(name: str, submodule: str | None) -> str:
    where = submodule or "hermes_cli.kanban_db"
    return f"Agent-API unvollständig: {name} fehlt in hermes_cli.kanban_db und {where}"


def resolve_symbol(name: str, submodule: str | None, *, source: Any | None = None) -> Any:
    """Return ``name`` from the facade, or from ``submodule`` when it is absent.

    This does not assign the symbol back onto the facade.
    """
    origin = kanban_db if source is None else source
    if hasattr(origin, name):
        return getattr(origin, name)
    if submodule:
        try:
            module = importlib.import_module(submodule)
        except ImportError:
            module = None
        else:
            if hasattr(module, name):
                return getattr(module, name)
    raise RuntimeError(missing_symbol_message(name, submodule))


for _name, _submodule in _SYMBOLS.items():
    globals()[_name] = resolve_symbol(_name, _submodule)


def select_active_run(runs: list[Any]) -> Any | None:
    """Return the active run, or None when every run has ended.

    Hermes defines an active run by ``ended_at IS NULL``. ``list_runs`` adds
    ``AND ended_at IS NOT NULL`` when ``include_active`` is false, so a run
    that has ended is closed even if its status is still ``running``. Run
    statuses are running, done, blocked, crashed, timed_out, failed, and
    released. Status is not the definition of active, and ``claimed`` is not
    a run status. When several runs are still open, the latest one wins:
    highest ``started_at``, then highest ``id``.
    """
    open_runs = [run for run in runs if getattr(run, "ended_at", None) is None]
    if not open_runs:
        return None
    return max(
        open_runs,
        key=lambda run: (getattr(run, "started_at", 0) or 0, getattr(run, "id", 0) or 0),
    )


def active_run(conn: Any, task_id: str) -> Any | None:
    """The open run for ``task_id``, using the definition in ``select_active_run``."""
    return select_active_run(list_runs(conn, task_id, include_active=True))


__all__ = [
    *_SYMBOLS.keys(),
    "active_run",
    "missing_symbol_message",
    "resolve_symbol",
    "select_active_run",
]
