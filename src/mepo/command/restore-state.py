import sys
from concurrent.futures import ThreadPoolExecutor

from ..state import MepoState
from ..git import GitRepository
from ..utilities.version import version_to_string
from ..utilities import colors


def run(args):
    print("Checking status...", flush=True)
    allcomps = MepoState.read_state()
    if getattr(args, "parallel", False):
        print(
            "Warning: --parallel is deprecated and will be removed in version 3.",
            file=sys.stderr,
        )
        with ThreadPoolExecutor(max_workers=4) as pool:
            result = list(pool.map(check_component_status, allcomps))
    else:
        result = [check_component_status(comp) for comp in allcomps]
    restore_state(allcomps, result)


def check_component_status(comp):
    git = GitRepository(comp.remote, comp.local)
    curr_ver = version_to_string(git.get_version(), git)
    return (curr_ver, git.check_status())


def restore_state(allcomps, result):
    for index, comp in enumerate(allcomps):
        git = GitRepository(comp.remote, comp.local)
        current_version = result[index][0].split(" ")[1]
        orig_version = comp.version.name
        if current_version != orig_version:
            print(
                colors.YELLOW
                + "Restoring "
                + colors.RESET
                + "{} to {} from {}.".format(
                    comp.name,
                    colors.GREEN + orig_version + colors.RESET,
                    colors.RED + current_version + colors.RESET,
                )
            )
            git.checkout(comp.version.name, recurse=comp.recurse_submodules)
