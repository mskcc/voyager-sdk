import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from click.testing import CliRunner

from exceptions.auth_exceptions import (
    FailedToLoginException,
    InvalidCredentialsException,
)


@pytest.fixture
def cli(monkeypatch, tmp_path):
    import cli.main as module

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        module,
        "config",
        SimpleNamespace(
            email="user@example", auth_token="access", refresh_token="refresh"
        ),
    )
    return module, CliRunner()


def test_login_uses_existing_session(cli, monkeypatch):
    module, runner = cli
    monkeypatch.setattr(module.Authenticator, "verify", Mock(return_value=True))
    login = Mock()
    monkeypatch.setattr(module.Authenticator, "login", login)

    result = runner.invoke(module.main, ["login"])

    assert result.exit_code == 0, result.output
    assert "User user@example already logged in" in result.output
    login.assert_not_called()


def test_login_reprompts_for_empty_credentials(cli, monkeypatch):
    module, runner = cli
    monkeypatch.setattr(module.Authenticator, "verify", Mock(return_value=False))
    password = Mock(side_effect=["", "password"])
    monkeypatch.setattr(module.getpass, "getpass", password)
    login = Mock()
    monkeypatch.setattr(module.Authenticator, "login", login)

    result = runner.invoke(module.main, ["login"], input="\nuser\nuser\n")

    assert result.exit_code == 0, result.output
    assert "Username needs to be specified" in result.output
    assert "Password needs to be specified" in result.output
    login.assert_called_once_with("user", "password")


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (InvalidCredentialsException, "Invalid credentials"),
        (FailedToLoginException, "Service unavailable"),
    ],
)
def test_login_reports_authentication_failure(cli, monkeypatch, error, message):
    module, runner = cli
    monkeypatch.setattr(module.Authenticator, "verify", Mock(return_value=False))
    monkeypatch.setattr(module.getpass, "getpass", Mock(return_value="password"))
    monkeypatch.setattr(module.Authenticator, "login", Mock(side_effect=error))

    result = runner.invoke(module.main, ["login"], input="user\n")

    assert message in result.output


def test_logout_clears_credentials(cli):
    module, runner = cli
    result = runner.invoke(module.main, ["logout"])
    assert result.exit_code == 0, result.output
    assert "User user@example logged out" in result.output
    assert (
        module.config.email,
        module.config.auth_token,
        module.config.refresh_token,
    ) == (
        "",
        "",
        "",
    )


@pytest.mark.parametrize("pipeline_format", ["CWL", "NF"])
def test_create_operator_passes_options_to_bootstrap(
    cli, monkeypatch, tmp_path, pipeline_format
):
    module, runner = cli
    initialize = Mock()
    monkeypatch.setattr(module.OperatorBootstrapper, "initialize", initialize)

    result = runner.invoke(
        module.main,
        [
            "operator",
            "create",
            "--name",
            "SampleOperator",
            "--pipeline_name",
            "pipeline",
            "--pipeline_github",
            "https://example/repo",
            "--pipeline_github_version",
            "v1",
            "--pipeline_entrypoint",
            "main",
            "--format",
            pipeline_format,
        ],
    )

    assert result.exit_code == 0, result.output
    expected_format = (
        module.ProtocolType.CWL
        if pipeline_format == "CWL"
        else module.ProtocolType.NEXTFLOW
    )
    initialize.assert_called_once_with(
        "SampleOperator",
        str(tmp_path),
        "pipeline",
        "https://example/repo",
        "v1",
        "main",
        expected_format,
        False,
    )


@pytest.mark.parametrize(
    ("dry_run", "pipeline_id", "exit_code"),
    [(True, None, 0), (False, None, 1), (False, 7, 0)],
)
def test_run_submits_only_registered_non_dry_run_jobs(
    cli, monkeypatch, tmp_path, dry_run, pipeline_id, exit_code
):
    module, runner = cli
    jobs = [{"name": "sample", "inputs": {"x": 1}}]
    operator = Mock()
    operator.run.return_value = jobs
    constructor = Mock(return_value=operator)
    monkeypatch.setattr(module, "OperatorRunner", constructor)
    load = Mock(return_value=SimpleNamespace(pipeline={"pipeline_id": pipeline_id}))
    monkeypatch.setattr(module.OperatorConfiguration, "load", load)
    args = ["operator", "run", "--request-id", "request-1"]
    if dry_run:
        args.append("--dry-run")

    result = runner.invoke(module.main, args)

    assert result.exit_code == exit_code, result.output
    constructor.assert_called_once_with(str(tmp_path))
    operator.run.assert_called_once_with("request-1", None)
    if dry_run:
        assert json.loads(result.output) == jobs
        load.assert_not_called()
    elif pipeline_id is None:
        assert "pipeline register" in result.output
    if not dry_run and pipeline_id:
        operator.submit_runs.assert_called_once_with(jobs)
    else:
        operator.submit_runs.assert_not_called()


def test_pipeline_registration_passes_output_options(cli, monkeypatch, tmp_path):
    module, runner = cli
    operator = Mock()
    operator.register_pipeline.return_value = {"pipeline_id": 7}
    constructor = Mock(return_value=operator)
    monkeypatch.setattr(module, "OperatorRunner", constructor)

    result = runner.invoke(
        module.main,
        [
            "pipeline",
            "register",
            "--output-file-group-slug",
            "group",
            "--output-directory",
            "/out",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "successfully registered with id: 7" in result.output
    constructor.assert_called_once_with(str(tmp_path))
    operator.register_pipeline.assert_called_once_with(
        output_file_group="group", output_directory="/out"
    )


def test_print_input_schema_reads_project_file(cli, tmp_path):
    module, runner = cli
    config_dir = tmp_path / ".voyager"
    config_dir.mkdir()
    (config_dir / "inputs.json").write_text(json.dumps({"sample": "string"}))

    result = runner.invoke(module.main, ["pipeline", "print-input-schema"])

    assert result.exit_code == 0, result.output
    assert "'sample': 'string'" in result.output


def test_production_run_prints_jobs(cli, monkeypatch):
    module, runner = cli
    load = Mock()
    monkeypatch.setattr(module.OperatorConfiguration, "load", load)
    operator = Mock()
    jobs = [{"name": "sample", "inputs": {"sample": "S1"}}]
    operator.run_production.return_value = jobs
    monkeypatch.setattr(module, "OperatorRunner", Mock(return_value=operator))

    result = runner.invoke(
        module.main,
        [
            "operator",
            "run_production",
            "--operator-class",
            "sample.SampleOperator",
            "--request-id",
            "request-1",
        ],
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == jobs
    operator.run_production.assert_called_once_with(
        "sample.SampleOperator", "request-1", None
    )
    operator.submit_runs.assert_not_called()
