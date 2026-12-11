"""Import Hermes from a fresh interpreter, not from the client fixture.

The client fixture imports ``hermes_imports`` in-process, so a missing agent
runtime dependency can be confused with an earlier failure. These tests spawn
the app interpreter directly.
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]

RUAMEL_DEP = "ruamel.yaml==0.18.16; python_version >= '3.14'"
CLIB_DEP = (
    "ruamel.yaml.clib==0.2.15; python_version >= '3.14' "
    "and platform_python_implementation == 'CPython' "
    "and (sys_platform == 'darwin' "
    "or (sys_platform == 'linux' and platform_machine in 'x86_64 aarch64 i686') "
    "or (sys_platform == 'win32' and platform_machine in 'AMD64 x86'))"
)


def test_pyproject_declares_agent_yaml_runtime_for_python_314():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = ">=3.11"' in text
    assert RUAMEL_DEP in text
    assert CLIB_DEP in text


def _isolated_env(home: Path, agent_root: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["HOME"] = str(home)
    env["USER"] = "hermes-kanban-import-test"
    env["PYTHONPATH"] = str(ROOT)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("HERMES_HOME", None)
    env.pop("HERMES_REAL_HOME", None)
    env["HERMES_AGENT_ROOT"] = str(agent_root)
    return env


def _run_import(env: dict[str, str], statement: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", statement],
        cwd=ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_missing_checkout_keeps_hermes_agent_root_hint(tmp_path: Path):
    home = tmp_path / "home"
    missing = home / "missing-agent"
    missing.mkdir(parents=True)
    result = _run_import(_isolated_env(home, missing), "import kanban_webui.hermes_imports")
    assert result.returncode != 0
    assert "Set HERMES_AGENT_ROOT" in result.stderr
    assert "importing hermes_cli.kanban_db failed" not in result.stderr


def test_found_checkout_reports_import_cause(tmp_path: Path):
    home = tmp_path / "home"
    checkout = home / "agent"
    package = checkout / "hermes_cli"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "kanban_db.py").write_text(
        "raise ImportError(\"No module named 'ruamel.yaml'\")\n",
        encoding="utf-8",
    )
    result = _run_import(_isolated_env(home, checkout), "import kanban_webui.hermes_imports")
    assert result.returncode != 0
    combined = result.stderr
    assert "importing hermes_cli.kanban_db failed" in combined
    assert "No module named 'ruamel.yaml'" in combined
    assert "Set HERMES_AGENT_ROOT" not in combined


def _agent_checkout() -> Path | None:
    candidates: list[Path] = []
    env_root = os.environ.get("HERMES_AGENT_ROOT")
    if env_root:
        candidates.append(Path(env_root).expanduser())
    candidates.append(ROOT / ".hermes" / "hermes-agent")
    candidates.append(Path.home() / ".hermes" / "hermes-agent")
    for candidate in candidates:
        if (candidate / "hermes_cli" / "kanban_db.py").is_file():
            return candidate
    return None


def test_app_imports_in_real_venv_without_conftest(tmp_path: Path):
    if sys.version_info < (3, 14):
        pytest.skip("ruamel.yaml is an agent runtime dependency only on Python >= 3.14")
    checkout = _agent_checkout()
    if checkout is None:
        pytest.skip("Hermes Agent checkout is not available")
    home = tmp_path / "home"
    home.mkdir()
    env = _isolated_env(home, checkout)
    env["HERMES_REAL_HOME"] = str(home)
    result = _run_import(env, "import kanban_webui.app")
    assert result.returncode == 0, result.stderr


def _write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _doctor(tmp_path: Path, uv_body: str) -> subprocess.CompletedProcess[str]:
    uv_bin = tmp_path / "uv"
    _write_executable(uv_bin, uv_body)
    home = tmp_path / "home"
    state = tmp_path / "state"
    log_path = tmp_path / "logs" / "kanban-webui.log"
    agent = tmp_path / "agent"
    (agent / "hermes_cli").mkdir(parents=True)
    (agent / "hermes_cli" / "kanban_db.py").write_text("# checkout marker\n", encoding="utf-8")
    env_file = tmp_path / "kanban-webui.env"
    env_file.write_text(
        "\n".join(
            [
                f'HERMES_KANBAN_WEBUI_APP_DIR="{ROOT}"',
                f'HERMES_AGENT_ROOT="{agent}"',
                f'HERMES_KANBAN_WEBUI_STATE="{state}"',
                f'HERMES_KANBAN_WEBUI_LOG="{log_path}"',
                "HERMES_KANBAN_WEBUI_HOST=127.0.0.1",
                "HERMES_KANBAN_WEBUI_PORT=18765",
                "",
            ]
        ),
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["HERMES_KANBAN_WEBUI_ENV"] = str(env_file)
    env["UV"] = str(uv_bin)
    env["HOME"] = str(home)
    return subprocess.run(
        ["bash", "scripts/hermes-kanban", "doctor"],
        cwd=ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_doctor_fails_when_app_import_fails(tmp_path: Path):
    result = _doctor(
        tmp_path,
        "#!/bin/sh\necho \"ModuleNotFoundError: No module named 'ruamel'\" >&2\nexit 1\n",
    )
    assert result.returncode != 0
    assert "[FAIL]" in result.stdout
    assert "app import failed" in result.stdout
    assert "Doctor passed" not in result.stdout


def test_doctor_names_a_missing_agent_symbol(tmp_path: Path):
    message = (
        "Agent-API unvollständig: connect fehlt in hermes_cli.kanban_db "
        "und hermes_cli.kanban_db_connect"
    )
    result = _doctor(
        tmp_path,
        "#!/bin/sh\nprintf '%s\\n' '" + message + "' >&2\nexit 1\n",
    )
    assert result.returncode != 0
    assert f"[FAIL] {message}" in result.stdout
    assert "app import failed" not in result.stdout
    assert "Doctor passed" not in result.stdout


def test_doctor_passes_when_app_import_succeeds(tmp_path: Path):
    result = _doctor(tmp_path, "#!/bin/sh\nexit 0\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "app import in uv environment" in result.stdout
    assert "[FAIL]" not in result.stdout
    assert "Doctor passed" in result.stdout
