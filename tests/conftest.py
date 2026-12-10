import pytest


@pytest.fixture(scope="session", autouse=True)
def isolated_home(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("USERPROFILE", str(home))
        yield


@pytest.fixture(autouse=True)
def block_http_requests(monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("Unit tests must mock HTTP requests")

    monkeypatch.setattr("requests.sessions.Session.request", unexpected_request)
