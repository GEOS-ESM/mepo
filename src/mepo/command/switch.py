from ..state import MepoState
from ..utilities import verify
from ..utilities import colors
from ..git import GitRepository


def run(args):
    allcomps = MepoState.read_state()
    comps2switch = _get_comps_to_switch(args.comp_name, allcomps)
    for comp in comps2switch:
        git = GitRepository(comp.remote, comp.local)
        branch = args.branch_name
        if not args.quiet:
            branch_y = colors.YELLOW + branch + colors.RESET
            if args.create:
                print(f"Creating and switching to branch {branch_y} in {comp.name}")
            else:
                print(f"Switching to {branch_y} in {comp.name}")
        git.switch(
            branch,
            create=args.create,
            detach=args.detach,
            recurse=comp.recurse_submodules,
        )


def _get_comps_to_switch(specified_comps, allcomps):
    comps_to_list = allcomps
    if specified_comps:
        verify.valid_components(specified_comps, allcomps)
        comps_to_list = [x for x in allcomps if x.name in specified_comps]
    return comps_to_list
