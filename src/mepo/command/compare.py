from concurrent.futures import ThreadPoolExecutor
from shutil import get_terminal_size

from ..state import MepoState

from ..utilities import colors
from ..utilities import mepoconfig
from ..utilities.version import version_to_string
from ..utilities.version import sanitize_version_string

from ..git import GitRepository

VER_LEN = 30


def _get_component_versions(comp):
    git = GitRepository(comp.remote, comp.local)
    curr_ver = version_to_string(git.get_version(), git)
    orig_ver = version_to_string(comp.version, git)
    # This command is to try and work with git tag oddities
    curr_ver = sanitize_version_string(orig_ver, curr_ver, git)
    return orig_ver, curr_ver


def run(args):
    allcomps = MepoState.read_state()
    jobs = mepoconfig.resolve_jobs("compare", getattr(args, "jobs", None))
    if jobs > 1:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            versions = list(pool.map(_get_component_versions, allcomps))
    else:
        versions = [_get_component_versions(comp) for comp in allcomps]

    differing = [
        (comp, orig, curr)
        for comp, (orig, curr) in zip(allcomps, versions)
        if curr not in orig
    ]
    if not differing:
        print("No repositories have changed")
    else:
        entries = (
            list(zip(allcomps, versions))
            if args.all
            else [(comp, (orig, curr)) for comp, orig, curr in differing]
        )
        max_namelen = max(max(len(comp.name) for comp, _ in entries), 4)
        max_origlen = max(len(orig) for _, (orig, _) in entries)
        print_header(max_namelen, max_origlen)
        for comp, (orig_ver, curr_ver) in zip(allcomps, versions):
            print_cmp(
                comp.name,
                orig_ver,
                curr_ver,
                max_namelen,
                max_origlen,
                args.all,
                args.nocolor,
                args.wrap,
            )


def print_header(max_namelen, max_origlen):
    FMT_VAL = (max_namelen, max_namelen, max_origlen)
    FMTHEAD = "{:<%s.%ss} | {:<%ss} | {:<s}" % FMT_VAL
    print(FMTHEAD.format("Repo", "Original", "Current"))
    print(FMTHEAD.format("-" * 80, "-" * max_origlen, "-" * 7))


def print_cmp(
    name, orig, curr, name_width, orig_width, all_repos=False, nocolor=False, wrap=False
):
    name_blank = ""
    # if orig not in curr:
    if curr not in orig:
        if not nocolor:
            name = colors.RED + name + colors.RESET
            name_blank = colors.RED + name_blank + colors.RESET
            name_width += len(colors.RED) + len(colors.RESET)
    else:
        # This only prints differing repos unless --all is passed in
        if not all_repos:
            return
    FMT_VAL = (name_width, name_width, orig_width)

    FMT0 = "{:<%s.%ss} | {:<%ss} | {:<s}" % FMT_VAL
    FMT1 = "{:<%s.%ss} | {:<%ss}" % FMT_VAL
    FMT2 = "{:<%s.%ss} | {:>%ss} | {:<s}" % FMT_VAL

    columns, lines = get_terminal_size(fallback=(80, 20))

    if (not wrap) and (len(FMT0.format(name, orig, curr)) > columns):
        print(FMT1.format(name, orig + " ..."))
        print(FMT2.format(name_blank, "...", curr))
    else:
        print(FMT0.format(name, orig, curr))
