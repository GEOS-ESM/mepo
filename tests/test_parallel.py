import configparser
import importlib
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from mepo.cmdline.parser import MepoArgParser
from mepo.command import clone as mepo_clone
from mepo.command import compare as mepo_compare
from mepo.command import diff as mepo_diff
from mepo.command import fetch as mepo_fetch
from mepo.command import status as mepo_status
from mepo.git import GitRepository, get_git_version
from mepo.utilities import mepoconfig, shellcmd
from mepo.utilities.version import MepoVersion, sanitize_version_string

mepo_restore_state = importlib.import_module("mepo.command.restore-state")


@pytest.fixture(autouse=True)
def isolated_mepoconfig(monkeypatch):
    monkeypatch.setattr(mepoconfig, "config", configparser.ConfigParser())


def _comp(name, local, fixture=False):
    return SimpleNamespace(
        name=name,
        fixture=fixture,
        recurse_submodules=None,
        blobless=None,
        version=MepoVersion("v1.0.0", "t", True),
        remote="origin",
        local=str(local),
        sparse=None,
        ignore_submodules=None,
    )


def test_parallel_clone_respects_nesting_prefix_safety_and_bound(monkeypatch, tmp_path):
    lock = threading.Lock()
    active = 0
    max_active = 0
    events = []
    started = set()

    def fake_clone(
        self, version=None, recurse=None, partial=None, verbose=False, sparse=None
    ):
        nonlocal active, max_active
        name = self.get_local_path()
        with lock:
            active += 1
            max_active = max(max_active, active)
            started.add(name)
            events.append(("start", name))
        time.sleep(0.03)
        with lock:
            events.append(("end", name))
            active -= 1
        return 0

    monkeypatch.setattr(GitRepository, "clone", fake_clone)

    path_a = tmp_path / "@A"
    path_a_extra = tmp_path / "@A_extra"
    path_b = path_a / "sub" / "@B"
    path_c = path_b / "@C"
    path_d = tmp_path / "@D"

    comps = [
        _comp("fixture", tmp_path, fixture=True),
        _comp("A", path_a),
        _comp("A_extra", path_a_extra),
        _comp("B", path_b),
        _comp("C", path_c),
        _comp("D", path_d),
    ]

    mepo_clone.clone_components(comps, "blobless", jobs=3)

    assert 1 < max_active <= 3
    idx = {ev: i for i, ev in enumerate(events)}
    # Strict parent -> child ordering: A -> B -> C
    assert idx[("end", str(path_a))] < idx[("start", str(path_b))]
    assert idx[("end", str(path_b))] < idx[("start", str(path_c))]
    # Prefix-similar path @A_extra must not wait for @A
    assert idx[("start", str(path_a_extra))] < idx[("end", str(path_a))]


def test_parallel_clone_skips_children_on_parent_failure(monkeypatch, tmp_path):
    cloned = []

    def fake_clone(
        self, version=None, recurse=None, partial=None, verbose=False, sparse=None
    ):
        path = self.get_local_path()
        cloned.append(path)
        if path.endswith("@A"):
            raise RuntimeError("boom")
        return 0

    monkeypatch.setattr(GitRepository, "clone", fake_clone)

    path_a = tmp_path / "@A"
    path_b = path_a / "@B"
    path_c = tmp_path / "@C"

    comps = [_comp("A", path_a), _comp("B", path_b), _comp("C", path_c)]

    with pytest.raises(RuntimeError, match="boom"):
        mepo_clone.clone_components(comps, None, jobs=2)

    assert str(path_a) in cloned
    assert str(path_b) not in cloned


@pytest.mark.parametrize("cmd", ["clone", "status", "compare", "fetch", "diff"])
def test_cli_parser_jobs_option(cmd):
    parser = MepoArgParser().build()
    parsed = parser.parse_args([cmd, "-j", "4"])
    assert parsed.jobs == 4
    parsed_long = parser.parse_args([cmd, "--jobs", "2"])
    assert parsed_long.jobs == 2

    for bad in ["0", "-2", "abc"]:
        with pytest.raises(SystemExit):
            parser.parse_args([cmd, "-j", bad])


def test_parallel_status_preserves_order_and_avoids_redundant_git_calls(
    monkeypatch, capsys
):
    comps = [_comp("slow", "/repo/slow"), _comp("fast", "/repo/fast")]
    monkeypatch.setattr(mepo_status.MepoState, "read_state", lambda: comps)

    version_calls = []

    def fake_get_version(self):
        path = self.get_local_path()
        version_calls.append(path)
        if path == "/repo/slow":
            time.sleep(0.05)
        return ("v1.0.0", "t", True)

    monkeypatch.setattr(GitRepository, "get_version", fake_get_version)
    monkeypatch.setattr(GitRepository, "check_status", lambda self, *a, **kw: "")

    args = SimpleNamespace(
        ignore_permissions=False,
        nocolor=True,
        hashes=False,
        parallel=False,
        jobs=2,
    )
    mepo_status.run(args)

    out_lines = capsys.readouterr().out.splitlines()
    assert out_lines == [
        "Checking status...",
        "slow | (t) v1.0.0 (DH)",
        "fast | (t) v1.0.0 (DH)",
    ]
    assert sorted(version_calls) == ["/repo/fast", "/repo/slow"]


