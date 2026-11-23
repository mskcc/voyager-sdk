import os
import json
import uuid
import docker
import logging
from git import Repo
from config import Config
from voyager_sdk.configuration import OperatorConfiguration
from voyager_sdk.client.voyager_client import VoyagerClient
from voyager_sdk.operator.operator_factory import OperatorFactory
from exceptions.operator_exceptions import MissingArgumentsException

config = Config()


class OperatorRunner(object):
    logger = logging.getLogger(__name__)

    def __init__(self, path):
        self.path = path
        self.operator_config = OperatorConfiguration.load()

    def run(self, request_id=None, pairs=None, runs=None):
        """Dev workflow: load the operator from the project directory and return its jobs."""
        operator = self.operator_config.operator
        operator_path = f"{operator.package_name}.{operator.class_name}"
        file_path = self.path + "/" + operator.package_name + "/" + f"{operator.package_name}.py"
        OperatorClass = OperatorFactory.import_operator(operator_path, file_path)
        return self._get_jobs(OperatorClass, request_id, pairs, runs)

    def run_production(self, request_id=None, pairs=None, runs=None, job_group_id=None, job_group_notifier_id=None):
        """
        Production workflow (inside the packaged image): load the pip-installed operator
        and return the jobs Beagle will submit.
        """
        operator = self.operator_config.operator
        # Generated layout: <package>/<package>.py defines <ClassName>
        class_path = f"{operator.package_name}.{operator.package_name}.{operator.class_name}"
        OperatorClass = OperatorFactory.import_installed_operator(class_path)
        return self._get_jobs(OperatorClass, request_id, pairs, runs,
                              job_group_id=job_group_id, job_group_notifier_id=job_group_notifier_id)

    def _get_jobs(self, OperatorClass, request_id=None, pairs=None, runs=None, **extra):
        pipeline = self.operator_config.pipeline.to_dict()
        if request_id:
            operator_instance = OperatorClass(request_id=request_id, pipeline=pipeline, **extra)
        elif pairs:
            with open(pairs, "r") as f:
                pairs_dict = json.load(f)
            operator_instance = OperatorClass(pairing=pairs_dict, pipeline=pipeline, **extra)
        elif runs:
            operator_instance = OperatorClass(run_ids=list(runs), pipeline=pipeline, **extra)
        else:
            raise MissingArgumentsException("--request-id, --pairs or --run needs to be defined")
        return operator_instance.get_jobs()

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
            # Can't register operator without github tag
            raise
        class_name = self.operator_config.operator.class_name
        package_name = self.operator_config.operator.package_name
        github_link = origin
        version = repo_tag
        pipeline_id = self.operator_config.pipeline.pipeline_id
        try:
            response = VoyagerClient.register_operator(class_name, version, class_name, package_name, github_link,
                                                       pipeline_id)
        except Exception as e:
            raise
        self.operator_config.operator.operator_id = response["id"]
        self.operator_config.dump()
        return self.operator_config.operator


    def register_pipeline(self, output_directory, output_file_group):
        pipeline = self.operator_config.pipeline
        if not output_file_group:
            output_file_group = VoyagerClient.get_file_group_id(config.output_file_group)["id"]
        if not output_directory:
            output_directory = config.output_directory
        try:
            response = VoyagerClient.register_pipeline(pipeline.pipeline_format,
                                                       pipeline.pipeline_name,
                                                       pipeline.pipeline_link,
                                                       pipeline.pipeline_version,
                                                       pipeline.pipeline_entrypoint,
                                                       output_directory,
                                                       output_file_group
                                                       )
        except Exception as e:
            raise
        self.operator_config.pipeline.pipeline_id = response["id"]
        self.operator_config.dump()
        return self.operator_config.pipeline

    def submit_runs(self, inputs):
        pipeline = self.operator_config.pipeline.pipeline_id
        output_directory = os.path.join(config.output_directory, config.email.split("@")[0], f"{str(uuid.uuid4())}")
        for input_json in inputs:
            response = VoyagerClient.run_pipeline(input_json["name"], pipeline, input_json["inputs"], input_json.get("tags", {}), output_directory)
            print(response)

    def build(self, tag=None):
        if not tag:
            tag = f"{self.operator_config.operator.package_name.lower()}:latest"
        client = docker.from_env()
        try:
            image, logs = client.images.build(path=self.path, tag=tag, rm=True)
        except docker.errors.BuildError as e:
            self._log_build_output(e.build_log)
            raise
        self._log_build_output(logs)
        return image.id, image.tags[0]

    def _log_build_output(self, logs):
        for line in logs:
            if "stream" in line and line["stream"].strip():
                self.logger.debug(line["stream"].rstrip())
