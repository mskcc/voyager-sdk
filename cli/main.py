import json
import os
import functools
import click
import pprint
import getpass
from config import Config
from auth.auth import Authenticator
from voyager_sdk.protocols import ProtocolType
from voyager_sdk.bootstrap import OperatorBootstrapper
from voyager_sdk.logging_config import setup_logging
from voyager_sdk.configuration import OperatorConfiguration
from voyager_sdk.operator.operator_runner import OperatorRunner

from exceptions.auth_exceptions import (
    InvalidCredentialsException,
    FailedToLoginException,
)

config = Config()


def local_only(f):
    """Disallow this command when config.mode is SERVICE."""

    @functools.wraps(f)
    def wrapper(*args, **kwargs):
        if getattr(config, "mode", "LOCAL") == "SERVICE":
            print(config.mode)
            raise click.UsageError(
                f"'{click.get_current_context().command_path}' is not available in SERVICE mode"
            )
        return f(*args, **kwargs)

    return wrapper


@click.command("login")
@local_only
def login():
    """

    :return: list

    """
    if Authenticator.verify():
        print(f"User {config.email} already logged in")
    else:
        while True:
            username = input("Username: ")
            if not username:
                print("Username needs to be specified")
                continue
            password = getpass.getpass("Password: ")
            if not password:
                print("Password needs to be specified")
                continue
            if password and username:
                break
        try:
            Authenticator.login(username, password)
        except InvalidCredentialsException:
            print("Failed to authenticate. Invalid credentials")
        except FailedToLoginException:
            print("Service unavailable.")


@click.command("logout")
@local_only
def logout():
    email = config.email
    config.auth_token = ""
    config.refresh_token = ""
    config.email = ""
    print(f"User {email} logged out")


@click.group("operator")
def operator():
    pass


@operator.command("create")
@local_only
@click.option(
    "--name", required=True, help="Operator class name (example: PipelineXOperator)"
)
@click.option(
    "--pipeline_name", required=True, help="Pipeline name (example: Pipeline 1.0.0)"
)
@click.option("--pipeline_github", required=True, help="Pipeline github repository")
@click.option(
    "--pipeline_github_version",
    required=True,
    help="Pipeline github version (tag or branch)",
)
@click.option(
    "--pipeline_entrypoint", required=True, help="Pipeline script (cwl or nf)"
)
@click.option(
    "--format",
    required=True,
    type=click.Choice(["CWL", "NF"], case_sensitive=False),
    help="Pipeline script format (CWL or NF)",
)
@click.option(
    "--nfcore-template",
    "nfcore_template",
    is_flag=True,
    default=False,
    help="Pipeline follows the nf-core template (inputs parsed from nextflow_schema.json)",
)
def initialize_operator(
    name,
    pipeline_name,
    pipeline_github,
    pipeline_github_version,
    pipeline_entrypoint,
    format,
    nfcore_template,
):
    print(f"Bootstrapping Operator {name} for Pipeline")
    current_dir = os.getcwd()
    format = format.upper() if format else format
    if format == "CWL":
        if nfcore_template:
            print("--nfcore-template is only supported with --format NF")
            return
        pipeline_format = ProtocolType.CWL
    elif format == "NF":
        pipeline_format = ProtocolType.NEXTFLOW
    else:
        exit(1)
    try:
        OperatorBootstrapper.initialize(
            name,
            current_dir,
            pipeline_name,
            pipeline_github,
            pipeline_github_version,
            pipeline_entrypoint,
            pipeline_format,
            nfcore_template,
        )
    except Exception as e:
        print(e)
        exit(1)


@operator.command("run")
@local_only
@click.option("--request-id", help="Run Operator based on metadata key igoRequestId")
@click.option("--pairs", help="Run Operator based on T/N Pairs (path to file)")
@click.option(
    "--run",
    "runs",
    multiple=True,
    help="Run Operator based on previous run id (repeat for multiple: --run ID1 --run ID2)",
)
@click.option("--dry-run", is_flag=True)
def run_operator(request_id, pairs, runs, dry_run):
    current_path = os.getcwd()
    operator_runner = OperatorRunner(current_path)
    run_ids = list(runs)
    jobs = (
        operator_runner.run(request_id, pairs, run_ids)
        if run_ids
        else operator_runner.run(request_id, pairs)
    )
    if dry_run:
        print(json.dumps(jobs, indent=4))
        exit(0)
    else:
        operator_configuration = OperatorConfiguration.load()
        pipeline_id = operator_configuration.pipeline.get("pipeline_id")
        if not pipeline_id:
            print(
                "Need to run voyager-sdk pipeline register before submitting runs to voyager"
            )
            exit(1)
        operator_runner.submit_runs(jobs)