def test_sanitize_version_string_skips_rev_list_when_matching():
    git = Mock()
    assert (
        sanitize_version_string("(t) v1.0.0 (DH)", "(t) v1.0.0 (DH)", git)
        == "(t) v1.0.0 (DH)"
    )
    git.rev_list.assert_not_called()

    git.rev_list.side_effect = ["abc123", "abc123"]
    assert (
        sanitize_version_string("(t) v1.0.0 (DH)", "(t) other (DH)", git)
        == "(t) v1.0.0 (DH)"
    )
    assert git.rev_list.call_count == 2


def test_resolve_jobs_precedence_and_validation():
    assert mepoconfig.resolve_jobs("clone", None) == 1
    assert mepoconfig.resolve_jobs("status", None) == 1

    # Global [git] jobs applies to commands without a specific override
    mepoconfig.config.read_dict({"git": {"jobs": "3"}})
    assert mepoconfig.resolve_jobs("clone", None) == 3
    assert mepoconfig.resolve_jobs("compare", None) == 3

    # Command-specific override beats [git], and CLI beats both
    mepoconfig.config.read_dict({"clone": {"jobs": "6"}})
    assert mepoconfig.resolve_jobs("clone", None) == 6
    assert mepoconfig.resolve_jobs("compare", None) == 3
    assert mepoconfig.resolve_jobs("clone", 1) == 1

    for section in ["clone", "git"]:
        mepoconfig.config.clear()
        for bad in ["0", "-1", "abc"]:
            mepoconfig.config.read_dict({section: {"jobs": bad}})
            with pytest.raises(ValueError, match="Invalid jobs"):
                mepoconfig.resolve_jobs("clone", None)


def test_parallel_restore_state(monkeypatch, capsys):
    # restore-state intentionally ignores git.jobs so it stays serial by default
    mepoconfig.config.read_dict({"git": {"jobs": "4"}})
    comps = [_comp("clean", "/repo/clean"), _comp("dirty", "/repo/dirty")]
    monkeypatch.setattr(mepo_restore_state.MepoState, "read_state", lambda: comps)

    def fake_get_version(self):
        if self.get_local_path() == "/repo/dirty":
            return ("v2.0.0", "t", True)
        return ("v1.0.0", "t", True)

    checked_out = []

    def fake_checkout(self, version, detach=False, recurse=None):
        checked_out.append((self.get_local_path(), version, recurse))

    monkeypatch.setattr(GitRepository, "get_version", fake_get_version)
    monkeypatch.setattr(GitRepository, "check_status", lambda self: "")
    monkeypatch.setattr(GitRepository, "checkout", fake_checkout)

    mepo_restore_state.run(SimpleNamespace(parallel=True))
    assert checked_out == [("/repo/dirty", "v1.0.0", None)]
    assert "--parallel is deprecated" in capsys.readouterr().err


def test_status_deprecated_parallel_acts_as_j4(monkeypatch, capsys):
    comps = [_comp("A", "/repo/A"), _comp("B", "/repo/B")]
    monkeypatch.setattr(mepo_status.MepoState, "read_state", lambda: comps)
    monkeypatch.setattr(
        GitRepository, "get_version", lambda self: ("v1.0.0", "t", True)
    )
    monkeypatch.setattr(GitRepository, "check_status", lambda self, *a, **kw: "")

    seen_workers = []

    class RecordingExecutor:
        def __init__(self, max_workers=None):
            seen_workers.append(max_workers)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def map(self, fn, *iterables):
            return map(fn, *iterables)

    monkeypatch.setattr(mepo_status, "ThreadPoolExecutor", RecordingExecutor)

    mepo_status.run(
        SimpleNamespace(
            ignore_permissions=False,
            nocolor=True,
            hashes=False,
            parallel=True,
            jobs=None,
        )
    )
    captured = capsys.readouterr()
    assert "--parallel is deprecated" in captured.err
    assert "Warning:" not in captured.out
    assert seen_workers == [4]

    # Explicit -j overrides --parallel's default of 4
    mepo_status.run(
        SimpleNamespace(
            ignore_permissions=False,
            nocolor=True,
            hashes=False,
            parallel=True,
            jobs=2,
        )
    )
    capsys.readouterr()
    assert seen_workers == [4, 2]


