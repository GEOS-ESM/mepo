import os
from types import SimpleNamespace

import pytest

from mepo.command import fetch as mepo_fetch
from mepo.command import whereis as mepo_whereis
from mepo.component import MepoComponent
from mepo.git import GitRepository
from mepo.utilities import verify
from mepo.utilities.chdir import chdir as mepo_chdir
from mepo.utilities.version import MepoVersion


def _make_tree(tmp_path):
    root = tmp_path / "proj"
    parent = root / "src" / "@parent"
    child = parent / "sub" / "@child"
    child_deep = child / "deep"
    sibling = root / "src" / "@parent_extra"
    for d in (root, parent, child_deep, sibling):
        d.mkdir(parents=True)

    comps = [
        MepoComponent(
            "root", str(root), "origin", MepoVersion("main", "b", False), fixture=True
        ),
        MepoComponent("parent", str(parent), "origin", MepoVersion("v1", "t", True)),
        MepoComponent("child", str(child), "origin", MepoVersion("v1", "t", True)),
        MepoComponent(
            "parent_extra", str(sibling), "origin", MepoVersion("v1", "t", True)
        ),
    ]
    return root, parent, child_deep, sibling, comps


def test_get_current_component_and_valid_components(tmp_path):
    root, parent, child_deep, sibling, comps = _make_tree(tmp_path)

    with mepo_chdir(root):
        assert verify.get_current_component(comps) == "root"
    with mepo_chdir(root / "src"):
        assert verify.get_current_component(comps) == "root"
    with mepo_chdir(parent):
        assert verify.get_current_component(comps) == "parent"
    with mepo_chdir(child_deep):
        assert verify.get_current_component(comps) == "child"
        names = [".", "parent"]
        verify.valid_components(names, comps)
        assert names == ["child", "parent"]
    # Prefix-similar path @parent_extra must resolve to parent_extra, not parent
    with mepo_chdir(sibling):
        assert verify.get_current_component(comps) == "parent_extra"

    outside = tmp_path / "outside"
    outside.mkdir()
    with mepo_chdir(outside):
        with pytest.raises(Exception, match="not inside any mepo component"):
            verify.get_current_component(comps)


def test_dot_works_in_fetch_and_whereis(tmp_path, monkeypatch, capsys):
    root, _, child_deep, _, comps = _make_tree(tmp_path)
    monkeypatch.setattr(mepo_fetch.MepoState, "read_state", lambda: comps)
    monkeypatch.setattr(mepo_whereis.MepoState, "read_state", lambda: comps)
    monkeypatch.setattr(mepo_whereis.MepoState, "get_root_dir", lambda: str(root))

    fetched = []
    monkeypatch.setattr(
        GitRepository, "fetch", lambda self, args: fetched.append(self.get_local_path())
    )

    with mepo_chdir(child_deep):
        mepo_fetch.run(SimpleNamespace(comp_name=["."]))
        assert fetched == [str(root / "src" / "@parent" / "sub" / "@child")]
        capsys.readouterr()

        mepo_whereis.run(SimpleNamespace(comp_name=".", ignore_case=False))
        assert capsys.readouterr().out.strip() == ".."
