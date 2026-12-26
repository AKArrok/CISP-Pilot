"""Offline fault injection for container creation/cleanup and fresh-data guards."""
import json
import sqlite3
import subprocess
import sys

import pytest

import docker_runtime_smoke as smoke


def arguments(monkeypatch, data, evidence):
    monkeypatch.setattr(sys, "argv", ["smoke", "--image", "test-image",
                                    "--data-dir", str(data), "--evidence-dir", str(evidence)])


@pytest.mark.parametrize("target", ["existing", "default", "ancestor"])
def test_rejects_existing_or_protected_data(tmp_path, monkeypatch, target):
    existing = tmp_path / "existing"
    existing.mkdir()
    sentinel = existing / "personal.txt"
    sentinel.write_text("preserve", encoding="utf-8")
    data = {"existing": existing, "default": smoke.ROOT / "data",
            "ancestor": smoke.ROOT}[target]
    arguments(monkeypatch, data, tmp_path / "evidence")
    monkeypatch.setattr(smoke, "prepare", lambda _: pytest.fail("prepare must not run"))
    monkeypatch.setattr(smoke, "docker", lambda *a, **k: pytest.fail("Docker must not run"))
    assert smoke.main() == 1
    assert sentinel.read_text(encoding="utf-8") == "preserve"
    assert not (tmp_path / "evidence").exists()


def fake_prepare(data):
    # Only a minimal temporary SQL fixture for fault injection, not demo acceptance.
    data.mkdir()
    with sqlite3.connect(data / "cisp_qa.db") as connection:
        connection.executescript("CREATE TABLE users(id); CREATE TABLE learner_attempts(id);")


@pytest.mark.parametrize("recovery", ["owned", "wrong_owner", "unreachable", "missing_snapshot"])
def test_run_timeout_recovers_only_owned_container(tmp_path, monkeypatch, recovery):
    arguments(monkeypatch, tmp_path / "data", tmp_path / "evidence")
    monkeypatch.setattr(smoke, "prepare", fake_prepare)
    calls = []
    identifier = "a" * 64

    def fake_docker(*args, **kwargs):
        calls.append(args)
        if args[0] == "run":
            assert "--label" in args and "--cidfile" in args
            assert (tmp_path / "evidence" / "ownership.json").exists()
            raise subprocess.TimeoutExpired("docker", 60)
        assert args == ("rm", "--force", identifier)
        return ""

    def fake_inspect(name, token):
        assert name.startswith("cisp-smoke-") and len(token) == 64
        if recovery == "missing_snapshot":
            return None
        if recovery != "owned":
            raise RuntimeError(recovery)
        return identifier

    monkeypatch.setattr(smoke, "docker", fake_docker)
    monkeypatch.setattr(smoke, "owned_container", fake_inspect)
    monkeypatch.setattr(smoke.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"{}", b""))
    assert smoke.main() == 1
    result = json.loads((tmp_path / "evidence" / "summary.json").read_text(encoding="utf-8"))
    assert result["ok"] is False
    assert result["cleanup_pending"] is (recovery != "owned")
    assert any(call[0] == "rm" for call in calls) is (recovery == "owned")


def test_wrong_label_is_not_owned(monkeypatch):
    found = json.dumps({"Id": "b" * 64, "Owner": "someone-else"})
    monkeypatch.setattr(smoke.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, found, ""))
    with pytest.raises(RuntimeError, match="ownership"):
        smoke.owned_container("test", "expected")


@pytest.mark.parametrize("state", ["missing", "present", "unreachable"])
def test_inspect_failure_checks_engine_and_exact_name(monkeypatch, state):
    monkeypatch.setattr(smoke.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", ""))
    calls = []

    def fake_docker(*args, **kwargs):
        calls.append(args)
        if args[0] == "info":
            if state == "unreachable":
                raise RuntimeError("engine unavailable")
            return "29.6.2"
        assert args == ("ps", "--all", "--filter", "name=^/test$", "--format", "{{.ID}}")
        return "abc" if state == "present" else ""

    monkeypatch.setattr(smoke, "docker", fake_docker)
    if state == "missing":
        assert smoke.owned_container("test", "expected") is None
    else:
        with pytest.raises(RuntimeError):
            smoke.owned_container("test", "expected")
    assert calls[0][0] == "info"
