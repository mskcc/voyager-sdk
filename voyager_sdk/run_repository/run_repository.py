import itertools
import requests
from config import Config
from api import VoyagerAPI
from urllib.parse import urljoin
from auth import Authenticator
from voyager_sdk.paggination import VoyagerAPIIterator
from exceptions.base_exceptions import ConfigurationException
from exceptions.auth_exceptions import JWTTokenExpiredException, AuthenticationException
from .run import Run

config = Config()

# Run ids are sent in the query string, so long lists are split to keep URLs short
RUN_IDS_PER_REQUEST = 50


class RunRepository(object):
    @classmethod
    def filter(
        cls, run_ids=None, operator_run=None, job_groups=None, status=None, per_page=10
    ):
        """
        Runs with inputs and outputs resolved to file paths. Needs at least one of run_ids, operator_run
        or job_groups.
        :param status: e.g. "COMPLETED" or "FAILED"
        :return: iterator of Run
        """
        if not (run_ids or operator_run or job_groups):
            raise ValueError("Specify run_ids, operator_run or job_groups")
        endpoint = urljoin(config.base_url, VoyagerAPI.SDK_RUNS)
        params = dict()
        if operator_run:
            params["operator_run"] = str(operator_run)
        if job_groups:
            params["job_groups"] = ",".join(str(j) for j in job_groups)
        if status:
            params["status"] = status
        if not run_ids:
            return VoyagerAPIIterator(endpoint, params, Run, per_page=per_page)
        run_ids = [str(r) for r in run_ids]
        chunks = [
            run_ids[i : i + RUN_IDS_PER_REQUEST]
            for i in range(0, len(run_ids), RUN_IDS_PER_REQUEST)
        ]
        return itertools.chain.from_iterable(
            VoyagerAPIIterator(
                endpoint, {**params, "run_ids": ",".join(chunk)}, Run, per_page=per_page
            )
            for chunk in chunks
        )

    @classmethod
    def get(cls, run_id):
        endpoint = urljoin(config.base_url, f"{VoyagerAPI.SDK_RUNS}{run_id}/")
        response = requests.get(endpoint, headers=cls._authorization())
        response.raise_for_status()
        return Run.from_json(response.json())

    @staticmethod
    def _authorization():
        try:
            auth = Authenticator.get_auth()
        except (JWTTokenExpiredException, AuthenticationException):
            raise AuthenticationException(
                f"Failed to authenticate for {config.base_url}"
            )
        if auth["type"] == "JWT":
            return {"Authorization": f"Bearer {config.auth_token}"}
        if auth["type"] == "SERVICE":
            return {"Authorization": f"Token {config.service_token}"}
        raise ConfigurationException(f"Unknown mode: {config.mode}")
