"""Offline launcher regression tests: no Docker engine or credentials needed."""
import importlib.util
import json
from pathlib import Path
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("legalmind_manage", ROOT / "manage.py")
manage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manage)


@pytest.mark.parametrize("mode,project,filename", [
    ("external", "legalmind", "compose.demo.yml"),
    ("local", "legalmind-local", "compose.mongodb.local.yml"),
    ("monitoring", "legalmind-monitoring", "docker-compose.yml"),
])
def test_explicit_project_and_compose_paths(mode, project, filename):
    command = manage.compose_command(mode)
    assert command[command.index("-p") + 1] == project
    assert str(ROOT / filename) in command
    assert ("--env-file" in command) == (mode == "local")


def test_init_env_never_overwrites(monkeypatch, tmp_path):
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / ".env.example").write_text("GROQ_API_KEY=\n", encoding="utf-8")
    monkeypatch.setattr(manage, "ROOT", tmp_path)
    manage.init_env()
    assert (backend / ".env").read_text() == "GROQ_API_KEY=\n"
    (backend / ".env").write_text("operator-owned", encoding="utf-8")
    with pytest.raises(manage.OperatorError):
        manage.init_env()
    assert (backend / ".env").read_text() == "operator-owned"


def effective_config():
    return {"services": {
        "backend": {"environment": {
            "MONGODB_URI": "mongodb://example.invalid:27017",
            "GROQ_API_KEY": "synthetic-only",
            "JWT_SECRET_KEY": "s" * 32,
            "APP_ENV": "testing",
            "ENABLE_DEV_ENDPOINTS": "false",
            "DEV_USER_API_KEY": "",
            "DEV_REVIEWER_API_KEY": "",
        }},
        "frontend": {}, "jaeger": {}, "prometheus": {},
    }}


def test_preflight_does_not_disclose_credentials(monkeypatch, capsys):
    config = effective_config()
    config["services"]["backend"]["environment"]["JWT_SECRET_KEY"] = "sensitive-short"
    monkeypatch.setattr(manage, "require_config_files", Mock())
    monkeypatch.setattr(manage, "capture", Mock(return_value=json.dumps(config)))
    with pytest.raises(manage.OperatorError) as exc:
        manage.validate_config("external", ["docker", "compose"])
    assert "sensitive-short" not in str(exc.value)
    assert capsys.readouterr().out == ""


def test_effective_config_validates(monkeypatch):
    monkeypatch.setattr(manage, "require_config_files", Mock())
    monkeypatch.setattr(manage, "capture", Mock(return_value=json.dumps(effective_config())))
    manage.validate_config("external", ["docker", "compose"])


def test_conflicting_project_is_not_stopped(monkeypatch):
    monkeypatch.setattr(manage, "capture", Mock(return_value="container-id\n"))
    execute = Mock()
    monkeypatch.setattr(manage, "execute", execute)
    with pytest.raises(manage.OperatorError):
        manage.check_conflicting_stacks("external")
    execute.assert_not_called()


def test_up_validates_and_uses_health_wait(monkeypatch):
    for name in ("check_docker", "require_config_files", "validate_config", "check_conflicting_stacks", "ensure_monitoring_token"):
        monkeypatch.setattr(manage, name, Mock())
    execute, health = Mock(), Mock()
    monkeypatch.setattr(manage, "execute", execute)
    monkeypatch.setattr(manage, "health", health)
    assert manage.main(["up", "--wait-timeout", "900"]) == 0
    command = execute.call_args.args[0]
    assert command[-5:] == ["-d", "--build", "--wait", "--wait-timeout", "900"]
    health.assert_called_once()
    manage.validate_config.assert_called_once()
    manage.check_conflicting_stacks.assert_called_once()


