import json
import os
from unittest.mock import Mock

import pytest

from exceptions.operator_exceptions import (
    MissingArgumentsException,
    OperatorContainerException,
)


@pytest.fixture
def module():
    import voyager_sdk.operator.container_runner as container_module

    return container_module


def fake_client(container):
    client = Mock()
    client.containers.create.return_value = container
    return client


def test_get_jobs_requires_selector(module):
    runner = module.OperatorContainerRunner(
        "operator:latest", config={}, docker_client=Mock()
    )
    with pytest.raises(MissingArgumentsException):
        runner.get_jobs()


def test_reserved_mount_is_rejected(module):
    with pytest.raises(MissingArgumentsException):
        module.OperatorContainerRunner(
            "operator:latest",
            config={},
            volumes={
                "/host/config": {
                    "bind": module.CONTAINER_CONFIG_PATH,
                    "mode": "ro",
                }
            },
        )


def test_get_jobs_builds_command_and_volume_mounts(module, tmp_path, monkeypatch):
    container = Mock()
    container.wait.return_value = {"StatusCode": 0}
    container.logs.side_effect = [b'[{"name":"run","inputs":{}}]', b""]
    runner = module.OperatorContainerRunner(
        "operator:latest",
        config={"pipeline_cache": "/old", "token": "secret"},
        environment={"MODE": "test"},
        network_mode="host",
        docker_client=fake_client(container),
    )
    monkeypatch.setattr(
        module.tempfile, "TemporaryDirectory", lambda **kwargs: tmp_path
    )

    result = runner.get_jobs(
        request_id="REQ-1",
        pairs={"pairs": [{"tumor": "T"}]},
        runs=["run-1", "run-2"],
        job_group_id=12,
        job_group_notifier_id=34,
    )

    assert result == [{"name": "run", "inputs": {}}]
    create_kwargs = runner.client.containers.create.call_args.kwargs
    assert create_kwargs["network_mode"] == "host"
    assert create_kwargs["environment"] == {"MODE": "test"}
    assert (
        create_kwargs["volumes"][os.path.join(str(tmp_path), "pairs.json")]["bind"]
        == module.CONTAINER_PAIRS_PATH
    )
    command = create_kwargs["command"]
    assert command[:4] == ["operator", "run_production", "--request-id", "REQ-1"]
    assert "--pairs" in command
    assert "--run" in command
    assert "--job-group" in command
    assert "--job-group-notifier" in command
    container.start.assert_called_once_with()
    container.remove.assert_called_once_with(force=True)


def test_pairs_path_is_used_as_is(module):
    path = os.path.abspath("pairs.json")
    assert module.OperatorContainerRunner._pairs_file(path, "/tmp") == path


def test_container_config_loads_file_and_rewrites_cache(module, tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"mode": "SERVICE", "pipeline_cache": "/old"}))
    runner = module.OperatorContainerRunner(
        "operator:latest", config_path=str(path), docker_client=Mock()
    )
    config = runner._container_config()
    assert config["mode"] == "SERVICE"
    assert config["pipeline_cache"] == module.CONTAINER_PIPELINE_CACHE


def test_container_nonzero_exit_raises(module):
    container = Mock()
    container.wait.return_value = {"StatusCode": 17}
    container.logs.side_effect = [b"stdout", b"container error"]
    runner = module.OperatorContainerRunner(
        "operator:latest", config={}, docker_client=fake_client(container)
    )

    with pytest.raises(OperatorContainerException) as exc:
        runner.get_jobs(request_id="REQ")

    assert exc.value.exit_code == 17
    assert exc.value.stderr == "container error"


def test_container_invalid_json_raises(module):
    container = Mock()
    container.wait.return_value = {"StatusCode": 0}
    container.logs.side_effect = [b"not-json", b""]
    runner = module.OperatorContainerRunner(
        "operator:latest", config={}, docker_client=fake_client(container)
    )

    with pytest.raises(OperatorContainerException, match="did not return valid JSON"):
        runner.get_jobs(request_id="REQ")


def test_container_wait_timeout_raises(module):
    container = Mock()
    container.wait.side_effect = TimeoutError("slow")
    runner = module.OperatorContainerRunner(
        "operator:latest", config={}, timeout=3, docker_client=fake_client(container)
    )

    with pytest.raises(OperatorContainerException, match="did not finish in 3s"):
        runner.get_jobs(request_id="REQ")
