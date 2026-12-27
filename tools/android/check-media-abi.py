#!/usr/bin/env python3
"""Reject Android helper DSOs that compile but cannot bind their native media ABI."""
import argparse
import subprocess
import sys

def symbols(nm, file, mode):
    rows = subprocess.check_output([nm, "-D", "-P", mode, file], text=True).splitlines()
    return {parts[0].split("@", 1)[0] for row in rows if len(parts := row.split()) >= 2
            and (mode != "--undefined-only" or parts[1] == "U")}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--nm", required=True)
    p.add_argument("--renderer", required=True)
    p.add_argument("--helpers", required=True, nargs="+")
    args = p.parse_args()
    provided = symbols(args.nm, args.renderer, "--defined-only")
    entry_points = {"isolated_helper_main", "Java_org_telegram_platform_isolated_IsolatedHelperService_run"}
    for helper in args.helpers:
        missing = sorted(entry_points - symbols(args.nm, helper, "--defined-only"))
        if missing:
            sys.exit(f"{helper}: missing helper entry points {missing}")
        required = {name for name in symbols(args.nm, helper, "--undefined-only")
                    if name.startswith(("telegram_", "loom_", "tlottie_"))}
        # Absence of every native decode symbol is itself a broken artifact.
        missing = sorted(required - provided)
        if not required:
            sys.exit(f"{helper}: no native media imports")
        if missing:
            sys.exit(f"{helper}: renderer lacks {missing}")
        print(f"{helper}: both helper entries and {len(required)} renderer imports verified")

if __name__ == "__main__":
    main()
