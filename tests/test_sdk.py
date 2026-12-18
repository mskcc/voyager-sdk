import json
from unittest.mock import Mock

import pytest

from exceptions.operator_exceptions import OperatorNotFoundException


def test_file_json_round_trip():
    from voyager_sdk.file_repository.file import File

    data = {
        "id": 42,
        "path": "/data/sample.bam",
        "file_name": "sample.bam",
        "file_type": "BAM",
        "file_group": "group",
        "size": 123,
        "user": "user",
        "checksum": "abc",
        "redacted": False,
        "metadata": {"sample": "S1"},
        "created_date": "2024-01-01",
        "modified_date": "2024-01-02",
    }
    file = File.from_json(data)
    assert file.to_json() == {**data, "id": "42"}
    assert str(file) == "42: /data/sample.bam group"


def test_operator_configuration_load_and_dump(tmp_path, monkeypatch):
    from voyager_sdk.configuration import OperatorConfiguration

    config_dir = tmp_path / ".voyager"
    config_dir.mkdir()
    config_path = config_dir / "config.json"
    input_path = config_dir / "inputs.json"
    monkeypatch.setattr(OperatorConfiguration, "config_path", lambda: str(config_path))
    monkeypatch.setattr(
        OperatorConfiguration, "input_schema_path", lambda: str(input_path)
    )
    with pytest.raises(OperatorNotFoundException):
        OperatorConfiguration.load()

    config_path.write_text(
        json.dumps({"pipeline": {"pipeline_id": None}, "operator": {}})
    )
    input_path.write_text(json.dumps([{"id": "sample"}]))
    config = OperatorConfiguration.load()
    assert config.input_schema == [{"id": "sample"}]
    config.pipeline["pipeline_id"] = 12
    config.dump()
    assert json.loads(config_path.read_text())["pipeline"]["pipeline_id"] == 12


def test_nextflow_schema_builds_samplesheet_template(tmp_path):
    from voyager_sdk.protocols.nextflow.pipeline.nextflow_resolver import (
        NextflowResolver,
    )

    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "schema_samples.json").write_text(
        json.dumps({"items": {"properties": {"sample": {"format": "string"}}}})
    )
    schema = {
        "definitions": {
            "reference_genome_options": {
                "properties": {"genome": {"format": "string"}}
            },
            "input_output_options": {
                "properties": {
                    "samples": {
                        "format": "file-path",
                        "schema": "assets/schema_samples.json",
                        "mimetype": "text/tsv",
                    }
                }
            },
        }
    }
    resolver = NextflowResolver("https://github.com/org/pipeline", "main.nf")
    assert resolver.schemas2template(schema, str(tmp_path)) == [
        {"id": "genome", "schema": {"type": "string"}},
        {
            "id": "samples",
            "schema": {"items": {"fields": [{"id": "sample", "type": "string"}]}},
            "template": "sample\n{{#samples}}\n{{sample}}\n{{/samples}}",
            "extension": ".tsv",
        },
    ]


def test_cli_help():
    from click.testing import CliRunner
    from cli.main import main

    result = CliRunner().invoke(main, ["--help"])
    assert result.exit_code == 0, result.output
    assert all(
        command in result.output for command in ("login", "operator", "pipeline")
    )


def test_bootstrap_creates_project(tmp_path, monkeypatch):
    from voyager_sdk.bootstrap.operator_bootstrapper import OperatorBootstrapper
    from voyager_sdk.protocols import ProtocolType

    resolve = Mock(return_value={"inputs": [{"id": "sample"}]})
    monkeypatch.setattr(
        "voyager_sdk.bootstrap.operator_bootstrapper.PipelineCache.get_pipeline",
        resolve,
    )
    OperatorBootstrapper.initialize(
        "SampleOperator",
        str(tmp_path),
        "sample",
        "https://example/repo",
        "v1",
        "main.cwl",
        ProtocolType.CWL,
    )
    project = tmp_path / "sample-operator"
    config = json.loads((project / ".voyager" / "config.json").read_text())
    assert config["operator"]["class_name"] == "SampleOperator"
    assert config["pipeline"]["pipeline_entrypoint"] == "main.cwl"
    assert json.loads((project / ".voyager" / "inputs.json").read_text()) == [
        {"id": "sample"}
    ]
    assert (
        "class SampleOperator(Operator):"
        in (project / "sample_operator" / "sample_operator.py").read_text()
    )
    assert (project / "setup.py").is_file()
    resolve.assert_called_once_with(
        ProtocolType.CWL, "https://example/repo", "v1", "main.cwl", False
    )


def test_operator_runner_passes_request_to_operator(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from voyager_sdk.operator.operator_runner import OperatorRunner
    from exceptions.operator_exceptions import MissingArgumentsException

    operator_config = SimpleNamespace(
        operator={"package_name": "sample_operator", "class_name": "SampleOperator"},
        pipeline={"pipeline_id": 1},
    )
    monkeypatch.setattr(
        "voyager_sdk.operator.operator_runner.OperatorConfiguration.load",
        Mock(return_value=operator_config),
    )
    operator_class = Mock(
        return_value=Mock(get_jobs=Mock(return_value=[{"name": "job"}]))
    )
    importer = Mock(return_value=operator_class)
    monkeypatch.setattr(
        "voyager_sdk.operator.operator_runner.OperatorFactory.import_operator", importer
    )
    runner = OperatorRunner(str(tmp_path))
    assert runner.run(request_id="request-1") == [{"name": "job"}]
    operator_class.assert_called_once_with(
        request_id="request-1", pipeline={"pipeline_id": 1}
    )
    importer.assert_called_with(
        "sample_operator.SampleOperator",
        str(tmp_path / "sample_operator" / "sample_operator.py"),
    )
    with pytest.raises(MissingArgumentsException):
        runner.run()


def test_config_defaults_and_persistence(tmp_path, monkeypatch):
    from config import Config

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("VOYAGER_URL", "https://voyager.example/")
    monkeypatch.setattr(Config, "_instance", None)
    config = Config()
    assert config.base_url == "https://voyager.example/"
    assert (tmp_path / ".voyagersdk" / "pipelines").is_dir()
    config.email = "user@example"
    assert (
        json.loads((tmp_path / ".voyagersdk" / "config.json").read_text())["email"]
        == "user@example"
    )
    monkeypatch.setattr(Config, "_instance", None)
    reloaded = Config()
    assert reloaded.email == "user@example"
    with pytest.raises(AttributeError, match="not found"):
        _ = reloaded.unknown_setting
    with pytest.raises(AttributeError, match="Cannot delete"):
        del reloaded.email
