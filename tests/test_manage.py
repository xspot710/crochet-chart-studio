import io
import json
import subprocess
import urllib.error

import pytest

import manage


@pytest.mark.parametrize("payload, valid", [
    ({"status": "ok", "service": manage.SERVICE_ID}, True),
    ({"status": "ok", "service": "another-project"}, False),
    ({"status": "ok"}, False),
    (["ok"], False),
])
def test_health_identifies_this_project(monkeypatch, payload, valid):
    class Opener:
        def open(self, *args, **kwargs):
            return io.BytesIO(json.dumps(payload).encode())
    monkeypatch.setattr(manage.urllib.request, "build_opener", lambda *args: Opener())
    assert bool(manage.health(8765)) is valid


def test_health_handles_stopped_server(monkeypatch):
    class Opener:
        def open(self, *args, **kwargs):
            raise urllib.error.URLError("connection refused")
    monkeypatch.setattr(manage.urllib.request, "build_opener", lambda *args: Opener())
    assert manage.health(8765) is None


def test_start_does_not_duplicate_running_server(monkeypatch):
    monkeypatch.setattr(manage, "health", lambda port: {"status": "ok"})
    monkeypatch.setattr(manage, "launchctl", lambda *args: pytest.fail("must not spawn another service"))
    manage.start(8765)


def test_start_submits_independent_job_and_waits_for_health(monkeypatch, tmp_path):
    monkeypatch.setattr(manage.sys, "platform", "darwin")
    monkeypatch.setattr(manage, "ROOT", tmp_path)
    python = tmp_path / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr(manage, "RUNTIME", tmp_path / "runtime")
    responses = iter([None, None, {"status": "ok"}])
    monkeypatch.setattr(manage, "health", lambda port: next(responses))
    monkeypatch.setattr(manage.time, "sleep", lambda seconds: None)
    class Socket:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def settimeout(self, value): pass
        def connect_ex(self, address): return 1
    monkeypatch.setattr(manage.socket, "socket", Socket)
    calls = []
    def command(*args):
        calls.append(args)
        return subprocess.CompletedProcess(args, 1 if args[0] == "list" else 0, "", "")
    monkeypatch.setattr(manage, "launchctl", command)
    manage.start(8765)
    submit = calls[-1]
    assert submit[0] == "submit"
    assert submit[2] == manage.label(8765)
    assert str(manage.ROOT / "app.py") in submit
    assert str(tmp_path / "runtime" / "server.log") in submit


def test_stop_does_not_kill_a_server_started_elsewhere(monkeypatch):
    monkeypatch.setattr(manage.sys, "platform", "darwin")
    monkeypatch.setattr(manage, "health", lambda port: {"status": "ok"})
    calls = []
    def command(*args):
        calls.append(args)
        return subprocess.CompletedProcess(args, 1, "", "")
    monkeypatch.setattr(manage, "launchctl", command)
    with pytest.raises(RuntimeError, match="其他終端"):
        manage.stop(8765)
    assert [call[0] for call in calls] == ["list"]