@operator.command("run_production")
@click.option("--operator-class", help="Fully-qualified operator class")
@click.option("--request-id", help="Run Operator based on metadata key igoRequestId")
@click.option("--pairs", help="Run Operator based on T/N Pairs (path to file)")
@click.option(
    "--run",
    "runs",
    multiple=True,
    help="Run Operator based on previous run id (repeat for multiple)",
)
@click.option("--job-group", help="Job Group Id")
@click.option("--job-group-notifier", help="Job Group Notifier Id")
def run_production(
    operator_class, request_id, pairs, runs, job_group, job_group_notifier
):
    """Dump (as JSON on stdout) the jobs Beagle will run. Entrypoint of the packaged operator image."""
    operator_runner = OperatorRunner(os.getcwd())
    run_arguments = list(runs)
    if run_arguments or job_group or job_group_notifier:
        jobs = operator_runner.run_production(
            operator_class,
            request_id,
            pairs,
            run_arguments,
            job_group_id=job_group,
            job_group_notifier_id=job_group_notifier,
        )
    else:
        jobs = operator_runner.run_production(operator_class, request_id, pairs)
    print(json.dumps(jobs, indent=4))


@operator.command("register")
@local_only
@click.option(
    "--wait/--no-wait",
    default=True,
    show_default=True,
    help="Wait until Voyager has built the image",
)
@click.option(
    "--timeout",
    default=3600,
    show_default=True,
    help="Seconds to wait for the image build",
)
def register_operator(wait, timeout):
    """Register the operator (linked to its pipeline) at the current git tag; Voyager then builds its image."""
    current_path = os.getcwd()
    runner = OperatorRunner(current_path)
    operator = runner.register()
    print(
        f"Operator {operator['id']} registered at {operator['version']} with pipelines {operator['pipelines']}, "
        f"image build {operator['status']}"
    )
    if not wait:
        return
    operator = runner.wait_for_build(operator["id"], timeout=timeout)
    print(f"Operator {operator['id']} is READY, image {operator['docker_image_tag']}")


@operator.command("package")
def package_operator():
    current_path = os.getcwd()
    image_id, image_tag = OperatorRunner(current_path).build()
    print(f"Built image {image_tag} ({image_id})")


@click.group("pipeline")
def pipeline():
    pass


@pipeline.command("register")
@local_only
@click.option(
    "--output-file-group-slug",
    help="Output file-group slug. If not specified using default",
)
@click.option(
    "--output-directory", help="Output directory. If not specified using default"
)
def register_pipeline(output_file_group_slug, output_directory):
    current_path = os.getcwd()
    # TODO: Check is pipeline registered and if it is confirm user want to register it again
    pipeline = OperatorRunner(current_path).register_pipeline(
        output_file_group=output_file_group_slug, output_directory=output_directory
    )
    pipeline_id = (
        pipeline.get("pipeline_id")
        if hasattr(pipeline, "get")
        else pipeline.pipeline_id
    )
    print(f"Pipeline successfully registered with id: {pipeline_id}")


@pipeline.command("print-input-schema")
def print_schema():
    with open(os.path.join(".voyager", "inputs.json"), "r") as f:
        inputs = json.load(f)
        pprint.pprint(inputs)


@click.group()
@click.option(
    "-v", "--verbose", count=True, help="Increase log verbosity (-v INFO, -vv DEBUG)"
)
def main(verbose):
    setup_logging(verbose)


if config.mode == "SERVICE":
    # TODO: Add commands for SERVICE mode
    pass
elif config.mode == "LOCAL":
    # TODO: Add commands for LOCAL mode
    pass

main.add_command(login)
main.add_command(logout)
main.add_command(operator)
main.add_command(pipeline)


if __name__ == "__main__":
    main()
