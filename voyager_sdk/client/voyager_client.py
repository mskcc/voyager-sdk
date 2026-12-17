import json  # noqa: F401 as json

import requests
from config import Config
from api import VoyagerAPI
from auth import Authenticator
from urllib.parse import urljoin
from exceptions.auth_exceptions import JWTTokenExpiredException, AuthenticationException

config = Config()


class VoyagerClient(object):
    @staticmethod
    def register_pipeline(
        pipeline_type,
        name,
        github,
        version,
        entrypoint,
        output_directory,
        output_file_group,
        nfcore_template=False,
    ):
        endpoint = urljoin(config.base_url, f"{VoyagerAPI.PIPELINES}/")
        try:
            auth = Authenticator.get_auth()
        except JWTTokenExpiredException:
            raise AuthenticationException(
                f"Failed to authenticate for {config.base_url}"
            )
        except AuthenticationException:
            raise AuthenticationException(
                f"Failed to authenticate for {config.base_url}"
            )
        if auth["type"] == "JWT":
            authorization = {"Authorization": f"Bearer {config.auth_token}"}
        else:
            raise AuthenticationException("Need to login to run command")
        body = {
            "pipeline_type": pipeline_type,
            "name": name,
            "github": github,
            "version": version,
            "entrypoint": entrypoint,
            "output_directory": output_directory,
            "output_file_group": output_file_group,
            "nfcore_template": nfcore_template,
        }
        response = requests.post(endpoint, data=body, headers=authorization)
        response.raise_for_status()
        return response.json()

    @staticmethod
    def run_pipeline(name, pipeline, inputs, tags, output_directory):
        """
        :param name:
        :param pipeline:
        :param inputs:
        :param tags:
        :param output_directory:
        :return: [Run Body]
        """
        endpoint = urljoin(config.base_url, f"{VoyagerAPI.RUN}/")
        try:
            auth = Authenticator.get_auth()
        except JWTTokenExpiredException:
            raise AuthenticationException(
                f"Failed to authenticate for {config.base_url}"
            )
        except AuthenticationException:
            raise AuthenticationException(
                f"Failed to authenticate for {config.base_url}"
            )
        if auth["type"] == "JWT":
            authorization = {"Authorization": f"Bearer {config.auth_token}"}
        else:
            raise AuthenticationException("Need to login to run command")
        body = {
            "name": name,
            "app": pipeline,
            "inputs": inputs,
            "tags": tags,
            "output_directory": output_directory,
        }
        response = requests.post(endpoint, json=body, headers=authorization)
        response.raise_for_status()
        return response.json()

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
        raise AuthenticationException(f"Need to login to run command")

    @staticmethod
    def register_operator(
        name, version, class_name, github_url, pipeline_id, operator_id=None
    ):
        """
        Create the V2 operator linked to pipeline_id; Beagle then builds its image from github_url@version.
        With operator_id the existing operator is updated instead (a new version triggers a rebuild). If that
        operator no longer exists a new one is created.
        """
        body = {
            "name": name,
            "type": "V2",
            "class_name": class_name,
            "github_url": github_url,
            "version": version,
            "pipelines": [pipeline_id],
        }
        authorization = VoyagerClient._authorization()
        if operator_id:
            endpoint = urljoin(config.base_url, f"{VoyagerAPI.OPERATOR}{operator_id}/")
            response = requests.patch(endpoint, json=body, headers=authorization)
            if response.status_code != 404:
                response.raise_for_status()
                return response.json()
        endpoint = urljoin(config.base_url, VoyagerAPI.OPERATOR)
        response = requests.post(endpoint, json=body, headers=authorization)
        response.raise_for_status()
        return response.json()

    @staticmethod
    def get_operator(operator_id):
        endpoint = urljoin(config.base_url, f"{VoyagerAPI.OPERATOR}{operator_id}/")
        response = requests.get(endpoint, headers=VoyagerClient._authorization())
        response.raise_for_status()
        return response.json()

    @staticmethod
    def get_file_group_id(slug):
        endpoint = urljoin(config.base_url, f"{VoyagerAPI.FILE_GROUP}/{slug}/")
        try:
            auth = Authenticator.get_auth()
        except JWTTokenExpiredException:
            raise AuthenticationException(
                f"Failed to authenticate for {config.base_url}"
            )
        except AuthenticationException:
            raise AuthenticationException(
                f"Failed to authenticate for {config.base_url}"
            )
        if auth["type"] == "JWT":
            authorization = {"Authorization": f"Bearer {config.auth_token}"}
        else:
            raise AuthenticationException("Need to login to run command")
        response = requests.get(endpoint, headers=authorization)
        response.raise_for_status()
        return response.json()
