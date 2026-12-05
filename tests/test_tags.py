import subprocess as sp
from types import SimpleNamespace

from mepo.command import tag_create
from mepo.command import tag_delete
from mepo.component import MepoComponent
from mepo.utilities.version import MepoVersion


def _init_repo(path):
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
        ["git", "-C", str(path), "commit", "--quiet", "--allow-empty", "-m", "init"],
        check=True,
    )


def test_annotated_tag_create_and_delete(tmp_path, monkeypatch):
    repo_dir = tmp_path / "comp"
    _init_repo(repo_dir)
    comp = MepoComponent(
        name="comp",
        local=str(repo_dir),
        remote="origin",
        version=MepoVersion("main", "b", False),
    )
    monkeypatch.setattr(tag_create.MepoState, "read_state", lambda: [comp])
    monkeypatch.setattr(tag_delete.MepoState, "read_state", lambda: [comp])

    # Explicit annotated tag (-a -m)
    tag_create.run(
        SimpleNamespace(
            comp_name=["comp"],
            tag_name="v1.0-annotated",
            annotate=True,
            message="Release v1.0",
        )
    )
    obj_type = sp.check_output(
        ["git", "-C", str(repo_dir), "cat-file", "-t", "v1.0-annotated"], text=True
    ).strip()
    assert obj_type == "tag"
    tag_msg = sp.check_output(
        ["git", "-C", str(repo_dir), "tag", "-n1", "v1.0-annotated"], text=True
    )
    assert "Release v1.0" in tag_msg

    tag_delete.run(SimpleNamespace(comp_name=["comp"], tag_name="v1.0-annotated"))
    assert (
        sp.check_output(
            ["git", "-C", str(repo_dir), "tag", "-l", "v1.0-annotated"], text=True
        ).strip()
        == ""
    )

    # Implicit annotated tag when only -m is passed
    tag_create.run(
        SimpleNamespace(
            comp_name=["comp"],
            tag_name="v1.1-implicit",
            annotate=False,
            message="Implicit annotated",
        )
    )
    obj_type = sp.check_output(
        ["git", "-C", str(repo_dir), "cat-file", "-t", "v1.1-implicit"], text=True
    ).strip()
    assert obj_type == "tag"

    tag_delete.run(SimpleNamespace(comp_name=["comp"], tag_name="v1.1-implicit"))
    assert (
        sp.check_output(
            ["git", "-C", str(repo_dir), "tag", "-l", "v1.1-implicit"], text=True
        ).strip()
        == ""
    )
