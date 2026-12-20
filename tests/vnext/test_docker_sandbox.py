import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.vnext.sandbox.docker import (
    DockerSandbox,
    SandboxConfigurationError,
    SandboxExecutionError,
    SandboxTimeout,
)


IMAGE = "example/zakera-sandbox@sha256:" + "a" * 64


class RecordingRunner:
    def __init__(self, result=0, timeout=False) -> None:
        self.calls = []
        self.result = result
        self.timeout = timeout

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if self.timeout and command[1] == "run":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return SimpleNamespace(returncode=self.result)


def sandbox(tmp_path: Path, runner: RecordingRunner) -> DockerSandbox:
    binary = tmp_path / "docker"
    binary.touch(mode=0o700)
    root = tmp_path / "workspaces"
    return DockerSandbox(binary, IMAGE, root, runner=runner, timeout_seconds=10)


def test_sandbox_command_has_required_containment_and_no_shell(tmp_path: Path) -> None:
    runner = RecordingRunner()
    isolated = sandbox(tmp_path, runner)
    workspace = tmp_path / "workspaces" / "run"
    workspace.mkdir()

    result = isolated.run(workspace, ["python", "-c", "print('bounded')"])

    command, options = runner.calls[0]
    assert result.exit_code == 0
    assert command[1:5] == ["run", "--rm", "--init", "--pull"]
    assert ["--network", "none"] == command[command.index("--network") :][:2]
    assert ["--cap-drop", "ALL"] == command[command.index("--cap-drop") :][:2]
    assert "no-new-privileges" in command
    assert "--read-only" in command
    assert "--log-driver" in command
    assert command[-3:] == ["python", "-c", "print('bounded')"]
    assert "shell" not in options


def test_unpinned_image_and_workspace_escape_are_rejected(tmp_path: Path) -> None:
    runner = RecordingRunner()
    binary = tmp_path / "docker"
    binary.touch(mode=0o700)
    with pytest.raises(SandboxConfigurationError, match="immutable"):
        DockerSandbox(binary, "python:latest", tmp_path / "workspaces", runner=runner)

    isolated = sandbox(tmp_path, runner)
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(SandboxConfigurationError, match="inside"):
        isolated.run(outside, ["true"])


def test_timeout_force_removes_named_container(tmp_path: Path) -> None:
    runner = RecordingRunner(timeout=True)
    isolated = sandbox(tmp_path, runner)
    workspace = tmp_path / "workspaces" / "run"
    workspace.mkdir()

    with pytest.raises(SandboxTimeout):
        isolated.run(workspace, ["sleep", "100"])

    run_command = runner.calls[0][0]
    remove_command = runner.calls[1][0]
    container_name = run_command[run_command.index("--name") + 1]
    assert remove_command == [
        str((tmp_path / "docker").resolve()),
        "rm",
        "--force",
        container_name,
    ]


def test_docker_runtime_setup_failure_does_not_return_process_status(tmp_path: Path) -> None:
    runner = RecordingRunner(result=125)
    isolated = sandbox(tmp_path, runner)
    workspace = tmp_path / "workspaces" / "run"
    workspace.mkdir()

    with pytest.raises(SandboxExecutionError, match="rejected"):
        isolated.run(workspace, ["true"])
