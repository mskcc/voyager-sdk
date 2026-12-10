import json
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
import requests


@pytest.fixture
def runner(monkeypatch, tmp_path):
    import voyager_sdk.operator.operator_runner as module

    pipeline = {
        "pipeline_id": 7,
        "pipeline_format": "CWL",
        "pipeline_name": "pipeline",
        "pipeline_link": "https://example/repo",
        "pipeline_version": "v1",
        "pipeline_entrypoint": "main.cwl",
    }
    operator_config = SimpleNamespace(
        operator={"package_name": "sample_operator", "class_name": "SampleOperator"},
        pipeline=pipeline,
        dump=Mock(),
    )
    monkeypatch.setattr(
        module.OperatorConfiguration, "load", Mock(return_value=operator_config)
    )
    monkeypatch.setattr(
        module,
        "config",
        SimpleNamespace(
            output_directory="/out", output_file_group="group", email="user@example"
        ),
    )
    return module, module.OperatorRunner(str(tmp_path))


@pytest.mark.parametrize("production", [False, True])
@pytest.mark.parametrize("use_pairs", [False, True])
def test_run_passes_inputs_to_imported_operator(
    runner, monkeypatch, tmp_path, production, use_pairs
):
    module, instance = runner
    jobs = [{"name": "sample", "inputs": {"sample": "S1"}}]
    operator_class = Mock(return_value=Mock(get_jobs=Mock(return_value=jobs)))
    importer = Mock(return_value=operator_class)
    method = "import_installed_operator" if production else "import_operator"
    monkeypatch.setattr(module.OperatorFactory, method, importer)
    if use_pairs:
        pairs = {"pairs": [{"tumor": "T", "normal": "N"}]}
        path = tmp_path / "pairs.json"
        path.write_text(json.dumps(pairs))
        arguments = {"pairs": str(path)}
        expected = {"pairs": pairs}
    else:
        arguments = {"request_id": "request-1"}
        expected = {"request_id": "request-1"}

    if production:
        result = instance.run_production("sample_operator.SampleOperator", **arguments)
        importer.assert_called_once_with("sample_operator.SampleOperator")
    else:
        result = instance.run(**arguments)
        importer.assert_called_once_with(
            "sample_operator.SampleOperator",
            str(tmp_path / "sample_operator" / "sample_operator.py"),
        )

    assert result == jobs
    operator_class.assert_called_once_with(
        **expected, pipeline=instance.operator_config.pipeline
    )


@pytest.mark.parametrize("explicit_output", [False, True])
def test_register_pipeline_saves_id_and_resolves_defaults(
    runner, monkeypatch, explicit_output
):
    module, instance = runner
    register = Mock(return_value={"id": 19})
    group = Mock(return_value={"id": 3})
    monkeypatch.setattr(module.VoyagerClient, "register_pipeline", register)
    monkeypatch.setattr(module.VoyagerClient, "get_file_group_id", group)
    directory = "/custom" if explicit_output else None
    file_group = 5 if explicit_output else None

    result = instance.register_pipeline(directory, file_group)

    register.assert_called_once_with(
        "CWL",
        "pipeline",
        "https://example/repo",
        "v1",
        "main.cwl",
        "/custom" if explicit_output else "/out",
        5 if explicit_output else 3,
        False,
    )
    assert result["pipeline_id"] == 19
    instance.operator_config.dump.assert_called_once_with()
    if explicit_output:
        group.assert_not_called()
    else:
        group.assert_called_once_with("group")


def test_registration_failure_does_not_save_configuration(runner, monkeypatch):
    module, instance = runner
    monkeypatch.setattr(
        module.VoyagerClient,
        "register_pipeline",
        Mock(side_effect=requests.HTTPError("unavailable")),
    )
    with pytest.raises(requests.HTTPError):
        instance.register_pipeline("/out", 3)
    assert instance.operator_config.pipeline["pipeline_id"] == 7
    instance.operator_config.dump.assert_not_called()


def test_submit_runs_shares_output_directory_and_defaults_tags(runner, monkeypatch):
    module, instance = runner
    submit = Mock()
    monkeypatch.setattr(module.VoyagerClient, "run_pipeline", submit)
    monkeypatch.setattr(module.uuid, "uuid4", Mock(return_value="run-id"))

    instance.submit_runs(
        [
            {"name": "one", "inputs": {"x": 1}},
            {"name": "two", "inputs": {"x": 2}, "tags": {"sample": "S2"}},
        ]
    )

    assert submit.call_args_list == [
        call("one", 7, {"x": 1}, {}, "/out/user/run-id"),
        call("two", 7, {"x": 2}, {"sample": "S2"}, "/out/user/run-id"),
    ]


def test_submit_runs_propagates_http_failure(runner, monkeypatch):
    module, instance = runner
    submit = Mock(side_effect=requests.HTTPError("unavailable"))
    monkeypatch.setattr(module.VoyagerClient, "run_pipeline", submit)
    with pytest.raises(requests.HTTPError):
        instance.submit_runs(
            [{"name": "one", "inputs": {}}, {"name": "two", "inputs": {}}]
        )
    assert submit.call_count == 1


@pytest.mark.parametrize(
    "origin",
    ["git@github.com:org/operator.git", "https://github.com/org/operator.git"],
)
def test_register_uses_matching_tag_and_propagates_failure(runner, monkeypatch, origin):
    module, instance = runner
    repo = SimpleNamespace(
        remotes=SimpleNamespace(origin=SimpleNamespace(url=origin)),
        head=SimpleNamespace(commit=SimpleNamespace(hexsha="current-commit")),
        tags=[
            SimpleNamespace(name="v0", commit=SimpleNamespace(hexsha="old-commit")),
            SimpleNamespace(name="v1", commit=SimpleNamespace(hexsha="current-commit")),
        ],
    )
    repository = Mock(return_value=repo)
    register = Mock(side_effect=requests.HTTPError("unavailable"))
    monkeypatch.setattr(module, "Repo", repository)
    monkeypatch.setattr(module.VoyagerClient, "register_operator", register)

    with pytest.raises(requests.HTTPError):
        instance.register()

    repository.assert_called_once_with(instance.path)
    register.assert_called_once_with(
        "SampleOperator",
        "v1",
        "SampleOperator",
        "sample_operator",
        "https://github.com/org/operator.git",
        7,
    )
    instance.operator_config.dump.assert_not_called()