def test_failed_preflight_prevents_start(monkeypatch):
    monkeypatch.setattr(manage, "check_docker", Mock())
    monkeypatch.setattr(manage, "require_config_files", Mock())
    monkeypatch.setattr(manage, "ensure_monitoring_token", Mock())
    monkeypatch.setattr(manage, "validate_config", Mock(side_effect=manage.OperatorError("invalid")))
    execute = Mock()
    monkeypatch.setattr(manage, "execute", execute)
    assert manage.main(["up"]) == 1
    execute.assert_not_called()


def test_stop_preserves_named_volumes(monkeypatch):
    monkeypatch.setattr(manage, "check_docker", Mock())
    monkeypatch.setattr(manage, "require_config_files", Mock())
    execute = Mock()
    monkeypatch.setattr(manage, "execute", execute)
    assert manage.main(["stop", "--mode", "local"]) == 0
    command = execute.call_args.args[0]
    assert command[-1] == "stop"
    assert not {"down", "-v", "--volumes", "prune"}.intersection(command)


def test_verify_targets_selected_project(monkeypatch):
    capture = Mock(return_value="")
    monkeypatch.setattr(manage, "capture", capture)
    command = manage.compose_command("local")
    manage.health(command, indexes=True)
    assert capture.call_count == 3
    assert all(call.args[0][:len(command)] == command for call in capture.call_args_list)
    assert capture.call_args_list[1].args[0][-1] == "--check"
    assert capture.call_args_list[2].args[0][-1] == "app.observability.check_metrics"


def test_scraper_tokens_are_isolated_and_not_overwritten(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(manage, "ROOT", tmp_path)
    paths = tmp_path / ".legalmind-secrets"
    for mode, filename in (("external", "metrics-external"), ("local", "metrics-local"),
                           ("monitoring", "metrics-host")):
        manage.ensure_monitoring_token(mode, create=True)
        original = (paths / filename).read_text()
        manage.ensure_monitoring_token(mode, create=True)
        assert (paths / filename).read_text() == original
        assert original not in capsys.readouterr().out
    assert len({p.read_text() for p in paths.iterdir()}) == 3


def test_empty_scraper_placeholder_requires_explicit_repair(monkeypatch, tmp_path):
    monkeypatch.setattr(manage, "ROOT", tmp_path)
    directory = tmp_path / ".legalmind-secrets"
    directory.mkdir(mode=0o700)
    path = directory / "metrics-external"
    path.mkdir()
    with pytest.raises(manage.OperatorError, match="found a directory"):
        manage.ensure_monitoring_token("external", create=True)
    assert path.is_dir()
    assert manage.main(["init-monitoring", "--repair-empty-placeholder"]) == 0
    assert path.is_file()
    original = path.read_text()
    assert len(original) == 64
    assert manage.main(["init-monitoring", "--repair-empty-placeholder"]) == 0
    assert path.read_text() == original


def test_nonempty_scraper_placeholder_is_never_deleted(monkeypatch, tmp_path):
    monkeypatch.setattr(manage, "ROOT", tmp_path)
    directory = tmp_path / ".legalmind-secrets"
    directory.mkdir(mode=0o700)
    path = directory / "metrics-external"
    path.mkdir()
    contents = path / "operator-owned.txt"
    contents.write_text("preserve", encoding="utf-8")
    with pytest.raises(manage.OperatorError, match="nonempty or in use"):
        manage.ensure_monitoring_token("external", create=True, repair_empty_placeholder=True)
    assert contents.read_text() == "preserve"


def test_link_or_reparse_point_refused_before_repair(monkeypatch, tmp_path):
    monkeypatch.setattr(manage, "ROOT", tmp_path)
    directory = tmp_path / ".legalmind-secrets"
    directory.mkdir(mode=0o700)
    path = directory / "metrics-external"
    path.mkdir()
    monkeypatch.setattr(manage, "is_link_or_reparse_point", lambda p: p == path)
    with pytest.raises(manage.OperatorError, match="link or reparse point"):
        manage.ensure_monitoring_token("external", create=True, repair_empty_placeholder=True)
    assert path.is_dir()