def test_parallel_compare_single_pass_and_order(monkeypatch, capsys):
    comps = [
        _comp("slow", "/repo/slow"),
        _comp("same", "/repo/same"),
        _comp("fast", "/repo/fast"),
    ]
    monkeypatch.setattr(mepo_compare.MepoState, "read_state", lambda: comps)

    version_calls = []

    def fake_get_version(self):
        path = self.get_local_path()
        version_calls.append(path)
        if path == "/repo/slow":
            time.sleep(0.05)
            return ("v2.0.0", "t", True)
        if path == "/repo/fast":
            return ("v3.0.0", "t", True)
        return ("v1.0.0", "t", True)

    monkeypatch.setattr(GitRepository, "get_version", fake_get_version)
    monkeypatch.setattr(GitRepository, "rev_list", lambda self, tag: tag)

    args = SimpleNamespace(all=False, nocolor=True, wrap=True, jobs=2)
    mepo_compare.run(args)

    # Each component is queried exactly once (not 3x)
    assert sorted(version_calls) == ["/repo/fast", "/repo/same", "/repo/slow"]
    out_lines = capsys.readouterr().out.splitlines()
    assert len(out_lines) == 4
    assert out_lines[2].startswith("slow ")
    assert out_lines[3].startswith("fast ")

    # Unchanged path
    version_calls.clear()
    monkeypatch.setattr(
        GitRepository, "get_version", lambda self: ("v1.0.0", "t", True)
    )
    mepo_compare.run(SimpleNamespace(all=False, nocolor=True, wrap=True, jobs=2))
    assert capsys.readouterr().out == "No repositories have changed\n"


def test_parallel_fetch(monkeypatch, capsys):
    comps = [_comp("A", "/repo/A"), _comp("B", "/repo/B"), _comp("C", "/repo/C")]
    monkeypatch.setattr(mepo_fetch.MepoState, "read_state", lambda: comps)

    fetched = []

    def fake_fetch(self, args):
        time.sleep(0.02)
        fetched.append(self.get_local_path())

    monkeypatch.setattr(GitRepository, "fetch", fake_fetch)

    mepo_fetch.run(SimpleNamespace(comp_name=[], jobs=2))
    assert sorted(fetched) == ["/repo/A", "/repo/B", "/repo/C"]
    out = capsys.readouterr().out
    for name in ("A", "B", "C"):
        assert f"Fetching " in out and name in out


def test_parallel_diff_preserves_order(monkeypatch, capsys):
    comps = [
        _comp("slow", "/repo/slow"),
        _comp("clean", "/repo/clean"),
        _comp("fast", "/repo/fast"),
    ]
    monkeypatch.setattr(mepo_diff.MepoState, "read_state", lambda: comps)
    monkeypatch.setattr(mepo_diff, "_get_relative_path", lambda p: p.lstrip("/"))

    def fake_run_diff(self, args, ignore_submodules=False):
        path = self.get_local_path()
        if path == "/repo/slow":
            time.sleep(0.05)
            return "slow.py"
        if path == "/repo/fast":
            return "fast.py"
        return ""

    monkeypatch.setattr(GitRepository, "run_diff", fake_run_diff)

    mepo_diff.run(SimpleNamespace(comp_name=[], jobs=2))
    out = capsys.readouterr().out
    assert out.startswith("Diffing...\n")
    assert out.index("slow (location: repo/slow):") < out.index(
        "fast (location: repo/fast):"
    )
    assert "clean" not in out


def test_git_version_check_for_filtered_submodules(monkeypatch, tmp_path):
    get_git_version.cache_clear()
    try:
        monkeypatch.setattr(
            shellcmd,
            "run",
            lambda cmd, output=None, **kw: "git version 2.39.3 (Apple Git-146)\n",
        )
        assert get_git_version() == (2, 39, 3)

        get_git_version.cache_clear()
        monkeypatch.setattr(
            shellcmd,
            "run",
            lambda cmd, output=None, **kw: "git version 2.35.1\n",
        )
        repo = GitRepository("origin", str(tmp_path / "clone"))
        with pytest.raises(RuntimeError, match="Git >= 2.36"):
            repo.clone(version="main", recurse=True, partial="blobless")

        # Without both recurse and partial, older git does not raise
        run_retries = Mock(return_value=(SimpleNamespace(returncode=0), 0))
        monkeypatch.setattr(shellcmd, "run_with_retries", run_retries)
        assert repo.clone(version="main", recurse=None, partial="blobless") == 0
        assert repo.clone(version="main", recurse=True, partial=None) == 0
    finally:
        get_git_version.cache_clear()
