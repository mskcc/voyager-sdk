from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests

from exceptions.auth_exceptions import AuthenticationException, JWTTokenExpiredException


@pytest.fixture
def client(monkeypatch):
    import voyager_sdk.client.voyager_client as module

    monkeypatch.setattr(
        module,
        "config",
        SimpleNamespace(base_url="https://voyager.example/", auth_token="jwt"),
    )
    monkeypatch.setattr(
        module.Authenticator, "get_auth", Mock(return_value={"type": "JWT"})
    )
    return module


def test_run_pipeline_sends_json_and_authorization(client, monkeypatch):
    result = Mock(json=Mock(return_value={"id": 9}))
    post = Mock(return_value=result)
    monkeypatch.setattr(client.requests, "post", post)
    assert client.VoyagerClient.run_pipeline(
        "run", 2, {"x": 1}, {"tag": "a"}, "/out"
    ) == {"id": 9}
    post.assert_called_once_with(
        "https://voyager.example/v0/run/api/",
        json={
            "name": "run",
            "app": 2,
            "inputs": {"x": 1},
            "tags": {"tag": "a"},
            "output_directory": "/out",
        },
        headers={"Authorization": "Bearer jwt"},
    )
    result.raise_for_status.assert_called_once_with()


@pytest.mark.parametrize(
    "failure", [JWTTokenExpiredException(), AuthenticationException()]
)
@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("run_pipeline", ("run", 2, {}, {}, "/out")),
        ("register_pipeline", ("CWL", "pipeline", "repo", "v1", "main", "/out", 3)),
        ("register_operator", ("operator", "v1", "Operator", "package", "repo", 2)),
        ("get_file_group_id", ("group",)),
    ],
)
def test_authentication_errors_are_reported(client, monkeypatch, failure, method, args):
    client.Authenticator.get_auth.side_effect = failure
    post = Mock()
    get = Mock()
    monkeypatch.setattr(client.requests, "post", post)
    monkeypatch.setattr(client.requests, "get", get)
    with pytest.raises(AuthenticationException, match="Failed to authenticate"):
        getattr(client.VoyagerClient, method)(*args)
    post.assert_not_called()
    get.assert_not_called()


def test_http_error_is_not_swallowed(client, monkeypatch):
    result = Mock()
    result.raise_for_status.side_effect = requests.HTTPError("bad request")
    monkeypatch.setattr(client.requests, "post", Mock(return_value=result))
    with pytest.raises(requests.HTTPError):
        client.VoyagerClient.run_pipeline("run", 2, {}, {}, "/out")


def test_register_pipeline_sends_form_data(client, monkeypatch):
    result = Mock(json=Mock(return_value={"id": 4}))
    post = Mock(return_value=result)
    monkeypatch.setattr(client.requests, "post", post)
    assert client.VoyagerClient.register_pipeline(
        "CWL", "pipeline", "https://example/repo", "v1", "main.cwl", "/out", "group"
    ) == {"id": 4}
    post.assert_called_once_with(
        "https://voyager.example/v0/run/pipelines/",
        data={
            "pipeline_type": "CWL",
            "name": "pipeline",
            "github": "https://example/repo",
            "version": "v1",
            "entrypoint": "main.cwl",
            "output_directory": "/out",
            "output_file_group": "group",
            "nfcore_template": False,
        },
        headers={"Authorization": "Bearer jwt"},
    )
    result.raise_for_status.assert_called_once_with()


def test_register_operator_sends_json(client, monkeypatch):
    response = Mock(json=Mock(return_value={"id": 8}))
    post = Mock(return_value=response)
    monkeypatch.setattr(client.requests, "post", post)
    assert client.VoyagerClient.register_operator(
        "operator", "v1", "SampleOperator", "sample", "https://example/repo", 7
    ) == {"id": 8}
    post.assert_called_once_with(
        "https://voyager.example/v0/run/sdk-operator/",
        json={
            "name": "operator",
            "version": "v1",
            "class_name": "SampleOperator",
            "package_name": "sample",
            "github": "https://example/repo",
            "pipeline_id": 7,
        },
        headers={"Authorization": "Bearer jwt"},
    )
    response.raise_for_status.assert_called_once_with()


def test_get_file_group_uses_authenticated_get(client, monkeypatch):
    response = Mock(json=Mock(return_value={"id": 3, "slug": "group"}))
    get = Mock(return_value=response)
    monkeypatch.setattr(client.requests, "get", get)

    assert client.VoyagerClient.get_file_group_id("group") == {"id": 3, "slug": "group"}
    get.assert_called_once_with(
        "https://voyager.example/v0/fs/file-groups/group/",
        headers={"Authorization": "Bearer jwt"},
    )
    response.raise_for_status.assert_called_once_with()
