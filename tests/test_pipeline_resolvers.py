import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.mark.parametrize("pipeline_type", ["CWL", "NEXTFLOW"])
def test_pipeline_cache_selects_resolver(monkeypatch, pipeline_type):
    import voyager_sdk.protocols.pipeline_cache as module

    schema = {"inputs": [{"id": "sample"}]}
    resolver = Mock(return_value=Mock(resolve=Mock(return_value=schema)))
    name = "CWLResolver" if pipeline_type == "CWL" else "NextflowResolver"
    monkeypatch.setattr(module, name, resolver)

    result = module.PipelineCache.get_pipeline(
        getattr(module.ProtocolType, pipeline_type),
        "https://example/repo",
        "v1",
        "main",
    )

    assert result == schema
    resolver.assert_called_once_with("https://example/repo", "main", "v1", False)
    resolver.return_value.resolve.assert_called_once_with()


@pytest.fixture
def github_cache(monkeypatch, tmp_path):
    import voyager_sdk.protocols.github_cache as module

    monkeypatch.setattr(module, "config", SimpleNamespace(pipeline_cache=str(tmp_path)))
    return module


@pytest.mark.parametrize(
    "repo_url",
    [
        "https://github.com/org/pipeline",
        "https://github.com/org/pipeline.git",
        "https://github.com/org/pipeline/",
    ],
)
def test_github_cache_miss_clone_and_hit(github_cache, monkeypatch, tmp_path, repo_url):
    module = github_cache
    cache = module.GithubCache
    clone = Mock()
    git = Mock(return_value=Mock(clone=clone))
    monkeypatch.setattr(module.git, "Git", git)

    assert cache.get(repo_url, "v1") is None
    location = cache.add(repo_url, "v1")
    assert location.endswith("/pipeline")
    assert str(tmp_path) in location
    clone.assert_called_once_with(repo_url, "--branch", "v1", "--recurse-submodules")

    from pathlib import Path

    assert Path(location).parent.is_dir()
    Path(location).mkdir()
    assert cache.get(repo_url, "v1") == location
    assert cache.get(repo_url, "v2") is None
    assert clone.call_count == 1


def test_github_clone_errors_propagate(github_cache, monkeypatch):
    module = github_cache
    failure = module.git.exc.GitCommandError("clone", 128)
    monkeypatch.setattr(
        module.git, "Git", Mock(return_value=Mock(clone=Mock(side_effect=failure)))
    )
    with pytest.raises(module.git.exc.GitCommandError):
        module.GithubCache.add("https://github.com/org/pipeline", "v1")


@pytest.mark.parametrize("cached", [None, "/cached/pipeline"])
def test_resolver_reuses_cache_or_clones(monkeypatch, cached):
    import voyager_sdk.protocols.pipeline_resolver as module

    get = Mock(return_value=cached)
    add = Mock(return_value="/new/pipeline")
    monkeypatch.setattr(module.GithubCache, "get", get)
    monkeypatch.setattr(module.GithubCache, "add", add)
    resolver = module.PipelineResolver(
        "https://github.com/org/pipeline", "main.cwl", "v1"
    )

    assert resolver._git_clone() == (cached or "/new/pipeline")
    get.assert_called_once_with("https://github.com/org/pipeline", "v1")
    if cached:
        add.assert_not_called()
    else:
        add.assert_called_once_with("https://github.com/org/pipeline", "v1")


def test_cwl_resolve_reads_packer_output(monkeypatch, tmp_path):
    from voyager_sdk.protocols.cwl.pipeline.cwl_resolver import CWLResolver

    pipeline = {"cwlVersion": "v1.2", "inputs": {"sample": "string"}}
    resolver = CWLResolver("https://github.com/org/pipeline", "main.cwl", "v1")
    monkeypatch.setattr(resolver, "_git_clone", Mock(return_value=str(tmp_path)))

    def pack(command, *, stdout):
        assert command == ["cwlpack", str(tmp_path / "main.cwl"), "--json"]
        json.dump(pipeline, stdout)

    packer = Mock(side_effect=pack)
    monkeypatch.setattr("subprocess.check_call", packer)

    assert resolver.resolve() == pipeline
    packer.assert_called_once()


def test_cwl_packer_failure_propagates(monkeypatch, tmp_path):
    from voyager_sdk.protocols.cwl.pipeline.cwl_resolver import CWLResolver

    resolver = CWLResolver("https://github.com/org/pipeline", "main.cwl", "v1")
    monkeypatch.setattr(resolver, "_git_clone", Mock(return_value=str(tmp_path)))
    monkeypatch.setattr(
        "subprocess.check_call",
        Mock(side_effect=subprocess.CalledProcessError(1, ["cwlpack"])),
    )
    with pytest.raises(subprocess.CalledProcessError):
        resolver.resolve()


def test_nextflow_resolve_reads_schema(monkeypatch, tmp_path):
    from voyager_sdk.protocols.nextflow.pipeline.nextflow_resolver import (
        NextflowResolver,
    )

    schema = {
        "definitions": {
            "reference_genome_options": {
                "properties": {"fasta": {"format": "file-path"}}
            },
            "input_output_options": {
                "properties": {"outdir": {"format": "directory-path"}}
            },
        }
    }
    (tmp_path / "nextflow_schema.json").write_text(json.dumps(schema))
    resolver = NextflowResolver("https://github.com/org/pipeline", "main.nf", "v1")
    monkeypatch.setattr(resolver, "_git_clone", Mock(return_value=str(tmp_path)))

    assert resolver.resolve() == {
        "inputs": [
            {"id": "fasta", "schema": {"type": "file-path"}},
            {"id": "outdir", "schema": {"type": "directory-path"}},
        ]
    }


@pytest.mark.parametrize(
    "content,error", [("invalid json", json.JSONDecodeError), ("{}", KeyError)]
)
def test_nextflow_invalid_schema_is_not_silently_accepted(
    monkeypatch, tmp_path, content, error
):
    from voyager_sdk.protocols.nextflow.pipeline.nextflow_resolver import (
        NextflowResolver,
    )

    (tmp_path / "nextflow_schema.json").write_text(content)
    resolver = NextflowResolver("https://github.com/org/pipeline", "main.nf", "v1")
    monkeypatch.setattr(resolver, "_git_clone", Mock(return_value=str(tmp_path)))

    with pytest.raises(error):
        resolver.resolve()


def test_resolver_cleanup_removes_symlink_without_deleting_target(tmp_path):
    from voyager_sdk.protocols.pipeline_resolver import PipelineResolver

    target = tmp_path / "pipeline"
    target.mkdir()
    source = target / "main.cwl"
    source.write_text("cwlVersion: v1.2")
    link = tmp_path / "pipeline-link"
    link.symlink_to(target, target_is_directory=True)
    resolver = PipelineResolver("https://example/repo", "main.cwl")

    resolver._cleanup(str(link))

    assert not link.is_symlink()
    assert source.read_text() == "cwlVersion: v1.2"


def test_resolver_cleanup_removes_temporary_checkout(tmp_path):
    from voyager_sdk.protocols.pipeline_resolver import PipelineResolver

    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "main.cwl").write_text("cwlVersion: v1.2")
    resolver = PipelineResolver("https://example/repo", "main.cwl")

    resolver._cleanup(str(checkout))

    assert not checkout.exists()
