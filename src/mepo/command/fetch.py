from concurrent.futures import ThreadPoolExecutor, as_completed

from ..state import MepoState
from ..utilities import colors
from ..utilities import mepoconfig
from ..utilities import verify
from ..git import GitRepository


def run(args):
    allcomps = MepoState.read_state()
    comps2fetch = _get_comps_to_list(args.comp_name, allcomps)
    jobs = mepoconfig.resolve_jobs("fetch", getattr(args, "jobs", None))
    if jobs > 1:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = {
                pool.submit(GitRepository(comp.remote, comp.local).fetch, args): comp
                for comp in comps2fetch
            }
            for fut in as_completed(futures):
                comp = futures[fut]
                fut.result()
                print("Fetching %s" % colors.YELLOW + comp.name + colors.RESET)
    else:
        for comp in comps2fetch:
            git = GitRepository(comp.remote, comp.local)
            print("Fetching %s" % colors.YELLOW + comp.name + colors.RESET)
            git.fetch(args)


def _get_comps_to_list(specified_comps, allcomps):
    comps_to_list = allcomps
    if specified_comps:
        verify.valid_components(specified_comps, allcomps)
        comps_to_list = [x for x in allcomps if x.name in specified_comps]
    return comps_to_list
