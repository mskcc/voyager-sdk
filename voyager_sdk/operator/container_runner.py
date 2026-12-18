import os
import json
import docker
import logging
import tempfile
from exceptions.operator_exceptions import (
    MissingArgumentsException,
    OperatorContainerException,
)

CONTAINER_HOME = "/root"
CONTAINER_CONFIG_PATH = f"{CONTAINER_HOME}/.voyagersdk/config.json"
CONTAINER_PIPELINE_CACHE = f"{CONTAINER_HOME}/.voyagersdk/pipelines"
CONTAINER_PAIRS_PATH = "/run/voyager/pairs.json"


class OperatorContainerRunner(object):
    """
    Runs a packaged Operator image (see `voyager-sdk operator package`) and returns the jobs
    it produces. Library counterpart of `voyager-sdk operator run_production`; no CLI involved.

        runner = OperatorContainerRunner(image_tag, config=service_config_dict)
        jobs = runner.get_jobs(request_id="12345_A")

    The SDK config (e.g. SERVICE mode + service token) is mounted read-only into the container
    at ~/.voyagersdk/config.json. It is always written to a private temp file first, so the host
    config is never mounted directly and host-specific paths can be replaced.
    """

    logger = logging.getLogger(__name__)

    def __init__(
        self,
        image,
        config=None,
        config_path=None,
        environment=None,
        network_mode=None,
        timeout=600,
        docker_client=None,
        volumes=None,
    ):
        """
        image: image tag or id of the packaged operator
        config: SDK config as dict (takes precedence over config_path)
        config_path: path to an SDK config.json (default: ~/.voyagersdk/config.json)
        environment: extra environment variables for the container (dict)
        network_mode: docker network mode (e.g. "host"); default docker bridge
        timeout: seconds to wait for the container to finish
        volumes: extra bind mounts, docker-py format {host_path: {"bind": container_path, "mode": "ro"|"rw"}}.
                 Host paths are resolved by the docker daemon, i.e. on the docker host.
        """
        self.image = image
        self.config = config
        self.config_path = config_path
        self.environment = environment or {}
        self.network_mode = network_mode
        self.timeout = timeout
        self.volumes = dict(volumes or {})
        reserved = {CONTAINER_CONFIG_PATH, CONTAINER_PAIRS_PATH}
        clashing = [
            v.get("bind") for v in self.volumes.values() if v.get("bind") in reserved
        ]
        if clashing:
            raise MissingArgumentsException(
                f"Mount target(s) reserved for the SDK: {', '.join(clashing)}"
            )
        self.client = docker_client or docker.from_env()

    def get_jobs(
        self,
        request_id=None,
        pairs=None,
        runs=None,
        job_group_id=None,
        job_group_notifier_id=None,
    ):
        """
        pairs: dict of T/N pairs or path to a pairs json file
        runs: list of previous run ids
        :return: list of jobs (parsed JSON printed by `operator run_production`)
        """
        if not (request_id or pairs or runs):
            raise MissingArgumentsException(
                "request_id, pairs or runs needs to be defined"
            )
        with tempfile.TemporaryDirectory(prefix="voyager-operator-") as tmp:
            volumes = dict(self.volumes)
            config_file = os.path.join(tmp, "config.json")
            self._write_json(config_file, self._container_config())
            volumes[config_file] = {"bind": CONTAINER_CONFIG_PATH, "mode": "ro"}
            command = ["operator", "run_production"]
            if request_id:
                command += ["--request-id", str(request_id)]
            if pairs:
                pairs_file = self._pairs_file(pairs, tmp)
                volumes[pairs_file] = {"bind": CONTAINER_PAIRS_PATH, "mode": "ro"}
                command += ["--pairs", CONTAINER_PAIRS_PATH]
            for run in runs or []:
                command += ["--run", str(run)]
            if job_group_id:
                command += ["--job-group", str(job_group_id)]
            if job_group_notifier_id:
                command += ["--job-group-notifier", str(job_group_notifier_id)]
            return self._run(command, volumes)

    def _run(self, command, volumes):
        self.logger.info("Running operator container %s: %s", self.image, command)
        kwargs = {
            "command": command,
            "volumes": volumes,
            "environment": self.environment,
        }
        if self.network_mode:
            kwargs["network_mode"] = self.network_mode
        container = self.client.containers.create(self.image, **kwargs)
        try:
            container.start()
            try:
                result = container.wait(timeout=self.timeout)
            except Exception as e:
                # requests/urllib3 timeouts surface as generic exceptions from docker-py
                raise OperatorContainerException(
                    f"Operator container did not finish in {self.timeout}s: {e}"
                )
            exit_code = result.get("StatusCode")
            stdout = container.logs(stdout=True, stderr=False).decode(
                "utf-8", errors="replace"
            )
            stderr = container.logs(stdout=False, stderr=True).decode(
                "utf-8", errors="replace"
            )
        finally:
            container.remove(force=True)
        if stderr.strip():
            self.logger.debug("Operator container stderr:\n%s", stderr)
        if exit_code != 0:
            raise OperatorContainerException(
                f"Operator container exited with code {exit_code}: {stderr.strip()[-2000:]}",
                exit_code=exit_code,
                stderr=stderr,
            )
        try:
            return json.loads(stdout)
        except json.JSONDecodeError as e:
            raise OperatorContainerException(
                f"Operator container did not return valid JSON ({e}): {stdout.strip()[:500]}",
                exit_code=exit_code,
                stderr=stderr,
            )

    def _container_config(self):
        if self.config is not None:
            config = dict(self.config)
        else:
            path = self.config_path or os.path.join(
                os.path.expanduser("~"), ".voyagersdk", "config.json"
            )
            with open(path, "r") as f:
                config = json.load(f)
        # Host paths are meaningless inside the container
        config["pipeline_cache"] = CONTAINER_PIPELINE_CACHE
        return config

    @staticmethod
    def _pairs_file(pairs, tmp):
        if isinstance(pairs, (str, os.PathLike)):
            return os.path.abspath(pairs)
        path = os.path.join(tmp, "pairs.json")
        OperatorContainerRunner._write_json(path, pairs)
        return path

    @staticmethod
    def _write_json(path, data):
        # 0600: the config may contain a service token
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=4)
