#!/usr/bin/env python3
"""Carry prior reviewed work from refs/backup/<target>.old onto a re-derived
target branch.

For each patch deleted in the old (2/4) commit and each patch modified in the
old (3/4) commit, compare the old (1/4) blob with the new (1/4) blob (the
current 6.18 copy):
  - identical -> the upstream 6.18 content is unchanged, so the reviewed work
    still applies: delete the patch again (folded into 2/4) or copy the old
    3/4 blob (folded into 3/4);
  - different -> upstream changed the patch; leave it for
    `replay.py --classify --snapshots`.

Only files whose current tip blob still equals the new 1/4 blob are touched;
anything already modified on the new branch is reported for manual review.

Usage: carryover.py <target> [--dry-run]
"""
import argparse
import subprocess

from common import git, git_bytes, root


def ns(repo, sha):
    """name -> status map for a commit diff."""
    m = {}
    for line in git("diff-tree", "-r", "--name-status", "--no-renames", sha,
                    repo=repo).splitlines():
        p = line.split("\t")
        if len(p) >= 2:
            m[p[1]] = p[0]
    return m


def find_commit(repo, branch, tag):
    for l in git("log", "--format=%H %s", branch, repo=repo).splitlines():
        subj = l.split(" ", 1)[1]
        if f"({tag})" in subj and "generic" not in subj:
            return l.split()[0]
    raise SystemExit(f"no ({tag}) commit in {branch}")


def blob(repo, treeish, path):
    return git("rev-parse", "--verify", "--quiet", f"{treeish}:{path}",
               repo=repo, check=False).strip()


def carry(repo, t, dry_run=False):
    """Carry old 2/4 deletions and 3/4 modifications onto branch t."""
    old = f"refs/backup/{t}.old"
    c1_old = find_commit(repo, old, "1/4")
    c2_old = find_commit(repo, old, "2/4")
    c3_old = find_commit(repo, old, "3/4")
    c1_new = find_commit(repo, t, "1/4")
    prefix = f"target/linux/{t}/patches-7.4/"
    patches = repo / "target/linux" / t / "patches-7.4"
    deleted, carried, already, review = [], [], [], []
    for p, st in ns(repo, c2_old).items():
        if st != "D" or not p.startswith(prefix):
            continue
        name = p.rsplit("/", 1)[1]
        old1 = blob(repo, c1_old, p)
        new1 = blob(repo, c1_new, p)
        tip = blob(repo, t, p)
        if not old1:
            review.append(f"{name} (deleted in old 2/4, missing in old 1/4)")
        elif not new1:
            already.append(name)  # deletion was carried into the new 1/4
        elif old1 != new1:
            review.append(f"{name} (deleted in old 2/4, content changed)")
        elif not tip:
            already.append(name)
        elif tip != new1:
            review.append(f"{name} (deleted in old 2/4, modified on new branch)")
        else:
            deleted.append(name)
    for p, st in ns(repo, c3_old).items():
        if st != "M" or not p.startswith(prefix):
            continue
        name = p.rsplit("/", 1)[1]
        old1 = blob(repo, c1_old, p)
        new1 = blob(repo, c1_new, p)
        tip = blob(repo, t, p)
        new3 = blob(repo, c3_old, p)
        if not old1:
            review.append(f"{name} (3/4 changed, missing in old 1/4)")
        elif not new1:
            review.append(f"{name} (3/4 changed, absent from new 1/4)")
        elif old1 != new1:
            review.append(f"{name} (3/4 changed, content changed upstream)")
        elif not tip:
            review.append(f"{name} (3/4 changed, deleted on new branch)")
        elif tip == new3:
            already.append(name)
        elif tip != new1:
            review.append(f"{name} (3/4 changed, modified on new branch)")
        else:
            carried.append(name)
    print(f"  carry: deleted={len(deleted)} carried={len(carried)} "
          f"already={len(already)} review={len(review)}")
    for s in review:
        print(f"    left for review: {s}")
    if dry_run:
        for n in deleted:
            print(f"    would delete: {n}")
        for n in carried:
            print(f"    would carry: {n}")
        return
    if deleted:
        for n in deleted:
            (patches / n).unlink(missing_ok=True)
        files = [f"target/linux/{t}/patches-7.4/{n}" for n in deleted]
        subprocess.run(["python3", "scripts/kernel-migration/history.py",
                        "fold-patches", t, "--owner", "1", *files],
                       cwd=repo, check=True)
    if carried:
        for n in carried:
            p = f"target/linux/{t}/patches-7.4/{n}"
            (patches / n).write_bytes(
                git_bytes("cat-file", "blob", f"{c3_old}:{p}", repo=repo))
        files = [f"target/linux/{t}/patches-7.4/{n}" for n in carried]
        subprocess.run(["python3", "scripts/kernel-migration/history.py",
                        "fold-patches", t, *files], cwd=repo, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    repo = root()
    t = args.target
    if not git("rev-parse", "--verify", "--quiet",
               f"refs/backup/{t}.old", repo=repo, check=False).strip():
        raise SystemExit(f"missing backup ref refs/backup/{t}.old")
    if not args.dry_run and git("branch", "--show-current",
                                repo=repo).strip() != t:
        git("switch", "-q", t, repo=repo)
    carry(repo, t, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
