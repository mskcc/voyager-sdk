import pytest

from exceptions.file_exceptions import FileHelperException


@pytest.mark.parametrize("scheme", ["juno", "file"])
def test_parse_path_from_supported_uri(scheme):
    from voyager_sdk.protocols.processors.file_processor import FileProcessor

    assert (
        FileProcessor.parse_path_from_uri(f"{scheme}:///data/sample.bam")
        == "/data/sample.bam"
    )


@pytest.mark.parametrize(
    ("uri", "message"),
    [
        ("bid://42", "Can't parse path"),
        ("https://example/sample", "Unknown uri schema"),
    ],
)
def test_parse_path_rejects_non_path_uri(uri, message):
    from voyager_sdk.protocols.processors.file_processor import FileProcessor

    with pytest.raises(FileHelperException, match=message):
        FileProcessor.parse_path_from_uri(uri)
