from types import SimpleNamespace
from unittest.mock import Mock

import pytest


def test_job_defaults_validation_and_serialization():
    from voyager_sdk.operator.job import Job

    job = Job(inputs={"x": 1})
    assert job.tags == {}
    assert job.output_metadata == {}
    assert job.to_dict() == {"inputs": {"x": 1}}

    complete = Job(
        inputs={"x": 1},
        name="name",
        tags={"sample": "S1"},
        output_metadata={"kind": "analysis"},
        output_directory="/out",
        app=7,
    )
    assert complete.to_dict() == {
        "inputs": {"x": 1},
        "name": "name",
        "tags": {"sample": "S1"},
        "output_metadata": {"kind": "analysis"},
        "output_directory": "/out",
        "app": 7,
    }
    assert (
        Job.from_dict(
            {
                "inputs": {"x": 2},
                "name": "from",
                "tags": {"a": "b"},
                "output_metadata": {"c": "d"},
                "output_directory": "/tmp",
                "app": 8,
            }
        ).to_dict()["name"]
        == "from"
    )

    with pytest.raises(TypeError, match="Job inputs must be a dict"):
        Job(inputs=["not", "a", "dict"])


def test_operator_base_methods(monkeypatch):
    import voyager_sdk.operator.operator as module

    monkeypatch.setattr(module, "config", SimpleNamespace(default_file_group="group"))
    operator = module.Operator(request_id="REQ", run_ids=["1", "2"], pairing={"x": "y"})
    assert operator.request_id == "REQ"
    assert operator.file_group == "group"
    assert operator.pairing == {"x": "y"}
    assert operator.get_pipeline_id() is None
    assert operator.get_jobs() == []
    assert operator.get_output_metadata() == {}
    assert operator.failed_to_create_job("error") is None
    assert operator.ready_job("pipeline", {}, "job") is None
    assert operator.on_job_fail("run") is None
    assert operator.links_to_files() == {}


def test_operator_get_runs(monkeypatch):
    import voyager_sdk.operator.operator as module

    monkeypatch.setattr(module, "config", SimpleNamespace(default_file_group="group"))
    operator = module.Operator(run_ids=["1", "2"])
    monkeypatch.setattr(
        module.RunRepository,
        "filter",
        Mock(return_value=iter([{"id": "1"}, {"id": "2"}])),
    )
    assert operator.get_runs(status="COMPLETED") == [{"id": "1"}, {"id": "2"}]
    module.RunRepository.filter.assert_called_once_with(
        run_ids=["1", "2"], status="COMPLETED"
    )

    empty = module.Operator()
    assert empty.get_runs() == []
