"""Rootless-compatible Docker isolation for explicit per-run workspaces."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence
from uuid import uuid4


PINNED_IMAGE_PATTERN = re.compile(
    r"^[a-z0-9][a-z0-9._/-]*(?::[a-zA-Z0-9._-]+)?@sha256:[0-9a-f]{64}$"
)
MAX_ARGUMENTS = 128
MAX_ARGUMENT_BYTES = 16 * 1024
DEFAULT_TIMEOUT_SECONDS = 300


class SandboxConfigurationError(Exception):
    """Raised before Docker starts when containment inputs are unsafe."""


class SandboxExecutionError(Exception):
    """Raised when Docker cannot create the constrained container."""


class SandboxTimeout(SandboxExecutionError):
    """Raised after force-removing a container that exceeded its deadline."""


@dataclass(frozen=True)
class SandboxResult:
    exit_code: int


class DockerSandbox:
    """Run argv directly in a pinned, networkless, read-only container."""

    def __init__(
        self,
        docker_binary: Path,
        image: str,
        workspace_root: Path,
        runner: Callable = subprocess.run,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        binary = Path(docker_binary)
        if not binary.is_absolute() or not binary.exists() or not os.access(binary, os.X_OK):
            raise SandboxConfigurationError("docker binary must be an existing absolute path")
        if PINNED_IMAGE_PATTERN.fullmatch(image) is None:
            raise SandboxConfigurationError("sandbox image must use an immutable sha256 digest")
        root = Path(workspace_root)
        if root.is_symlink():
            raise SandboxConfigurationError("workspace root cannot be a symbolic link")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if timeout_seconds < 1 or timeout_seconds > 3600:
            raise SandboxConfigurationError("sandbox timeout must be between 1 and 3600 seconds")
        self._docker_binary = str(binary.resolve())
        self._image = image
        self._workspace_root = root.resolve()
        self._runner = runner
        self._timeout_seconds = timeout_seconds

    def run(self, workspace: Path, argv: Sequence[str]) -> SandboxResult:
        workspace_path = Path(workspace)
        if workspace_path.is_symlink():
            raise SandboxConfigurationError("workspace cannot be a symbolic link")
        resolved_workspace = workspace_path.resolve()
        if not _is_within(resolved_workspace, self._workspace_root):
            raise SandboxConfigurationError("workspace must stay inside the sandbox root")
        if not resolved_workspace.is_dir():
            raise SandboxConfigurationError("workspace must be an existing directory")
        if "," in str(resolved_workspace) or "\n" in str(resolved_workspace):
            raise SandboxConfigurationError("workspace path contains unsupported characters")
        command_argv = _validate_argv(argv)
        container_name = f"zakera-{uuid4()}"
        command = self._command(container_name, resolved_workspace, command_argv)
        try:
            completed = self._runner(
                command,
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=self._timeout_seconds,
                env=_docker_environment(),
            )
        except subprocess.TimeoutExpired as exc:
            self._force_remove(container_name)
            raise SandboxTimeout("sandbox exceeded its execution deadline") from exc
        except OSError as exc:
            raise SandboxExecutionError("sandbox runtime could not be started") from exc
        if completed.returncode in {125, 126, 127}:
            raise SandboxExecutionError("sandbox runtime rejected the execution request")
        return SandboxResult(exit_code=completed.returncode)

    def _command(
        self,
        container_name: str,
        workspace: Path,
        argv: Sequence[str],
    ) -> list[str]:
        return [
            self._docker_binary,
            "run",
            "--rm",
            "--init",
            "--pull",
            "never",
            "--name",
            container_name,
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            "128",
            "--memory",
            "512m",
            "--cpus",
            "1",
            "--user",
            "65534:65534",
            "--workdir",
            "/workspace",
            "--mount",
            f"type=bind,src={workspace},dst=/workspace,rw,bind-propagation=rprivate",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,nodev,size=67108864",
            "--log-driver",
            "none",
            self._image,
            *argv,
        ]

    def _force_remove(self, container_name: str) -> None:
        try:
            self._runner(
                [self._docker_binary, "rm", "--force", container_name],
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
                env=_docker_environment(),
            )
        except (OSError, subprocess.TimeoutExpired):
            pass


def _validate_argv(argv: Sequence[str]) -> list[str]:
    if not argv or len(argv) > MAX_ARGUMENTS:
        raise SandboxConfigurationError("sandbox command has an invalid argument count")
    result = []
    total_bytes = 0
    for value in argv:
        if not isinstance(value, str) or not value or "\x00" in value:
            raise SandboxConfigurationError("sandbox arguments must be nonempty text")
        total_bytes += len(value.encode("utf-8"))
        result.append(value)
    if total_bytes > MAX_ARGUMENT_BYTES:
        raise SandboxConfigurationError("sandbox arguments exceed the size limit")
    return result


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _docker_environment() -> dict[str, str]:
    allowed = {"PATH", "HOME", "DOCKER_CONFIG", "DOCKER_CONTEXT"}
    return {key: value for key, value in os.environ.items() if key in allowed}
