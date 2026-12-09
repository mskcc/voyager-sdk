from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
import requests


@pytest.fixture
def pagination(monkeypatch):
    import voyager_sdk.paggination as module

    monkeypatch.setattr(
        module.VoyagerAPIIterator,
        "config",
        SimpleNamespace(auth_token="access", service_token="service", mode="LOCAL"),
    )
    return module


def page(results, next_page, count):
    return Mock(
        json=Mock(return_value={"results": results, "next": next_page, "count": count})
    )


@pytest.mark.parametrize(
    ("auth_type", "authorization"),
    [("JWT", "Bearer access"), ("SERVICE", "Token service")],
)
def test_iterates_pages_with_authorization(
    pagination, monkeypatch, auth_type, authorization
):
    module = pagination
    monkeypatch.setattr(
        module.Authenticator, "get_auth", Mock(return_value={"type": auth_type})
    )
    get = Mock(side_effect=[page([1, 2], "next", 3), page([3], None, 3)])
    monkeypatch.setattr(module.requests, "get", get)
    iterator = module.VoyagerAPIIterator(
        "https://example/files/", {"path": "/data"}, per_page=2
    )

    assert list(iterator) == [1, 2, 3]
    assert iterator.count == 3
    assert get.call_args_list == [
        call(
            "https://example/files/",
            headers={"Authorization": authorization},
            params={"path": "/data", "page": 1, "page_size": 2},
        ),
        call(
            "https://example/files/",
            headers={"Authorization": authorization},
            params={"path": "/data", "page": 2, "page_size": 2},
        ),
    ]


def test_empty_page_and_result_conversion(pagination, monkeypatch):
    module = pagination
    monkeypatch.setattr(
        module.Authenticator, "get_auth", Mock(return_value={"type": "JWT"})
    )
    get = Mock(side_effect=[page([{"id": 7}], None, 1), page([], None, 0)])
    monkeypatch.setattr(module.requests, "get", get)
    result_class = Mock()
    result_class.from_json.return_value = "converted"

    assert list(module.VoyagerAPIIterator("url", result_class=result_class)) == [
        "converted"
    ]
    result_class.from_json.assert_called_once_with({"id": 7})
    assert list(module.VoyagerAPIIterator("url")) == []


def test_http_errors_propagate(pagination, monkeypatch):
    module = pagination
    monkeypatch.setattr(
        module.Authenticator, "get_auth", Mock(return_value={"type": "JWT"})
    )
    failed_response = page([], None, 0)
    failed_response.raise_for_status.side_effect = requests.HTTPError("unavailable")
    monkeypatch.setattr(module.requests, "get", Mock(return_value=failed_response))
    with pytest.raises(requests.HTTPError):
        list(module.VoyagerAPIIterator("url"))
