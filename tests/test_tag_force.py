import subprocess as sp
from types import SimpleNamespace

import pytest

from mepo.cmdline.parser import MepoArgParser
from mepo.command import tag_create
from mepo.component import MepoComponent
from mepo.utilities.version import MepoVersion


def _init_two_commit_repo(path):
    sp.run(["git", "init", "-b", "main", str(path)], check=True)
    for key, val in [
        ("user.name", "Test"),
        ("user.email", "test@example.com"),
        ("commit.gpgsign", "false"),
        ("tag.gpgSign", "false"),
        ("tag.forceSignAnnotated", "false"),
    ]:
        sp.run(["git", "-C", str(path), "config", key, val], check=True)
    sp.run(
        ["git", "-C", str(path), "commit", "--quiet", "--allow-empty", "-m", "first"],
        check=True,
    )
    sha1 = sp.check_output(
        ["git", "-C", str(path), "rev-parse", "HEAD"], text=True
    ).strip()
    sp.run(
        ["git", "-C", str(path), "commit", "--quiet", "--allow-empty", "-m", "second"],
        check=True,
    )
    sha2 = sp.check_output(
        ["git", "-C", str(path), "rev-parse", "HEAD"], text=True
    ).strip()
    return sha1, sha2


def test_tag_create_force_replaces_lightweight_and_annotated_tags(
    tmp_path, monkeypatch
):
    repo_dir = tmp_path / "comp"
    sha1, sha2 = _init_two_commit_repo(repo_dir)
    comp = MepoComponent(
        name="comp",
        local=str(repo_dir),
        remote="origin",
        version=MepoVersion("main", "b", False),
    )
    monkeypatch.setattr(tag_create.MepoState, "read_state", lambda: [comp])

    # Lightweight tag initially placed on sha1
    sp.run(["git", "-C", str(repo_dir), "tag", "v1.0", sha1], check=True)
    with pytest.raises(sp.CalledProcessError):
        tag_create.run(
            SimpleNamespace(
                comp_name=["comp"],
                tag_name="v1.0",
                annotate=False,
                message=None,
                force=False,
            )
        )

    tag_create.run(
        SimpleNamespace(
            comp_name=["comp"],
            tag_name="v1.0",
            annotate=False,
            message=None,
            force=True,
        )
    )
    assert (
        sp.check_output(
            ["git", "-C", str(repo_dir), "rev-parse", "v1.0"], text=True
        ).strip()
        == sha2
    )

    # Annotated tag initially placed on sha1
    sp.run(
        ["git", "-C", str(repo_dir), "tag", "-a", "-m", "first", "v2.0", sha1],
        check=True,
    )
    tag_create.run(
        SimpleNamespace(
            comp_name=["comp"],
            tag_name="v2.0",
            annotate=True,
            message="second",
            force=True,
        )
    )
    assert (
        sp.check_output(
            ["git", "-C", str(repo_dir), "rev-parse", "v2.0^{}"], text=True
        ).strip()
        == sha2
    )
    assert "second" in sp.check_output(
        ["git", "-C", str(repo_dir), "tag", "-n1", "v2.0"], text=True
    )


def test_tag_create_force_parser():
    parser = MepoArgParser().build()
    for flag in ("-f", "--force"):
        parsed = parser.parse_args(["tag", "create", flag, "v1.0"])
        assert parsed.force is True
    assert parser.parse_args(["tag", "create", "v1.0"]).force is False
