#!/usr/bin/env python3
"""Scan target branches for stale (1/4) copies of the 6.18 tree.

Each target branch's (1/4) commit froze a copy of patches-6.18 / config-6.18 /
files-6.18 as patches-7.4 / config-7.4 / files-7.4. If the upstream 6.18 tree
changes afterwards (new, rewritten or deleted patches, refreshed configs or
files-6.18), the frozen 7.4 copy silently drifts. Compare the (1/4) blobs with
the current generic 6.18 blobs and classify each drift:

  stale-clean     1/4 and tip still hold the old blob (no local work)
  stale-aligned   tip already holds the current 6.18 blob (3/4 synced it)
  stale-modified  tip differs from both (2/4 deletion or 3/4 re-anchor)
  stale-new       file added upstream since 1/4 (missing from 7.4)
  stale-deleted   file deleted upstream since 1/4 (still in 7.4)

--apply performs the mechanical copyfix for stale-clean / stale-aligned /
stale-new / stale-deleted files: syncs the 7.4 copy to the current 6.18
content (or removes/creates it) and folds the change into the (1/4) commit.
Everything else is left for manual review. Config drift is only reported by
default; a kconfig sweep is required after any (1/4) content change.

Usage: drift_scan.py [--targets <t> ...] [--apply] [--verbose]
"""
import argparse
import subprocess

from common import branches, git, git_bytes, root

OLD = "6.18"
NEW = "7.4"
FOLD_OWNER = 0  # 0-based chain index: 0 = (1/4), fix the copy itself


def find_commit(repo, branch, tag):
    for l in git("log", "--format=%H %s", branch, repo=repo).splitlines():
        subj = l.split(" ", 1)[1]
        if f"({tag})" in subj and "generic" not in subj:
            return l.split()[0]
    raise SystemExit(f"no ({tag}) commit in {branch}")


def to_old(path):
    """Map a versioned 7.4 path to its 6.18 counterpart, or None."""
    if f"/patches-{NEW}/" in path:
        return path.replace(f"/patches-{NEW}/", f"/patches-{OLD}/", 1)
    if f"/files-{NEW}/" in path:
        return path.replace(f"/files-{NEW}/", f"/files-{OLD}/", 1)
    if path.endswith(f"/config-{NEW}"):
        return path[: -len(NEW)] + OLD
    return None


def to_new(path):
    if f"/patches-{OLD}/" in path:
        return path.replace(f"/patches-{OLD}/", f"/patches-{NEW}/", 1)
    if f"/files-{OLD}/" in path:
        return path.replace(f"/files-{OLD}/", f"/files-{NEW}/", 1)
    if path.endswith(f"/config-{OLD}"):
        return path[: -len(OLD)] + NEW
    return None


def tree_blobs(repo, ref, prefix):
    out = {}
    for line in git("ls-tree", "-r", ref, "--", prefix,
                    repo=repo).splitlines():
        if "\t" not in line:
            continue
        meta, path = line.split("\t", 1)
        parts = meta.split()
        if len(parts) >= 3 and parts[1] == "blob":
            out[path] = parts[2]
    return out


def scan_target(repo, t):
    c1 = find_commit(repo, t, "1/4")
    prefix = f"target/linux/{t}"
    b1 = tree_blobs(repo, c1, prefix)
    tip = tree_blobs(repo, t, prefix)
    old = {}
    for path, sha in tree_blobs(repo, "generic", prefix).items():
        n = to_new(path)
        if n:
            old[n] = (path, sha)
    v73 = {p: sha for p, sha in b1.items() if to_old(p)}
    findings = []
    for path in sorted(set(v73) | set(old)):
        kind = "config" if path.endswith(f"/config-{NEW}") else "patch"
        if path in old and path not in v73:
            if path in tip:
                findings.append((path, kind, "upstream-added-present-locally",
                                 old[path][1]))
            else:
                findings.append((path, kind, "stale-new", old[path][1]))
            continue
        if path in v73 and path not in old:
            tsha = tip.get(path)
            if tsha is None:
                findings.append((path, kind, "stale-removed-locally",
                                 v73[path]))
            elif tsha == v73[path]:
                findings.append((path, kind, "stale-deleted", None))
            else:
                findings.append((path, kind, "stale-modified", None))
            continue
        s1, s6 = v73[path], old[path][1]
        if s1 == s6:
            continue
        tsha = tip.get(path)
        if tsha == s1:
            findings.append((path, kind, "stale-clean", s6))
        elif tsha == s6:
            findings.append((path, kind, "stale-aligned", s6))
        else:
            findings.append((path, kind, "stale-modified", None))
    return findings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", nargs="+", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    repo = root()
    known = set(branches(repo))
    if args.targets:
        targets = args.targets
    else:
        targets = sorted(
            d.name for d in (repo / "target/linux").iterdir()
            if d.is_dir() and d.name != "generic" and d.name in known)
    orig = git("branch", "--show-current", repo=repo).strip()
    total = 0
    touched = []
    swept = []
    try:
        for t in targets:
            findings = scan_target(repo, t)
            if not findings:
                if args.verbose:
                    print(f"{t}: clean")
                continue
            total += len(findings)
            counts = {}
            for _, _, cls, _ in findings:
                counts[cls] = counts.get(cls, 0) + 1
            print(f"{t}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
            for path, kind, cls, _ in findings:
                print(f"  {cls:24s} {path}")
            if not args.apply:
                continue
            fixes = []
            for path, kind, cls, blob in findings:
                if cls in ("stale-clean", "stale-aligned", "stale-new"):
                    fixes.append((path, blob))
                elif cls == "stale-deleted":
                    fixes.append((path, None))
            if not fixes:
                continue
            if git("branch", "--show-current", repo=repo).strip() != t:
                git("switch", "-q", t, repo=repo)
            for path, blob in fixes:
                dst = repo / path
                if blob is None:
                    dst.unlink(missing_ok=True)
                else:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(git_bytes("cat-file", "blob", blob, repo=repo))
            files = [p for p, _ in fixes]
            subprocess.run(["python3", "scripts/kernel-migration/history.py",
                            "fold-patches", t, "--owner", str(FOLD_OWNER), *files],
                           cwd=repo, check=True)
            touched.append(t)
            if any(p.endswith(f"/config-{NEW}") for p, _ in fixes):
                swept.append(t)
    finally:
        if orig and git("branch", "--show-current", repo=repo).strip() != orig:
            git("switch", "-q", orig, repo=repo)
    print(f"drift: {total} finding(s) in {len(targets)} target(s); "
          f"applied={touched}")
    if swept:
        print(f"kconfig sweep required after config 1/4 change: {swept}")


if __name__ == "__main__":
    main()
