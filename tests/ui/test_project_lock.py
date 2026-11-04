import os
import sqlite3
import subprocess
import sys

import pytest

from modbus_live_scan.app.application import ProjectController


def _session(path, project_id):
    with sqlite3.connect(path) as conn:
        return conn.execute(
            "INSERT INTO capture_sessions(project_id, started_at, status) "
            "VALUES (?, '2026-11-04T00:00:00Z', 'capturing')",
            (project_id,),
        ).lastrowid


def _session_state(path, session_id):
    with sqlite3.connect(path) as conn:
        return conn.execute(
            "SELECT status, ended_at FROM capture_sessions WHERE id = ?", (session_id,)
        ).fetchone()


def _assert_locked(path):
    other = ProjectController()
    state = other.open_project(path)
    try:
        assert not state.is_project_open
        assert state.diagnostic == (
            f"Project is open in another Modbus Live Scan window: {path}"
        )
    finally:
        other.close_project()


def test_u19_second_controller_cannot_interrupt_live_session(tmp_path):
    path = tmp_path / "live.sqlite"
    first = ProjectController()
    state = first.create_project(path)
    session_id = _session(path, state.project_id)
    before = path.read_bytes()
    try:
        _assert_locked(path)
        assert path.read_bytes() == before
        assert _session_state(path, session_id) == ("capturing", None)
    finally:
        first.close_project()


def test_u20_stale_lock_allows_recovery_and_is_locked_after_open(tmp_path):
    path = tmp_path / "crashed.sqlite"
    first = ProjectController()
    state = first.create_project(path)
    first.close_project()
    session_id = _session(path, state.project_id)
    lock_path = path.with_name(path.name + ".lock")
    lock_path.write_bytes(b"stale process")
    recovered = ProjectController()
    try:
        assert recovered.open_project(path).is_project_open
        assert _session_state(path, session_id) == (
            "interrupted", "2026-11-04T00:00:00Z"
        )
        _assert_locked(path)
    finally:
        recovered.close_project()


def test_u20_crashed_process_releases_lock_and_recovers_session(tmp_path):
    path = tmp_path / "crashed_process.sqlite"
    script = (
        "import sys, sqlite3; "
        "from modbus_live_scan.app.application import ProjectController; "
        "controller = ProjectController(); "
        "state = controller.create_project(sys.argv[1]); "
        "conn = sqlite3.connect(sys.argv[1]); "
        "conn.execute(\"INSERT INTO capture_sessions(project_id, started_at, status) "
        "VALUES (?, '2026-11-04T00:00:00Z', 'capturing')\", (state.project_id,)); "
        "conn.commit(); conn.close(); print('ready', flush=True); sys.stdin.readline()"
    )
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.path.abspath("src")
    process = subprocess.Popen(
        [sys.executable, "-u", "-c", script, str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=environment,
    )
    recovered = ProjectController()
    try:
        assert process.stdout.readline().strip() == "ready"
        _assert_locked(path)
        process.kill()
        process.communicate(timeout=10)
        assert path.with_name(path.name + ".lock").exists()
        assert recovered.open_project(path).is_project_open
        assert _session_state(path, 1) == ("interrupted", "2026-11-04T00:00:00Z")
    finally:
        recovered.close_project()
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=10)


@pytest.mark.parametrize("release", ["close", "switch"])
def test_u21_close_or_switch_releases_project_lock(tmp_path, release):
    path = tmp_path / "first.sqlite"
    first = ProjectController()
    first.create_project(path)
    second = ProjectController()
    try:
        _assert_locked(path)
        if release == "close":
            first.close_project()
        else:
            assert first.create_project(tmp_path / "second.sqlite").is_project_open
        assert second.open_project(path).is_project_open
    finally:
        first.close_project()
        second.close_project()


def test_u21_process_exit_releases_project_lock(tmp_path):
    path = tmp_path / "process.sqlite"
    script = (
        "import sys; from modbus_live_scan.app.application import ProjectController; "
        "controller = ProjectController(); "
        "assert controller.create_project(sys.argv[1]).is_project_open; "
        "print('ready', flush=True); sys.stdin.readline()"
    )
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.path.abspath("src")
    process = subprocess.Popen(
        [sys.executable, "-u", "-c", script, str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=environment,
    )
    reopened = ProjectController()
    try:
        assert process.stdout.readline().strip() == "ready"
        _assert_locked(path)
        process.communicate("\n", timeout=10)
        assert process.returncode == 0
        assert reopened.open_project(path).is_project_open
    finally:
        reopened.close_project()
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=10)


def test_reopening_same_project_keeps_live_session_and_lock(tmp_path):
    path = tmp_path / "same.sqlite"
    controller = ProjectController()
    state = controller.create_project(path)
    session_id = _session(path, state.project_id)
    try:
        assert controller.open_project(path) == state
        assert _session_state(path, session_id) == ("capturing", None)
        _assert_locked(path)
    finally:
        controller.close_project()


def test_failed_open_releases_lock(tmp_path):
    path = tmp_path / "future.sqlite"
    controller = ProjectController()
    controller.create_project(path)
    controller.close_project()
    with sqlite3.connect(path) as conn:
        conn.execute(
            "INSERT INTO schema_version(version, applied_at) VALUES (999, 'future')"
        )
    assert not controller.open_project(path).is_project_open
    with sqlite3.connect(path) as conn:
        conn.execute("DELETE FROM schema_version WHERE version = 999")
    other = ProjectController()
    try:
        assert other.open_project(path).is_project_open
    finally:
        other.close_project()


def test_c3_close_explicitly_unlocks_before_closing_handle(tmp_path, monkeypatch):
    from modbus_live_scan.app.application import _ProjectLock

    lock = _ProjectLock(tmp_path / "explicit.sqlite")
    unlocked = []
    if os.name == "nt":
        import msvcrt

        original = msvcrt.locking

        def locking(fd, mode, length):
            if mode == msvcrt.LK_UNLCK:
                unlocked.append((lock._file.closed, lock._file.tell(), length))
            return original(fd, mode, length)

        monkeypatch.setattr(msvcrt, "locking", locking)
    else:
        import fcntl

        original = fcntl.flock

        def flock(fd, operation):
            if operation == fcntl.LOCK_UN:
                unlocked.append((lock._file.closed, lock._file.tell(), 1))
            return original(fd, operation)

        monkeypatch.setattr(fcntl, "flock", flock)

    lock._file.seek(5)
    lock.close()
    assert unlocked == [(False, 0, 1)]
    assert lock._file.closed
    lock.close()


def test_c3_close_then_reopen_immediately_fifty_times(tmp_path):
    path = tmp_path / "reopen.sqlite"
    first = ProjectController()
    second = ProjectController()
    try:
        assert first.create_project(path).is_project_open
        for _ in range(50):
            first.close_project()
            state = second.open_project(path)
            assert state.is_project_open, state.diagnostic
            second.close_project()
            state = first.open_project(path)
            assert state.is_project_open, state.diagnostic
    finally:
        first.close_project()
        second.close_project()
