from __future__ import annotations

import uuid

import pytest
from docker.errors import NotFound

from control_center.config import get_settings
from control_center.executor import DockerRunManager, ExecutorRunRequest


class _Volumes:
    def get(self, _name):
        raise NotFound("missing")

    def create(self, name):
        return object()


class _Containers:
    def __init__(self) -> None:
        self.command = ""
        self.environment: dict[str, str] = {}
        self.kwargs: dict = {}

    def run(self, _image, **kwargs):
        self.kwargs = kwargs
        self.command = kwargs["command"][2]
        self.environment = kwargs["environment"]
        return type("Container", (), {"id": "fake-container"})()


class _Client:
    def __init__(self) -> None:
        self.volumes = _Volumes()
        self.containers = _Containers()


def _payload(**overrides) -> ExecutorRunRequest:
    values = {
        "run_id": uuid.uuid4(),
        "capability_token": "x" * 32,
        "repository_url": "https://x-access-token@github.com/example/private.git",
        "clone_token": "test-token",
        "clone_branch": "main",
    }
    values.update(overrides)
    return ExecutorRunRequest(**values)


def test_executor_clone_uses_inline_credential_helper_without_noexec_tmp_script() -> None:
    manager = DockerRunManager()
    manager._client = _Client()
    manager.create_run(_payload())
    command = manager.client.containers.command
    environment = manager.client.containers.environment

    assert "/tmp/askpass.sh" not in command
    assert "git clone --depth 50" in command
    assert environment["GIT_CONFIG_KEY_0"] == "credential.helper"
    assert environment["GIT_CONFIG_VALUE_0"] == ""
    assert environment["GIT_CONFIG_KEY_1"] == "credential.helper"
    assert "CLONE_TOKEN" in environment["GIT_CONFIG_VALUE_1"]
    assert environment["PYAGENT_MAX_ITERATIONS"] == str(get_settings().pyagent_max_iterations)


def test_executor_resume_checks_out_fetched_head() -> None:
    manager = DockerRunManager()
    manager._client = _Client()
    manager.create_run(_payload(branch="agent/1-existing", resume_branch=True))
    command = manager.client.containers.command

    assert 'git -C /work/repo fetch origin "$CHECKOUT_BRANCH"' in command
    assert 'git -C /work/repo checkout -B "$CHECKOUT_BRANCH" FETCH_HEAD' in command
    assert '"origin/$CHECKOUT_BRANCH"' not in command


def test_executor_container_has_no_host_control_or_writable_system_paths() -> None:
    manager = DockerRunManager()
    manager._client = _Client()
    manager.create_run(_payload())
    kwargs = manager.client.containers.kwargs

    assert kwargs["user"] == "10001:10001"
    assert kwargs["read_only"] is True
    assert kwargs["cap_drop"] == ["ALL"]
    assert kwargs["security_opt"] == ["no-new-privileges:true"]
    assert not kwargs.get("privileged", False)
    assert "noexec" in kwargs["tmpfs"]["/tmp"]
    assert "nosuid" in kwargs["tmpfs"]["/tmp"]
    assert "nodev" in kwargs["tmpfs"]["/tmp"]
    assert "noexec" in kwargs["tmpfs"]["/data/pyagent"]
    assert kwargs["pids_limit"] == get_settings().agent_run_pids_limit
    assert kwargs["mem_limit"] == get_settings().agent_run_memory
    assert "/var/run/docker.sock" not in str(kwargs["volumes"])


@pytest.mark.parametrize("branch", ["agent/../main", "/absolute", "trailing/"])
def test_executor_rejects_unsafe_branch_names(branch: str) -> None:
    with pytest.raises(ValueError):
        _payload(branch=branch)
