from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from exceptions.auth_exceptions import (
    AuthenticationException,
    FailedToLoginException,
    InvalidCredentialsException,
    JWTTokenExpiredException,
)


@pytest.fixture
def auth(monkeypatch):
    import auth.auth as auth_module

    config = SimpleNamespace(
        base_url="https://voyager.example/",
        auth_token="old-access",
        refresh_token="old-refresh",
        service_token="service-token",
        mode="LOCAL",
    )
    monkeypatch.setattr(auth_module, "config", config)
    return auth_module, config


def response(status, data=None):
    return Mock(status_code=status, json=Mock(return_value=data))


def test_login_saves_tokens_and_identity(auth, monkeypatch):
    module, config = auth
    data = {"access": "access", "refresh": "refresh", "user": {"email": "u@example"}}
    post = Mock(return_value=response(200, data))
    monkeypatch.setattr(module.requests, "post", post)

    assert module.Authenticator.login("user", "password") == data
    post.assert_called_once_with(
        "https://voyager.example/api-token-auth/",
        {"username": "user", "password": "password"},
    )
    assert (config.auth_token, config.refresh_token, config.email) == (
        "access",
        "refresh",
        "u@example",
    )
    assert config.output_file_group == "user"


@pytest.mark.parametrize(
    ("status", "error"),
    [(401, InvalidCredentialsException), (500, FailedToLoginException)],
)
def test_login_failure_does_not_change_tokens(auth, monkeypatch, status, error):
    module, config = auth
    monkeypatch.setattr(module.requests, "post", Mock(return_value=response(status)))

    with pytest.raises(error):
        module.Authenticator.login("user", "bad")
    assert config.auth_token == "old-access"
    assert config.refresh_token == "old-refresh"


def test_verify_refreshes_expired_tokens(auth, monkeypatch):
    module, config = auth
    post = Mock(
        side_effect=[
            response(401),
            response(200, {"access": "new-access", "refresh": "new-refresh"}),
        ]
    )
    monkeypatch.setattr(module.requests, "post", post)

    assert module.Authenticator.verify() is True
    assert post.call_args_list == [
        call("https://voyager.example/", {"token": "old-access"}),
        call(
            "https://voyager.example/api-token-refresh/",
            {"refresh": "old-refresh"},
        ),
    ]
    assert (config.auth_token, config.refresh_token) == ("new-access", "new-refresh")


@pytest.mark.parametrize("status,expected", [(200, True), (401, False)])
def test_verify_success_and_refresh_failure(auth, monkeypatch, status, expected):
    module, _ = auth
    post = Mock(side_effect=[response(status), response(401)])
    monkeypatch.setattr(module.requests, "post", post)
    assert module.Authenticator.verify() is expected
    assert post.call_count == (1 if status == 200 else 2)


def test_get_auth_modes(auth, monkeypatch):
    module, config = auth
    verify = Mock(return_value=True)
    monkeypatch.setattr(module.Authenticator, "verify", verify)
    assert module.Authenticator.get_auth() == {
        "type": "JWT",
        "access": "old-access",
        "refresh": "old-refresh",
    }
    verify.return_value = False
    with pytest.raises(JWTTokenExpiredException):
        module.Authenticator.get_auth()

    config.mode = "SERVICE"
    assert module.Authenticator.get_auth() == {
        "type": "SERVICE",
        "token": "service-token",
    }
    assert verify.call_count == 2
    config.mode = "unknown"
    with pytest.raises(AuthenticationException):
        module.Authenticator.get_auth()
