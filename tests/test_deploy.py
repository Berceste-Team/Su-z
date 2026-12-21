"""Exercise deployment only against a temporary app and fake Arduino CLI."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "deploy.sh"
pytestmark = pytest.mark.skipif(os.name == "nt", reason="UNO Q deploy script runs in Bash")


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def deployment(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "config", "commit.gpgsign", "false")
    (repo / "scripts").mkdir()
    shutil.copy2(SCRIPT, repo / "scripts" / "deploy.sh")
    (repo / "app").mkdir()
    (repo / "app" / "runtime.py").write_text("new runtime\n")
    (repo / "uno-q-app" / "python").mkdir(parents=True)
    (repo / "uno-q-app" / "python" / "main.py").write_text("new entry\n")
    (repo / "uno-q-app" / "sketch").mkdir()
    (repo / "uno-q-app" / "sketch" / "sketch.ino").write_text("board sketch")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "Test fixture")

    target = tmp_path / "ArduinoApps" / "suiz"
    (target / "python" / "app").mkdir(parents=True)
    (target / "python" / "app" / "runtime.py").write_text("old runtime\n")
    (target / "python" / "main.py").write_text("old entry\n")
    (target / "data").mkdir()
    (target / "data" / "suiz.sqlite").write_bytes(b"existing database")
    (target / "sketch").mkdir()
    (target / "sketch" / "sketch.ino").write_text("board sketch")
    (target / "app.yaml").write_text("name: suiz")
    (repo / "app" / "uncommitted.py").write_text("local only")

    binary = tmp_path / "bin"
    binary.mkdir()
    cli = binary / "arduino-app-cli"
    cli.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CLI_LOG"\n'
                   'test "$2" != "${FAIL_COMMAND:-}"\n')
    cli.chmod(0o755)
    log = tmp_path / "cli.log"
    env = {**os.environ, "PATH": str(binary) + os.pathsep + os.environ["PATH"],
           "CLI_LOG": str(log)}
    return repo, target, log, env


def run(deployment, *, fail=""):
    repo, target, log, env = deployment
    result = subprocess.run(["bash", str(repo / "scripts" / "deploy.sh"), str(target)],
                            env={**env, "FAIL_COMMAND": fail}, capture_output=True, text=True)
    return result


def test_deploy_only_committed_python_and_keep_board_data(deployment):
    repo, target, log, env = deployment
    result = run(deployment)
    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == ["app stop user:suiz", "app start user:suiz"]
    assert (target / "python" / "app" / "runtime.py").read_text() == "new runtime\n"
    assert (target / "python" / "main.py").read_text() == "new entry\n"
    assert not (target / "python" / "app" / "uncommitted.py").exists()
    assert (target / "data" / "suiz.sqlite").read_bytes() == b"existing database"
    assert (target / "sketch" / "sketch.ino").read_text() == "board sketch"
    assert (target / "app.yaml").read_text() == "name: suiz"
    backup, = target.parent.glob(".suiz-python-backup.*")
    assert (backup / "app" / "runtime.py").read_text() == "old runtime\n"
    assert (backup / "main.py").read_text() == "old entry\n"


def test_stop_failure_leaves_existing_app_intact(deployment):
    repo, target, log, env = deployment
    result = run(deployment, fail="stop")
    assert result.returncode != 0
    assert log.read_text().splitlines() == ["app stop user:suiz"]
    assert (target / "python" / "main.py").read_text() == "old entry\n"


def test_start_failure_preserves_backup_and_data(deployment):
    repo, target, log, env = deployment
    result = run(deployment, fail="start")
    assert result.returncode != 0
    assert (target / "data" / "suiz.sqlite").read_bytes() == b"existing database"
    backup, = target.parent.glob(".suiz-python-backup.*")
    assert (backup / "main.py").read_text() == "old entry\n"


def test_deploy_rejects_non_main_checkout_before_touching_app(deployment):
    repo, target, log, env = deployment
    git(repo, "checkout", "-b", "feature/test")
    result = run(deployment)
    assert result.returncode != 0
    assert not log.exists()
    assert (target / "python" / "main.py").read_text() == "old entry\n"


@pytest.mark.parametrize("sketch_state", ["missing", "different"])
def test_deploy_rejects_unmatched_sketch_before_touching_app(deployment, sketch_state):
    repo, target, log, env = deployment
    sketch = target / "sketch" / "sketch.ino"
    if sketch_state == "missing":
        sketch.unlink()
    else:
        sketch.write_text("different sketch")

    result = run(deployment)

    assert result.returncode != 0
    assert "sketch.ino" in result.stderr
    assert not log.exists()  # neither app stop nor app start
    assert (target / "python" / "app" / "runtime.py").read_text() == "old runtime\n"
    assert (target / "python" / "main.py").read_text() == "old entry\n"
    assert (target / "data" / "suiz.sqlite").read_bytes() == b"existing database"
    assert (target / "app.yaml").read_text() == "name: suiz"
    assert not list(target.parent.glob(".suiz-python-*"))


def test_deploy_compares_to_committed_sketch_not_working_tree(deployment):
    repo, target, log, env = deployment
    (repo / "uno-q-app" / "sketch" / "sketch.ino").write_text("uncommitted sketch")

    result = run(deployment)

    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == ["app stop user:suiz", "app start user:suiz"]
    assert (target / "sketch" / "sketch.ino").read_text() == "board sketch"
    assert (target / "data" / "suiz.sqlite").read_bytes() == b"existing database"
