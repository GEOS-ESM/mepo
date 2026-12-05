import json
import subprocess as sp
from types import SimpleNamespace

import pytest

from mepo.cmdline.completion import candidates
from mepo.cmdline.parser import MepoArgParser
from mepo.command import switch as mepo_switch
from mepo.component import MepoComponent
from mepo.git import GitRepository
from mepo.utilities.chdir import chdir as mepo_chdir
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
    sp.run(["git", "-C", str(path), "tag", "v1.0"], check=True)
    sp.run(["git", "-C", str(path), "branch", "develop"], check=True)


def test_switch_branches_create_and_detach(tmp_path, monkeypatch, capsys):
    repo_dir = tmp_path / "comp"
    _init_repo(repo_dir)
    comp = MepoComponent(
        name="comp",
        local=str(repo_dir),
        remote="origin",
        version=MepoVersion("main", "b", False),
    )
    monkeypatch.setattr(mepo_switch.MepoState, "read_state", lambda: [comp])
    git = GitRepository("origin", str(repo_dir))

    # Switch to an existing branch
    mepo_switch.run(
        SimpleNamespace(
            branch_name="develop",
            comp_name=["comp"],
            create=False,
            detach=False,
            quiet=False,
        )
    )
    assert git.get_version() == ("develop", "b", False)
    assert "Switching to" in capsys.readouterr().out

    # Create and switch to a new branch (-c)
    mepo_switch.run(
        SimpleNamespace(
            branch_name="feature/new",
            comp_name=["comp"],
            create=True,
            detach=False,
            quiet=False,
        )
    )
    assert git.get_version() == ("feature/new", "b", False)
    assert "Creating and switching to branch" in capsys.readouterr().out

    # Switching to a tag without --detach fails just like `git switch`
    with pytest.raises(sp.CalledProcessError):
        mepo_switch.run(
            SimpleNamespace(
                branch_name="v1.0",
                comp_name=["comp"],
                create=False,
                detach=False,
                quiet=True,
            )
        )
    capsys.readouterr()

    # Switching to a tag with --detach succeeds and -q suppresses stdout
    mepo_switch.run(
        SimpleNamespace(
            branch_name="v1.0",
            comp_name=["comp"],
            create=False,
            detach=True,
            quiet=True,
        )
    )
    assert git.get_version() == ("v1.0", "t", True)
    assert capsys.readouterr().out == ""


def test_switch_parser_and_completion(tmp_path):
    parser = MepoArgParser().build()
    parsed = parser.parse_args(["switch", "-c", "-q", "feat/x", "comp"])
    assert parsed.mepo_cmd == "switch"
    assert parsed.create is True
    assert parsed.detach is False
    assert parsed.quiet is True
    assert parsed.branch_name == "feat/x"
    assert parsed.comp_name == ["comp"]

    parsed_detach = parser.parse_args(["switch", "-d", "v1.0"])
    assert parsed_detach.detach is True
    assert parsed_detach.comp_name == []

    mepo_dir = tmp_path / ".mepo"
    mepo_dir.mkdir()
    with open(mepo_dir / "state.json", "w") as fout:
        json.dump([{"name": "Fixture"}, {"name": "MAPL"}], fout)

    with mepo_chdir(tmp_path):
        assert candidates(["switch", ""]) == []
        assert [name for name, _ in candidates(["switch", "main", ""])] == [
            "Fixture",
            "MAPL",
        ]
