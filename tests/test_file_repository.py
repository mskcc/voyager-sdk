from types import SimpleNamespace
from unittest.mock import Mock


def test_filter_passes_query_parameters_without_fetching(monkeypatch):
    import voyager_sdk.file_repository.file_repository as module

    monkeypatch.setattr(
        module, "config", SimpleNamespace(base_url="https://voyager.example/")
    )
    iterator = Mock()
    monkeypatch.setattr(module, "VoyagerAPIIterator", iterator)
    filters = {
        "path": "/data/sample.bam",
        "path_regex": "/data/.*",
        "file_type": "BAM",
        "file_name": "sample.bam",
        "file_group": "group",
        "metadata": ["sample:S1"],
        "metadata_regex": ["sample:S.*"],
    }

    assert module.FileRepository.filter(**filters) is iterator.return_value
    expected = {**filters}
    expected["filename"] = expected.pop("file_name")
    iterator.assert_called_once_with(
        "https://voyager.example/v0/fs/files/", expected, module.File
    )


def test_filter_without_arguments_has_no_query_constraints(monkeypatch):
    import voyager_sdk.file_repository.file_repository as module

    iterator = Mock()
    monkeypatch.setattr(module, "VoyagerAPIIterator", iterator)
    module.FileRepository.filter()
    assert iterator.call_args.args[1] == {}
