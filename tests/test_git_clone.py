import os
import subprocess as sp
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from mepo.command.clone import clone_components
from mepo.git import GitRepository
from mepo.utilities import shellcmd


@pytest.mark.parametrize("partial", [None, "blobless", "treeless"])
@pytest.mark.parametrize("recurse", [None, True])
def test_clone_filters_submodules_only_with_filter_and_recursion(
    monkeypatch, tmp_path, partial, recurse
):
    run = Mock(return_value=(SimpleNamespace(returncode=0), 0))
    monkeypatch.setattr(shellcmd, "run_with_retries", run)
    repo = GitRepository("origin", str(tmp_path / "clone"))

    assert repo.clone(version="main", partial=partial, recurse=recurse) == 0

    clone_cmd = run.call_args_list[0].args[0]
    assert "--no-checkout" in clone_cmd
    assert "--recurse-submodules" not in clone_cmd
    assert "--also-filter-submodules" not in clone_cmd
    filters = {
        None: None,
        "blobless": "--filter=blob:none",
        "treeless": "--filter=tree:0",
    }
    assert [arg for arg in clone_cmd if arg.startswith("--filter=")] == (
        [filters[partial]] if partial is not None else []
    )
    checkout_cmd = run.call_args_list[1].args[0]
    assert "checkout" in checkout_cmd
    assert "--recurse-submodules" not in checkout_cmd
    if recurse:
        sub_cmd = run.call_args_list[2].args[0]
        assert sub_cmd[:4] == ["git", "-C", str(tmp_path / "clone"), "submodule"]
        assert [arg for arg in sub_cmd if arg.startswith("--filter=")] == (
            [filters[partial]] if partial is not None else []
        )
    else:
        assert len(run.call_args_list) == 2


@pytest.mark.parametrize("partial", [None, "blobless", "treeless"])
@pytest.mark.parametrize("recurse", [None, True])
def test_clone_without_version_or_sparse_uses_clone_recurse(
    monkeypatch, tmp_path, partial, recurse
):
    run = Mock(return_value=(SimpleNamespace(returncode=0), 0))
    monkeypatch.setattr(shellcmd, "run_with_retries", run)
    repo = GitRepository("origin", str(tmp_path / "clone"))

    assert repo.clone(partial=partial, recurse=recurse) == 0

    assert len(run.call_args_list) == 1
    clone_cmd = run.call_args_list[0].args[0]
    assert "--no-checkout" not in clone_cmd
    assert ("--recurse-submodules" in clone_cmd) == bool(recurse)
    assert ("--also-filter-submodules" in clone_cmd) == (
        partial is not None and bool(recurse)
    )


@pytest.mark.parametrize(
    "partial, blobless, filtered",
    [
        (None, True, True),
        ("blobless", None, True),
        ("treeless", None, False),
        ("treeless", True, True),
    ],
)
def test_component_clone_submodule_filter_policy(
    monkeypatch, tmp_path, partial, blobless, filtered
):
    run = Mock(return_value=(SimpleNamespace(returncode=0), 0))
    monkeypatch.setattr(shellcmd, "run_with_retries", run)
    comp = SimpleNamespace(
        name="component",
        fixture=False,
        recurse_submodules=True,
        blobless=blobless,
        version=SimpleNamespace(name="main", type="b"),
        remote="origin",
        local=str(tmp_path / "clone"),
        sparse=None,
    )

    clone_components([comp], partial)

    clone_cmd = run.call_args_list[0].args[0]
    sub_cmd = run.call_args_list[2].args[0]
    for cmd in (clone_cmd, sub_cmd):
        assert ("--filter=blob:none" in cmd) == filtered
        assert "--filter=tree:0" not in cmd


def test_blobless_sparse_clone_skips_excluded_blobs(tmp_path):
    orig = tmp_path / "orig"
    sp.run(["git", "init", "-b", "main", str(orig)], check=True)
    (orig / "keep.txt").write_text("keep\n")
    (orig / "big").mkdir()
    (orig / "big" / "junk.bin").write_bytes(os.urandom(512 * 1024))
    git_identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    sp.run(["git", "-C", str(orig), *git_identity, "add", "."], check=True)
    sp.run(
        [
            "git",
            "-C",
            str(orig),
            *git_identity,
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            "init",
        ],
        check=True,
    )
    sp.run(
        [
            "git",
            "-C",
            str(orig),
            "-c",
            "tag.gpgSign=false",
            "-c",
            "tag.forceSignAnnotated=false",
            "tag",
            "v1.0",
        ],
        check=True,
    )
    sp.run(
        ["git", "-C", str(orig), "config", "uploadpack.allowFilter", "true"], check=True
    )

    sparse_file = tmp_path / "repo.sparse"
    sparse_file.write_text("/*\n!/big\n")

    dst = tmp_path / "cloned"
    repo = GitRepository(f"file://{orig}", str(dst))
    repo.clone(version="v1.0", partial="blobless", sparse=str(sparse_file))

    assert (dst / "keep.txt").read_text() == "keep\n"
    assert not (dst / "big").exists()
    git_size = sum(p.stat().st_size for p in (dst / ".git").rglob("*") if p.is_file())
    assert git_size < 200 * 1024
