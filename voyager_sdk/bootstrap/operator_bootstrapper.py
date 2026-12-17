import os
import re
import json
import shutil
from pathlib import Path
from string import Template
from importlib.resources import files, as_file
from voyager_sdk.configuration import OperatorConfiguration, PipelineConfig, OperatorConfig
from voyager_sdk.protocols.pipeline_cache import PipelineCache


OPERATOR_TEMPLATE = Template(
    '''\
from voyager_sdk.operator.operator import Operator
from voyager_sdk.operator.job import Job
from voyager_sdk.file_repository import FileRepository
from voyager_sdk.protocols.processors.file_processor import FileProcessor


class $operator_name(Operator):
    """Operator class for the SDK"""

    def __init__(
            self,
            request_id=None,
            run_ids=None,
            pipeline=None,
            pairing=None,
            output_directory_prefix=None,
            file_group=None,
            job_group_id=None,
            job_group_notifier_id=None,
            **kwargs):
        """
        request_id: metadata key:igoRequestId
        run_ids: ids of previous runs
        pipeline: {
            "pipeline_format": "",
            "pipeline_link": "",
            "pipeline_version: "",
            "pipeline_entrypoint": ""
        },
        file_group: file_group_id
        """
        super().__init__(
            request_id=request_id,
            run_ids=run_ids or [],
            pipeline=pipeline,
            pairing=pairing,
            output_directory_prefix=output_directory_prefix,
            file_group=file_group,
            job_group_id=job_group_id,
            job_group_notifier_id=job_group_notifier_id,
            **kwargs)


    def get_jobs(self):
        """
        :return: A list of Job. Only inputs is required; name, tags, output_metadata,
            output_directory and app are optional (a missing name is auto-generated):
                Job(inputs, name=None, tags={}, output_metadata={}, output_directory=None, app=None)
        """
        return []
''')

CONFIG_TEMPLATE = {
    "pipeline": {
        "pipeline_id": "",
        "pipeline_github_link": "",
        "pipeline_github_version": "",
        "pipeline_entrypoint": "",
        "nfcore_template": False,
    },
    "operator": {"class_name": "", "package_name": ""},
}


class OperatorBootstrapper(object):
    @staticmethod
    def initialize(
        operator_name,
        base_dir,
        pipeline_name,
        pipeline_link,
        pipeline_version,
        pipeline_endpoint,
        pipeline_format,
        nfcore_template=False,
    ):
        operator_file_name = OperatorBootstrapper.camel_to_snake(operator_name)
        main_directory = operator_file_name.replace("_", "-")
        operator_package = operator_file_name
        operator_directory = os.path.join(base_dir, main_directory)
        # Resolve first so an invalid pipeline fails before anything is created on disk
        pipeline_schema = PipelineCache.get_pipeline(pipeline_format, pipeline_link, pipeline_version, pipeline_endpoint)
        Path(operator_directory).mkdir(parents=True, exist_ok=True)
        config_path = OperatorConfiguration.config_path(operator_directory)
        OperatorBootstrapper.initialize_config(config_path,
                                               operator_name,
                                               operator_file_name,
                                               pipeline_name,
                                               pipeline_link,
                                               pipeline_version,
                                               pipeline_endpoint,
                                               pipeline_format,
                                               pipeline_schema.get("nfcore"))
        package_directory = os.path.join(operator_directory, operator_package)
        Path(package_directory).mkdir(parents=True, exist_ok=True)
        operator_file = os.path.join(package_directory, f"{operator_file_name}.py")
        with open(operator_file, "w", encoding="utf-8") as f:
            operator_content = OPERATOR_TEMPLATE.substitute(operator_name=operator_name)
            f.write(operator_content)
        OperatorBootstrapper.copy_package_file("templates/README.md", os.path.join(operator_directory, "README.md"))
        OperatorBootstrapper.copy_package_file("templates/requirements.txt.template", os.path.join(operator_directory, "requirements.txt"))
        OperatorBootstrapper.copy_package_file("templates/setup.py.template",
                                               os.path.join(operator_directory, "setup.py"))
        OperatorBootstrapper.copy_package_file("templates/__init__.py.template",
                                               os.path.join(package_directory, "__init__.py"))
        OperatorBootstrapper.copy_package_file("templates/Dockerfile.template", os.path.join(operator_directory, "Dockerfile"))
        OperatorBootstrapper.copy_package_file("templates/dockerignore.template", os.path.join(operator_directory, ".dockerignore"))
        OperatorBootstrapper.update_setup_py(operator_name, main_directory, operator_directory)
        pipeline_schema = PipelineCache.get_pipeline(
            pipeline_format,
            pipeline_link,
            pipeline_version,
            pipeline_endpoint,
            nfcore_template,
        )

        input_schema_path = OperatorConfiguration.input_schema_path(operator_directory)
        OperatorBootstrapper.initialize_input_schema(
            input_schema_path, pipeline_schema["inputs"]
        )
        output_schema_path = OperatorConfiguration.output_schema_path(
            operator_directory
        )
        OperatorBootstrapper.initialize_output_schema(
            output_schema_path, pipeline_schema.get("outputs", [])
        )

    @staticmethod
    def copy_package_file(file_path, target_path):
        """Copy a file from the package to a target location"""
        source = files("voyager_sdk").joinpath(file_path)
        with as_file(source) as src_file:
            shutil.copy(src_file, target_path)

    @staticmethod
    def update_setup_py(operator_name, package_name, operator_directory):
        path = Path(os.path.join(operator_directory, "setup.py"))

        if not path.exists():
            raise FileNotFoundError(f"setup.py not found at {path.absolute()}")

        with open(path, "r", encoding="utf-8") as f:
            content = f.read()

        updated_content = content.replace("{OPERATOR_NAME}", operator_name)
        updated_content = updated_content.replace("{PACKAGE_NAME}", package_name)

        with open(path, "w", encoding="utf-8") as f:
            f.write(updated_content)

    @staticmethod
    def initialize_config(config_path, operator_name, operator_package, pipeline_name, pipeline_link, pipeline_version, pipeline_entrypoint, pipeline_format, nfcore_template=False):
        Path(config_path).parent.mkdir(parents=True, exist_ok=True)
        operator_configuration = OperatorConfiguration({}, None)
        operator_configuration.pipeline = PipelineConfig(pipeline_name=pipeline_name,
                                                         pipeline_link=pipeline_link,
                                                         pipeline_version=pipeline_version,
                                                         pipeline_entrypoint=pipeline_entrypoint,
                                                         pipeline_format=pipeline_format,
                                                         nfcore_template=nfcore_template)
        operator_configuration.operator = OperatorConfig(class_name=operator_name,
                                                         package_name=operator_package,
                                                         args=["igoRequestId"])
        operator_configuration.dump(config_path)

    @staticmethod
    def initialize_input_schema(input_schema_path, input_schema):
        with open(input_schema_path, "w") as f:
            json.dump(input_schema, f, indent=4)

    @staticmethod
    def cache_pipeline(pipeline_path, pipeline):
        with open(pipeline_path, "w") as f:
            json.dump(pipeline, f, indent=4)

    @staticmethod
    def initialize_output_schema(output_schema_path, output_schema):
        with open(output_schema_path, "w") as f:
            json.dump(output_schema, f, indent=4)

    @staticmethod
    def camel_to_snake(name):
        # Insert underscores before capital letters, then lowercase the whole string
        name = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", name)
        name = re.sub("([a-z0-9])([A-Z])", r"\1_\2", name)
        return name.lower()
