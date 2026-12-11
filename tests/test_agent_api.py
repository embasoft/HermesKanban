"""Adapter semantics for the split Hermes Kanban API."""
from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
ACCESS = re.compile(r"kanban_db\.|import kanban_db\b")


def _agent_api():
    try:
        import kanban_webui.agent_api as agent_api
    except Exception as exc:
        pytest.skip(f"Hermes checkout is not importable: {exc}")
    return agent_api


def _run(**overrides):
    fields = {"id": 1, "started_at": 10, "ended_at": None, "status": "running"}
    fields.update(overrides)
    return SimpleNamespace(**fields)


def test_app_modules_do_not_touch_kanban_db_outside_the_adapter():
    allowed = {
        ROOT / "kanban_webui" / "agent_api.py",
        ROOT / "kanban_webui" / "hermes_imports.py",
    }
    offenders = []
    for path in (ROOT / "kanban_webui").rglob("*.py"):
        if path in allowed:
            continue
        if ACCESS.search(path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(ROOT)))
    for path in (ROOT / "tests").rglob("*.py"):
        if path.name in {"test_agent_runtime_import.py", "test_agent_api.py"}:
            continue
        if ACCESS.search(path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_missing_symbol_names_the_facade_and_the_submodule():
    agent_api = _agent_api()
    with pytest.raises(RuntimeError) as caught:
        agent_api.resolve_symbol(
            "connect",
            "hermes_cli.not_a_kanban_module",
            source=SimpleNamespace(),
        )
    assert str(caught.value) == (
        "Agent-API unvollständig: connect fehlt in hermes_cli.kanban_db "
        "und hermes_cli.not_a_kanban_module"
    )


def test_symbol_falls_back_to_the_submodule_without_patching_the_facade():
    agent_api = _agent_api()
    source = SimpleNamespace()
    connect = agent_api.resolve_symbol(
        "connect",
        "hermes_cli.kanban_db_connect",
        source=source,
    )
    assert callable(connect)
    assert not hasattr(source, "connect")
    if hasattr(agent_api.kanban_db, "connect"):
        assert agent_api.connect is agent_api.kanban_db.connect
    else:
        assert connect.__module__ == "hermes_cli.kanban_db_connect"
        assert agent_api.connect.__module__ == "hermes_cli.kanban_db_connect"


def test_active_run_is_the_latest_open_run_by_ended_at():
    agent_api = _agent_api()
    closed_running = _run(id=1, started_at=50, ended_at=60, status="running")
    older_open = _run(id=2, started_at=10, ended_at=None, status="done")
    newer_open = _run(id=3, started_at=40, ended_at=None, status="claimed")
    same_start_higher_id = _run(id=4, started_at=40, ended_at=None, status="running")

    assert agent_api.select_active_run([]) is None
    assert agent_api.select_active_run([closed_running]) is None
    assert agent_api.select_active_run([closed_running, older_open]) is older_open
    # Latest started_at wins even when that run is listed first.
    assert agent_api.select_active_run([newer_open, older_open]) is newer_open
    # Equal started_at: the higher id is the active run.
    assert agent_api.select_active_run([newer_open, same_start_higher_id]) is same_start_higher_id
