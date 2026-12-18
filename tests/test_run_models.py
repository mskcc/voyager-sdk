from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from voyager_sdk.run_repository.run import (
    Run,
    RunFile,
    _collect_files,
    _parse_port_value,
    _serialize_port_value,
)


def run_file(name="sample.bam", file_id=None, contents=None):
    return RunFile(
        id=file_id,
        path=f"/data/{name}",
        basename=name,
        size=10,
        contents=contents,
        secondary_files=[
            RunFile(
                id=2 if file_id else None,
                path=f"/data/{name}.bai",
                basename=f"{name}.bai",
            )
        ],
    )


def test_run_file_from_json_round_trip():
    obj = {
        "id": 5,
        "path": "/data/sample.bam",
        "basename": "sample.bam",
        "nameroot": "sample",
        "nameext": ".bam",
        "size": 100,
        "checksum": "abc",
        "secondaryFiles": [
            {"id": 6, "path": "/data/sample.bam.bai", "basename": "sample.bam.bai"}
        ],
        "contents": None,
    }
    file = RunFile.from_json(obj)
    assert file.file_id == 5
    assert file.to_json()["id"] == 5
    assert file.secondary_files[0].file_id == 6
    assert repr(file) == "RunFile(/data/sample.bam)"


@pytest.mark.parametrize(
    ("file", "expected"),
    [
        (
            RunFile(id=5, path="/data/a", basename="a"),
            {"class": "File", "location": "bid://5"},
        ),
        (
            RunFile(path="/data/a", basename="a", contents="hello"),
            {"class": "File", "basename": "a", "contents": "hello"},
        ),
        (
            RunFile(path="/data/a", basename="a"),
            {"class": "File", "location": "juno:///data/a"},
        ),
    ],
)
def test_run_file_to_input(file, expected):
    assert file.to_input() == expected


def test_run_file_to_input_includes_secondary_files():
    secondary = RunFile(id=2, path="/data/a.bai", basename="a.bai")
    file = RunFile(id=1, path="/data/a", basename="a", secondary_files=[secondary])
    assert file.to_input()["secondaryFiles"] == [
        {"class": "File", "location": "bid://2"}
    ]


def test_port_value_parsing_serializing_and_collection():
    obj = {"group": [{"class": "File", "id": 7, "path": "/data/a", "basename": "a"}]}
    parsed = _parse_port_value(obj)
    assert isinstance(parsed["group"][0], RunFile)
    assert _serialize_port_value(parsed)["group"][0]["id"] == 7
    assert _collect_files(parsed) == [parsed["group"][0]]
    assert _parse_port_value("plain") == "plain"
    assert _serialize_port_value(42) == 42
    assert _collect_files(42) == []


def test_run_properties_and_json_round_trip():
    raw = {
        "id": "run-1",
        "name": "My run",
        "status": "COMPLETED",
        "pipeline": {"name": "WGS", "version": "2", "pipeline_type": "CWL"},
        "tags": {"igoRequestId": "REQ-1"},
        "samples": ["S1"],
        "inputs": {
            "reads": {
                "class": "File",
                "id": 1,
                "path": "/data/a.fastq",
                "basename": "a.fastq",
            }
        },
        "outputs": {
            "maf": [
                {"class": "File", "id": 2, "path": "/data/a.maf", "basename": "a.maf"}
            ]
        },
        "output_metadata": {"kind": "analysis"},
        "output_directory": "/out",
        "operator_run": "op-1",
        "job_group": "jg-1",
        "created_date": "2024-01-01",
        "finished_date": "2024-01-02",
    }
    run = Run.from_json(raw)
    assert run.run_id == "run-1"
    assert run.pipeline_name == "WGS"
    assert run.pipeline_version == "2"
    assert run.pipeline_type == "CWL"
    assert run.is_completed
    assert run.request_id == "REQ-1"
    assert run.output("missing", "default") == "default"
    assert run.input("missing", "default") == "default"
    assert str(run) == "run-1: My run COMPLETED"
    assert Run.from_json(run.to_json()).to_json() == run.to_json()


def test_run_output_and_input_file_filters():
    secondary = RunFile(path="/data/a.maf.bai", basename="a.maf.bai")
    maf = RunFile(path="/data/a.maf", basename="a.maf", secondary_files=[secondary])
    txt = RunFile(path="/data/a.txt", basename="a.txt")
    run = Run(
        id="run-2",
        outputs={"maf": maf, "text": [txt]},
        inputs={"reads": {"nested": maf}},
    )
    assert run.output_files(port="maf") == [maf]
    assert run.output_files(pattern="*.maf") == [maf]
    assert run.output_files(pattern="*.txt") == [txt]
    assert run.input_files(port="reads") == [maf]
    assert run.output_files(port="missing") == []


def test_run_repository_filter_chunks_ids(monkeypatch):
    import voyager_sdk.run_repository.run_repository as module

    monkeypatch.setattr(
        module, "config", SimpleNamespace(base_url="https://voyager.example/")
    )
    iterator = Mock(return_value=iter([]))
    monkeypatch.setattr(module, "VoyagerAPIIterator", iterator)
    run_ids = [str(i) for i in range(51)]
    result = list(
        module.RunRepository.filter(run_ids=run_ids, status="COMPLETED", per_page=25)
    )
    assert iterator.call_count == 2
    assert "run_ids" in iterator.call_args_list[0].args[1]
    assert result == []


def test_run_repository_filter_without_selector(monkeypatch):
    from voyager_sdk.run_repository.run_repository import RunRepository

    with pytest.raises(ValueError, match="Specify run_ids"):
        RunRepository.filter()


def test_run_repository_filter_operator_and_job_groups(monkeypatch):
    import voyager_sdk.run_repository.run_repository as module

    monkeypatch.setattr(
        module, "config", SimpleNamespace(base_url="https://voyager.example/")
    )
    iterator = Mock()
    monkeypatch.setattr(module, "VoyagerAPIIterator", iterator)
    module.RunRepository.filter(operator_run=9, job_groups=[1, 2], status="FAILED")
    iterator.assert_called_once_with(
        "https://voyager.example/v0/run/sdk/runs/",
        {"operator_run": "9", "job_groups": "1,2", "status": "FAILED"},
        module.Run,
        per_page=10,
    )


@pytest.mark.parametrize("auth_type", ["JWT", "SERVICE"])
def test_run_repository_authorization(monkeypatch, auth_type):
    import voyager_sdk.run_repository.run_repository as module

    config = SimpleNamespace(
        base_url="https://voyager.example/",
        auth_token="jwt",
        service_token="service",
        mode=auth_type,
    )
    monkeypatch.setattr(module, "config", config)
    monkeypatch.setattr(
        module.Authenticator,
        "get_auth",
        Mock(return_value={"type": auth_type}),
    )
    headers = module.RunRepository._authorization()
    assert headers["Authorization"].endswith("jwt" if auth_type == "JWT" else "service")


def test_run_repository_get(monkeypatch):
    import voyager_sdk.run_repository.run_repository as module

    monkeypatch.setattr(
        module, "config", SimpleNamespace(base_url="https://voyager.example/")
    )
    monkeypatch.setattr(
        module.RunRepository,
        "_authorization",
        Mock(return_value={"Authorization": "Token x"}),
    )
    response = Mock()
    response.json.return_value = {"id": "run-1", "status": "COMPLETED"}
    monkeypatch.setattr(module.requests, "get", Mock(return_value=response))

    run = module.RunRepository.get("run-1")

    assert run.run_id == "run-1"
    response.raise_for_status.assert_called_once_with()
