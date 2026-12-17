import os
import ast
import json
import time
import uuid
import docker
import logging
from git import Repo
from config import Config
from voyager_sdk.configuration import OperatorConfiguration
from voyager_sdk.client.voyager_client import VoyagerClient
from voyager_sdk.operator.job import Job
from voyager_sdk.operator.operator_factory import OperatorFactory
from exceptions.operator_exceptions import (
    MissingArgumentsException,
    OperatorBuildException,
)

config = Config()


class OperatorRunner(object):
    logger = logging.getLogger(__name__)

    BUILD_POLL_INTERVAL = 15

    def __init__(self, path, configuration_path=None):
        """
        path               - the Operator project directory
        configuration_path - its .voyager/config.json; defaults to the one inside `path` (Beagle passes the
                             config of the repository it cloned)
        """
        self.path = path
        self.configuration_path = (
            configuration_path or OperatorConfiguration.config_path(path)
        )
        self.operator_config = OperatorConfiguration.load(self.configuration_path)

    def run(self, request_id=None, pairs=None, runs=None):
        """Dev workflow: load the operator from the project directory and return its jobs."""
        operator = self.operator_config.operator
        operator_path = f"{operator.package_name}.{operator.class_name}"
        file_path = (
            self.path
            + "/"
            + operator.package_name
            + "/"
            + f"{operator.package_name}.py"
        )
        OperatorClass = OperatorFactory.import_operator(operator_path, file_path)
        return self._get_jobs(OperatorClass, request_id, pairs, runs)

    def run_production(
        self,
        request_id=None,
        pairs=None,
        runs=None,
        job_group_id=None,
        job_group_notifier_id=None,
    ):
        """
        Production workflow (inside the packaged image): load the pip-installed operator
        and return the jobs Beagle will submit.
        """
        operator = self.operator_config.operator
        # Generated layout: <package>/<package>.py defines <ClassName>
        class_path = (
            f"{operator.package_name}.{operator.package_name}.{operator.class_name}"
        )
        OperatorClass = OperatorFactory.import_installed_operator(class_path)
        return self._get_jobs(
            OperatorClass,
            request_id,
            pairs,
            runs,
            job_group_id=job_group_id,
            job_group_notifier_id=job_group_notifier_id,
        )

    def _get_jobs(self, OperatorClass, request_id=None, pairs=None, runs=None, **extra):
        pipeline = self.operator_config.pipeline.to_dict()
        if request_id:
            operator_instance = OperatorClass(
                request_id=request_id, pipeline=pipeline, **extra
            )
        elif pairs:
            with open(pairs, "r") as f:
                pairs_dict = json.load(f)
            operator_instance = OperatorClass(
                pairing=pairs_dict, pipeline=pipeline, **extra
            )
        elif runs:
            operator_instance = OperatorClass(
                run_ids=list(runs), pipeline=pipeline, **extra
            )
        else:
            raise MissingArgumentsException(
                "--request-id, --pairs or --run needs to be defined"
            )
        return [self._job_dict(job) for job in operator_instance.get_jobs()]

    @staticmethod
    def _job_dict(job):
        """Jobs may be Job objects or plain dicts (older operators); always return the dict form."""
        return job.to_dict() if isinstance(job, Job) else job

    def register(self):
        repo = Repo(self.path)
        origin = repo.remotes.origin.url
        if origin.startswith("git@"):
            origin = "https://" + origin[4:].replace(":", "/")
        commit = repo.head.commit.hexsha
        repo_tag = None
        for tag in repo.tags:
            if tag.commit.hexsha == commit:
                repo_tag = tag.name
                break
        if not repo_tag:
            raise MissingArgumentsException(
                f"Commit {commit[:8]} has no git tag. Tag it and push the tag (git tag vX.Y.Z && git push origin "
                f"vX.Y.Z): Voyager builds the operator image from GitHub at that tag"
            )
        pipeline_id = self.operator_config.pipeline.pipeline_id
        if not pipeline_id:
            raise MissingArgumentsException(
                "Run `voyager-sdk pipeline register` before registering the operator"
            )
        class_name = self.operator_config.operator.class_name
        operator_id = self.operator_config.operator.operator_id
        # Registering again (e.g. a new tag) updates the same operator; Beagle rebuilds when the version changes
        response = VoyagerClient.register_operator(
            name=class_name,
            version=repo_tag,
            class_name=class_name,
            github_url=origin,
            pipeline_id=pipeline_id,
            operator_id=operator_id,
        )
        self.operator_config.operator.operator_id = response["id"]
        self.operator_config.dump(self.configuration_path)
        return response

    def wait_for_build(self, operator_id, timeout=3600, interval=None):
        """Poll the operator until Beagle has built its image. Returns the operator JSON once READY."""
        interval = interval or self.BUILD_POLL_INTERVAL
        deadline = time.monotonic() + timeout
        while True:
            operator = VoyagerClient.get_operator(operator_id)
            if operator["status"] == "READY":
                return operator
            if operator["status"] == "FAILED":
                raise OperatorBuildException(
                    f"Voyager failed to build the image for operator {operator_id}"
                )
            if time.monotonic() >= deadline:
                raise OperatorBuildException(
                    f"Operator {operator_id} is still {operator['status']} after {timeout}s"
                )
            self.logger.info(
                "Operator %s is %s, waiting for the image build",
                operator_id,
                operator["status"],
            )
            time.sleep(interval)

    def register_pipeline(self, output_directory, output_file_group):
        pipeline = self.operator_config.pipeline
        if not output_file_group:
            output_file_group = VoyagerClient.get_file_group_id(
                config.output_file_group
            )["id"]
        if not output_directory:
            output_directory = config.output_directory
        try:
            response = VoyagerClient.register_pipeline(
                pipeline.pipeline_format,
                pipeline.pipeline_name,
                pipeline.pipeline_link,
                pipeline.pipeline_version,
                pipeline.pipeline_entrypoint,
                pipeline.get("nfcore_template", False),
                output_directory,
                output_file_group,
            )
        except Exception as e:
            raise
        self.operator_config.pipeline.pipeline_id = response["id"]
        self.operator_config.dump(self.configuration_path)
        return self.operator_config.pipeline

    def submit_runs(self, inputs):
        pipeline = self.operator_config.pipeline.pipeline_id
        output_directory = os.path.join(
            config.output_directory, config.email.split("@")[0], f"{str(uuid.uuid4())}"
        )
        pipeline_name = self.operator_config.pipeline.pipeline_name
        for index, job in enumerate(inputs, start=1):
            name = job.get("name") or f"{pipeline_name} Run {index}"
            response = VoyagerClient.run_pipeline(
                name,
                job.get("app") or pipeline,
                job["inputs"],
                job.get("tags") or {},
                job.get("output_directory") or output_directory,
            )
            print(response)

    def build(self, tag=None, persist=None):
        """
        Build the operator image. persist (default: only when no tag is given, i.e. `operator package`) writes the
        image id / tag into .voyager/config.json; Beagle builds with its own tag in a cached checkout and skips it.
        """
        if persist is None:
            persist = tag is None
        if not tag:
            tag = self._default_image_tag()
        client = docker.from_env()
        try:
            image, logs = client.images.build(path=self.path, tag=tag, rm=True)
        except docker.errors.BuildError as e:
            self._log_build_output(e.build_log)
            raise
        self._log_build_output(logs)
        if persist:
            # Remember what was built so it can be found/run later (e.g. OperatorContainerRunner)
            self.operator_config.operator.image_id = image.id
            self.operator_config.operator.image_tag = tag
            self.operator_config.dump(self.configuration_path)
        return image.id, tag

    def _default_image_tag(self):
        """<name>:<version> taken from the setup() call in the project's setup.py."""
        setup_path = os.path.join(self.path, "setup.py")
        name = version = None
        if os.path.exists(setup_path):
            with open(setup_path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and getattr(node.func, "id", getattr(node.func, "attr", None))
                    == "setup"
                ):
                    for kw in node.keywords:
                        if (
                            kw.arg in ("name", "version")
                            and isinstance(kw.value, ast.Constant)
                            and isinstance(kw.value.value, str)
                        ):
                            if kw.arg == "name":
                                name = kw.value.value
                            else:
                                version = kw.value.value
        if not name or not version:
            raise MissingArgumentsException(
                f"Could not read literal name and version from setup() in {setup_path}; pass a tag explicitly"
            )
        return f"{name.lower()}:{version}"

    def _log_build_output(self, logs):
        for line in logs:
            if "stream" in line and line["stream"].strip():
                self.logger.debug(line["stream"].rstrip())
