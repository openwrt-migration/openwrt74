#!/usr/bin/env python3
"""Re-derive a target branch from the current 6.18 tree.

Full procedure (bcm27xx model):
  backup old branch -> new chain on generic -> 1/4 verbatim copy of the
  current patches-<old>/config-<old>/files-<old> -> empty 2/4 and 3/4
  placeholders -> 4/4 Makefile KERNEL_TESTING_PATCHVER -> readme+seeds.

With --carry, prior reviewed work is carried over before classifying:
  - old 2/4 deletions whose 6.18 content is unchanged since the old 1/4 are
    deleted again in the new 2/4 (content changed upstream -> left to classify);
  - old 3/4 modifications whose old 1/4 content equals the current 6.18
    content are copied into the new 3/4 (changed upstream -> left to classify).
Only patches new or changed upstream need `replay.py --classify --snapshots`.

Usage: rederive.py <target> [--carry]
"""
import argparse
import re

from carryover import carry
from common import git, git_bytes, root

AUTHOR = ["-c", "user.name=fanboy", "-c", "user.email=fanboy@openwrt.org"]


def ls(repo, treeish):
    """List a tree; a missing path (e.g. no files-6.18) is an empty result."""
    return [l for l in git("ls-tree", "-r", "--name-only", treeish,
                           repo=repo, check=False).splitlines() if l]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--carry", action="store_true",
                    help="carry prior 2/4 deletions and 3/4 re-anchors")
    args = ap.parse_args()
    repo = root()
    t = args.target

    base = git("rev-parse", "generic", repo=repo).strip()
    old = git("rev-parse", t, repo=repo).strip()
    rootdir = repo / "target/linux" / t
    # Gather the 1/4 content BEFORE touching any ref: a failure here must
    # leave the branch intact (a deleted branch is only recoverable via the
    # backup ref otherwise).
    p6 = ls(repo, f"{base}:target/linux/{t}/patches-6.18")
    cfg_sources = [f for f in ls(repo, f"{base}:target/linux/{t}")
                   if re.match(r"^(.*/)?config-6\.18$", f)]
    f6 = ls(repo, f"{base}:target/linux/{t}/files-6.18")

    git("update-ref", f"refs/backup/{t}.old", old, repo=repo)
    print(f"  backup refs/backup/{t}.old -> {old[:9]}")

    if git("branch", "--show-current", repo=repo).strip() != "generic":
        git("switch", "-q", "generic", repo=repo)
    git("branch", "-D", t, repo=repo)
    git("switch", "-q", "-c", t, "generic", repo=repo)

    (rootdir / "patches-7.4").mkdir(parents=True, exist_ok=True)
    for f in p6:
        dst = rootdir / "patches-7.4" / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(git_bytes("cat-file", "blob",
                                  f"{base}:target/linux/{t}/patches-6.18/{f}",
                                  repo=repo))
    print(f"  patches-7.4: {len(p6)} files")
    # config-6.18 at any depth -> config-7.4
    cfgs = []
    for f in cfg_sources:
        m = re.match(r"^(.*/)?config-6\.18$", f)
        dst = rootdir / (m.group(1) or "") / "config-7.4"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(git_bytes("cat-file", "blob",
                                  f"{base}:target/linux/{t}/{f}", repo=repo))
        cfgs.append(str(dst.relative_to(repo)))
    print(f"  config-7.4: {cfgs}")
    # files-6.18 -> files-7.4
    for f in f6:
        dst = rootdir / "files-7.4" / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(git_bytes("cat-file", "blob",
                                  f"{base}:target/linux/{t}/files-6.18/{f}",
                                  repo=repo))
    if f6:
        print(f"  files-7.4: {len(f6)} files")

    git("add", f"target/linux/{t}", repo=repo)
    git(*AUTHOR, "commit", "-q", "-m",
        f"{t} 7.4 (1/4): copy patches and config from 6.18", repo=repo)
    git(*AUTHOR, "commit", "-q", "--allow-empty", "-m",
        f"{t} 7.4 (2/4): delete outdated backports", repo=repo)
    git(*AUTHOR, "commit", "-q", "--allow-empty", "-m",
        f"{t} 7.4 (3/4): update patches", repo=repo)

    # 4/4: Makefile
    mk = rootdir / "Makefile"
    s = mk.read_text()
    if "KERNEL_TESTING_PATCHVER" not in s:
        m = re.search(r"^KERNEL_PATCHVER:=\S+\n", s, re.M)
        if not m:
            raise SystemExit("KERNEL_PATCHVER line not found in Makefile")
        s = s[:m.end()] + "KERNEL_TESTING_PATCHVER:=7.4\n" + s[m.end():]
        mk.write_text(s)
    git("add", f"target/linux/{t}/Makefile", repo=repo)
    git(*AUTHOR, "commit", "-q", "-m", f"{t} 7.4 (4/4): fix configuration",
        repo=repo)

    # readme + seeds from the old branch tip
    names = [n for n in git("ls-tree", "--name-only", old, repo=repo).splitlines()
             if n == f"readme.{t}.md" or re.fullmatch(r"knowngood\d*\.config", n)]
    for n in names:
        (repo / n).write_bytes(git_bytes("cat-file", "blob", f"{old}:{n}",
                                         repo=repo))
    git("add", *names, repo=repo)
    git(*AUTHOR, "commit", "-q", "-m", f"{t} 7.4 implementation readme",
        repo=repo)

    if args.carry:
        carry(repo, t)

    print(f"  chain: {git('log', '--format=%h %s', '-5', repo=repo).strip()}")
    print(f"  readme/seeds: {names}")



if __name__ == "__main__":
    main()
