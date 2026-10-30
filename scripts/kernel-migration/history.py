#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from common import (branch_shape_issues, commit_subjects, commits_since,
                    git, migration_branches, resolve_mode, root, tree_mode)


def save(outfile, base, repo):
    base_sha = git("rev-parse", base, repo=repo).strip()
    lines = [
        "# kernel-migration history snapshot",
        "# base " + base + " " + base_sha,
        "# saved " + datetime.now(timezone.utc).isoformat(timespec="seconds"),
    ]
    names = migration_branches(repo, exclude=(base,))
    for branch in names:
        sha = git("rev-parse", branch, repo=repo).strip()
        subjects = commit_subjects(base_sha, branch, repo=repo)
        lines.append(branch + " " + sha + " " + str(len(subjects)))
        lines.extend("  " + s for s in subjects)
    Path(outfile).write_text("\n".join(lines) + "\n")
    print("saved", len(names), "branches to", outfile)


def load_snapshot(path):
    base = base_sha = None
    data = {}
    current = None
    for line in Path(path).read_text().splitlines():
        if line.startswith("# "):
            parts = line[2:].split()
            if parts and parts[0] == "base" and len(parts) >= 3:
                base, base_sha = parts[1], parts[2]
            continue
        if line.startswith("  "):
            if current:
                data[current]["subjects"].append(line[2:])
            continue
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) >= 3:
            current = parts[0]
            data[current] = {"sha": parts[1], "subjects": []}
    return base, base_sha, data


def saved_issues(saved, repo):
    issues = []
    sbase, sbase_sha, data = load_snapshot(saved)
    if not sbase or not sbase_sha:
        return [("snapshot", "unreadable", saved)]
    if git("cat-file", "-t", sbase_sha, repo=repo, check=False) != "commit\n":
        return [("snapshot", "base-missing", sbase, sbase_sha)]
    names = migration_branches(repo, exclude=(sbase,))
    for name, rec in data.items():
        if name not in names:
            issues.append((name, "branch-deleted", rec["sha"]))
            continue
        new_subjects = commit_subjects(sbase_sha, name, repo=repo)
        missing = list((Counter(rec["subjects"]) - Counter(new_subjects)).elements())
        added = list((Counter(new_subjects) - Counter(rec["subjects"])).elements())
        if missing:
            issues.append((name, "lost-subjects", missing))
        if added:
            issues.append((name, "new-subjects", added))
    for name in names:
        if name not in data:
            issues.append((name, "branch-new"))
    return issues


def verify(base, exceptions, saved, repo):
    expected = {}
    for item in exceptions or []:
        if "=" in item:
            name, count = item.split("=", 1)
            expected[name] = int(count)
    issues = []
    for branch in migration_branches(repo, exclude=(base,)):
        issues += branch_shape_issues(branch, commits_since(base, branch, repo), repo, expected.get(branch, 5))
    if saved:
        issues += saved_issues(saved, repo)
    print("issues", len(issues))
    for issue in issues:
        print(json.dumps(list(issue), ensure_ascii=False))


def reparent(onto, repo, preserve_dates=False):
    """Reparent every migration branch onto <onto> by rebuilding each
    commit tree as: <onto> tree + the branch's target/<t>/ subtree, plus
    readme/seed files at the readme commit and above. This is the ONLY
    supported reparent path: a tree-preserving reparent across a
    content-changing base silently reverts the base change in every
    branch (AGENTS.md). Fails loudly if the OLD branch carries changes
    outside its payload (purity), so nothing can be silently dropped."""
    from audit import extra_payload_prefixes, tree_purity_paths
    current = git("branch", "--show-current", repo=repo).strip()
    if current and current != onto:
        raise SystemExit(
            f"reparent rewrites target branch refs: check out '{onto}' "
            f"first (currently on '{current}')")
    onto_sha = git("rev-parse", onto, repo=repo).strip()
    moved = []
    problems = []
    for branch in migration_branches(repo, exclude=(onto,)):
        tip = git("rev-parse", branch, repo=repo).strip()
        log = git("log", "--format=%H %s", tip, repo=repo).strip().splitlines()
        entries = [(l.split()[0], l.split(" ", 1)[1]) for l in log[:8]]
        try:
            idx14 = next(i for i, (_, s) in enumerate(entries) if "(1/4)" in s)
        except StopIteration:
            problems.append([branch, "no (1/4) commit found"])
            continue
        chain = entries[:idx14 + 1]
        # old base = the 1/4 commit's parent
        old_base = git("rev-parse", chain[-1][0] + "^", repo=repo).strip()
        if old_base == onto_sha:
            continue
        # old-branch purity: the rebuild carries only the payload subtree,
        # readme/seed roots and documented extra-payload allowances. Every
        # other difference between the old tip and the old base is a branch
        # change that the rebuild would silently lose -- refuse and let a
        # human carry it (an added file absent from the new base included;
        # the old "ignore paths the new base also dropped" filter is what
        # silently lost qualcommbe's ath12k mac80211 patch).
        dropped = tree_purity_paths(branch, old_base, repo)
        if dropped:
            problems.append([branch, "old branch not pure vs old base", dropped[:4]])
            continue
        sub = "target/linux/" + branch
        # readme/seed files of the branch (from the tip tree)
        payload_roots = []
        for p in git("ls-tree", "--name-only", tip, repo=repo).split():
            if p == f"readme.{branch}.md" or (p.startswith("knowngood") and p.endswith(".config")):
                blob = git("rev-parse", f"{tip}:{p}", repo=repo).strip()
                payload_roots.append((p, blob))
        # documented extra-payload files (e.g. qualcommbe's ath12k patch)
        extra_roots = []
        for p in git("ls-tree", "-r", "--name-only", tip, repo=repo).split():
            if any(p.startswith(pfx) for pfx in extra_payload_prefixes(branch)):
                blob = git("rev-parse", f"{tip}:{p}", repo=repo).strip()
                extra_roots.append((p, blob))
        prev = onto_sha
        for sha, subj in reversed(chain):
            old_tree = git("rev-parse", sha + "^{tree}", repo=repo).strip()
            nt = merged_tree(onto_sha, old_tree, sub, repo)
            # carry the payload root files from the tip tree for the readme
            # commit and every commit above it (they were added there)
            if payload_roots and _commit_has_payload(sha, repo):
                nt = add_root_files(nt, [(p, b, _tree_mode(old_tree, p, repo) or "100644")
                                         for p, b in payload_roots
                                         if _root_file_in_tree(p, old_tree, repo)], repo)
            # extra-payload files enter at the commit whose old tree has
            # them (no _commit_has_payload gate: they may postdate readme)
            if extra_roots:
                adds = [(p, git("rev-parse", f"{old_tree}:{p}", repo=repo).strip(),
                         _tree_mode(old_tree, p, repo) or "100644")
                        for p, _ in extra_roots if _root_file_in_tree(p, old_tree, repo)]
                if adds:
                    nt = add_root_files(nt, adds, repo)
            msg = git("log", "-1", "--format=%B", sha, repo=repo)
            prev = commit_tree(nt, prev, msg, repo, sha,
                               refresh_dates=not preserve_dates)
        git("update-ref", "refs/heads/" + branch, prev, repo=repo)
        moved.append(branch)
    print(f"reparented {len(moved)} branches onto {onto_sha[:9]}")
    for pr in problems:
        print("PROBLEM", json.dumps(pr))
    return moved, problems


def _commit_has_payload(sha, repo):
    """True if the commit tree contains payload root files (readme/knowngood)
    -- i.e. the readme commit or anything above it."""
    out = git("ls-tree", "--name-only", sha, repo=repo).split()
    return any(p.startswith("readme.") or p.startswith("knowngood") for p in out)


def _root_file_in_tree(path, tree, repo):
    return subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{tree}:{path}"],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode == 0


def _tree_mode(tree, path, repo):
    return tree_mode(tree, path, repo)


def _resolve_mode(base_tree, tip_tree, path, repo, override=None):
    return resolve_mode(base_tree, tip_tree, path, repo, override)


def merged_tree(new_tree, old_tree, sub, repo):
    import subprocess
    idx = f"/tmp/opencode/kernel-migration/reparent-index-{os.getpid()}"
    Path(idx).parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GIT_INDEX_FILE=idx)
    subprocess.run(["git", "-C", repo, "read-tree", new_tree], env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{new_tree}:{sub}"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        subprocess.run(["git", "-C", repo, "rm", "-r", "--cached", "-q", "-f", "--", sub],
                       env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{old_tree}:{sub}"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        subprocess.run(["git", "-C", repo, "read-tree", f"--prefix={sub}/", f"{old_tree}:{sub}"],
                       env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out = subprocess.run(["git", "-C", repo, "write-tree"], env=env, check=True,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return out.stdout.decode().strip()


def add_root_files(tree, adds, repo):
    """adds: list of (path, blob) or (path, blob, mode) tuples."""
    import subprocess
    idx = f"/tmp/opencode/kernel-migration/reparent-index-{os.getpid()}"
    Path(idx).parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GIT_INDEX_FILE=idx)
    subprocess.run(["git", "-C", repo, "read-tree", tree], env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for entry in adds:
        p, blob = entry[0], entry[1]
        mode = entry[2] if len(entry) > 2 else "100644"
        subprocess.run(["git", "-C", repo, "update-index", "--add", "--cacheinfo",
                        f"{mode},{blob},{p}"], env=env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out = subprocess.run(["git", "-C", repo, "write-tree"], env=env, check=True,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return out.stdout.decode().strip()


def commit_tree(tree, parent, msg, repo, source=None, refresh_dates=False):
    """Rebuild a commit preserving author/committer identity from <source>.
    With refresh_dates (rebase semantics) the committer date is set to now:
    author dates keep authorship history, committer dates keep the branch's
    own commits sorting above the base tip in date-ordered listings.
    `git log --format=%B` appends the format terminator, so the message is
    normalized to exactly one trailing newline before reuse."""
    import subprocess
    msg = msg.rstrip("\n") + "\n"
    env = dict(os.environ)
    if source:
        meta = git("log", "-1", "--format=%an%x00%ae%x00%aI%x00%cn%x00%ce",
                   source, repo=repo).split("\x00", 6)
        env.update(GIT_AUTHOR_NAME=meta[0], GIT_AUTHOR_EMAIL=meta[1], GIT_AUTHOR_DATE=meta[2],
                   GIT_COMMITTER_NAME=meta[3], GIT_COMMITTER_EMAIL=meta[4])
        if not refresh_dates:
            env["GIT_COMMITTER_DATE"] = git(
                "log", "-1", "--format=%cI", source, repo=repo).strip()
    out = subprocess.run(["git", "-C", repo, "commit-tree", tree, "-p", parent],
                         input=msg.encode(), env=env, check=True, stdout=subprocess.PIPE)
    return out.stdout.decode().strip()


def _branch_guard(branch, repo):
    """Refuse to modify a branch ref while a different branch is checked
    out — a git reset --mixed would clobber the wrong worktree/index."""
    current = git("branch", "--show-current", repo=repo).strip()
    if current and current != branch:
        raise SystemExit(
            f"refusing to modify '{branch}': checked out on '{current}'. "
            "Switch to the target branch (or detach HEAD) first.")


def _owner_index(path, branch, chain_len):
    """Which chain commit (0-based, oldest first) owns a path.
    Generic chain: 0=1/4  1=2/4  2=3/4  3=4/4  4=feed  5=helpers
    Target chain:  0=1/4  1=2/4  2=3/4  3=4/4  4=readme
    """
    import re
    if branch == "generic":
        if re.search(r"/(pending|backport|hack)-7\.4/", path):
            return 2  # 3/4: update patches
        if re.search(r"/files(-7\.4)?/", path):
            return 2  # 3/4: patch-adjacent file content
        if re.search(r"/config-7\.4$", path) or path.endswith("/kernel-7.4"):
            return 3  # 4/4: fix configuration
        if re.match(r"^include/", path) \
           or re.match(r"^package/.*\.mk$", path) \
           or path.endswith("/config-filter"):
            return 3  # 4/4: build-system changes
        return chain_len - 1  # helpers (scripts/, AGENTS.md, KERNEL-*.md)
    # target branch
    if re.search(r"/patches-7\.4/", path) or re.search(r"/files(-7\.4)?/", path):
        return 2  # 3/4: update patches
    if re.search(r"/config-7\.4$", path):
        return 3  # 4/4: fix configuration (root or subtarget)
    if re.match(r"^target/linux/[^/]+/Makefile$", path):
        return 3  # 4/4: KERNEL_TESTING_PATCHVER
    if re.match(rf"^target/linux/{branch}/", path):
        return 0  # 1/4: target tree state (dts, image/*.mk, base-files, ...)
    from audit import extra_payload_prefixes
    if any(path.startswith(pfx) for pfx in extra_payload_prefixes(branch)):
        return chain_len - 1  # documented extra-payload (non-migration commit)
    # readme/knowngood seeds live in the implementation-readme commit --
    # NOT the chain tail (qualcommbe carries a non-migration commit above)
    return chain_len - 2 if chain_len > 5 else chain_len - 1


def _verify_chain_shape(branch, base_sha, tip, repo):
    """Shape check for a rebuilt chain: (1/4) present and oldest, (4/4)
    present, 1/4 parent == base. commit_subjects returns oldest-first
    (--reverse), so subjects[0] is the oldest commit."""
    subjects = commit_subjects(base_sha, tip, repo=repo)
    problems = []
    if not any("(1/4)" in s for s in subjects):
        problems.append(f"no (1/4) commit in {branch} chain")
    if not any("(4/4)" in s for s in subjects):
        problems.append(f"no (4/4) commit in {branch} chain")
    if subjects and "(1/4)" not in subjects[0]:
        problems.append(
            f"{branch} commit order wrong: oldest commit is "
            f"'{subjects[0][:50]}', expected (1/4)")
    for line in git("log", "--format=%H %s", tip, repo=repo).splitlines():
        sha, subj = line.split(" ", 1)
        if "(1/4)" in subj:
            parent = git("rev-parse", sha + "^", repo=repo).strip()
            if parent != base_sha:
                problems.append(
                    f"{branch} 1/4 parent {parent[:9]} != base {base_sha[:9]}")
            break
    return problems


def _tree_has(commit, path, repo):
    return bool(git("ls-tree", commit, "--", path, repo=repo, check=False).strip())


def _deletion_owner(path, branch, chain, chain_len, repo):
    """Owner for a deletion: a path that exists in 1/4 is deleted in 2/4;
    a path only added in 3/4 is removed from 3/4 (never existed in 1/4/2/4)."""
    if chain_len > 0 and _tree_has(chain[0][0], path, repo):
        return 1
    if chain_len > 2 and _tree_has(chain[2][0], path, repo):
        return 2
    return _owner_index(path, branch, chain_len)


def fold_patches(branch, files, repo, preserve_dates=False, owner_override=None,
                 mode_overrides=None):
    """Rebuild the branch chain with the specified worktree files updated
    in their owning commit (3/4 for patches, 4/4 for config, helpers or
    readme for scripts/readme, 1/4 for non-versioned target files). A path
    that exists in the branch tree but NOT in the worktree is folded as a
    deletion; a path missing from both is a typo and refused.
    Verifies chain shape after rebuild.

    Deletions default to their natural owner: a path present in 1/4 is
    deleted in 2/4; one added only in 3/4 is removed from 3/4 (fall back to
    the branch's normal owner).  To keep a path in 2/4 with one content and
    modify it in 3/4 (e.g. repairing a delete-then-add), fold the 1/4
    content with `--owner 1` first, then the 3/4 content with `--owner 2`.

    Modes are preserved: a file keeps the mode it has in the base tree
    (or the branch tip for files the branch added), so folding content in
    never silently drops an execute bit.  `mode_overrides` maps a path to
    an explicit mode for the rare case where the mode must change."""
    import subprocess as sp
    _branch_guard(branch, repo)

    tip = git("rev-parse", branch, repo=repo).strip()
    log = git("log", "--format=%H %s", tip, repo=repo).strip().splitlines()
    entries = [(l.split()[0], l.split(" ", 1)[1]) for l in log[:12]]
    idx14 = next(i for i, (_, s) in enumerate(entries) if "(1/4)" in s)
    chain = list(reversed(entries[:idx14 + 1]))  # oldest first
    chain_len = len(chain)
    base_sha = git("rev-parse", chain[0][0] + "^", repo=repo).strip()
    base_tree = git("rev-parse", base_sha + "^{tree}", repo=repo).strip()
    tip_tree = git("rev-parse", tip + "^{tree}", repo=repo).strip()

    tip_tree_files = set(git("ls-tree", "-r", "--name-only", tip,
                             repo=repo).split())
    updates, deletions = [], []
    for f in files:
        if Path(repo, f).is_symlink() or Path(repo, f).is_file():
            updates.append(f)
        elif f in tip_tree_files:
            deletions.append(f)
        else:
            raise SystemExit(f"worktree file not found and not in branch "
                             f"tree (typo?): {f}")

    blobs = {}
    owners = {}
    modes = {}
    overrides = mode_overrides or {}
    for f in updates:
        if Path(repo, f).is_symlink():
            # `git hash-object` follows symlinks; hash the link target text
            r = sp.run(["git", "-C", repo, "hash-object", "-w", "--stdin"],
                       input=os.readlink(Path(repo, f)).encode(),
                       stdout=sp.PIPE, check=True)
        else:
            r = sp.run(["git", "-C", repo, "hash-object", "-w", f],
                       stdout=sp.PIPE, check=True)
        blobs[f] = r.stdout.decode().strip()
        owners[f] = _owner_index(f, branch, chain_len)
        modes[f] = _resolve_mode(base_tree, tip_tree, f, repo, overrides.get(f))
    for f in deletions:
        owners[f] = _deletion_owner(f, branch, chain, chain_len, repo)
    if owner_override is not None:
        for f in owners:
            owners[f] = owner_override
    for f, oi in sorted(owners.items(), key=lambda x: x[1]):
        kind = "delete" if f in deletions else "update"
        mode = modes.get(f, "-")
        print(f"  {kind} {f}: owner {oi} ({chain[oi][1][:40]}) mode {mode}")

    idx_dir = Path("/tmp/opencode/kernel-migration")
    idx_dir.mkdir(parents=True, exist_ok=True)
    idx = idx_dir / f"fold-idx-{os.getpid()}"
    prev = base_sha
    new_shas = []
    for i, (old_sha, subj) in enumerate(chain):
        old_tree = git("rev-parse", old_sha + "^{tree}", repo=repo).strip()
        idx.unlink(missing_ok=True)
        env = dict(os.environ, GIT_INDEX_FILE=str(idx))
        sp.run(["git", "-C", repo, "read-tree", old_tree], env=env, check=True,
               stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        for f in updates:
            if i >= owners[f]:
                sp.run(["git", "-C", repo, "update-index", "--add",
                        "--cacheinfo", f"{modes[f]},{blobs[f]},{f}"],
                       env=env, check=True,
                       stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        for f in deletions:
            if i >= owners[f]:
                sp.run(["git", "-C", repo, "update-index", "--force-remove",
                        "--", f],
                       env=env, check=True,
                       stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        r = sp.run(["git", "-C", repo, "write-tree"], env=env, check=True,
                   stdout=sp.PIPE, stderr=sp.DEVNULL)
        new_tree = r.stdout.decode().strip()
        idx.unlink(missing_ok=True)
        msg = git("log", "-1", "--format=%B", old_sha, repo=repo)
        new_sha = commit_tree(new_tree, prev, msg, repo, old_sha,
                              refresh_dates=not preserve_dates)
        new_shas.append(new_sha)
        prev = new_sha

    problems = _verify_chain_shape(branch, base_sha, prev, repo)
    if problems:
        for p in problems:
            print(f"SHAPE PROBLEM: {p}")
        raise SystemExit("chain shape check failed — ref not updated")

    git("update-ref", f"refs/heads/{branch}", prev, tip, repo=repo)

    current = git("branch", "--show-current", repo=repo).strip()
    if current == branch:
        git("reset", "--mixed", prev, repo=repo)
        for f in updates:
            git("checkout", "--", f, repo=repo)

    changed = sum(1 for i, (old_sha, _) in enumerate(chain)
                  if git("rev-parse", old_sha + "^{tree}", repo=repo).strip()
                  != git("rev-parse", new_shas[i] + "^{tree}", repo=repo).strip())
    print(f"folded {len(files)} file(s) into {branch}: "
          f"{tip[:9]} -> {prev[:9]} ({changed}/{chain_len} commit trees changed, "
          f"shape OK)")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    save_parser = sub.add_parser("save")
    save_parser.add_argument("outfile")
    save_parser.add_argument("--base", default="generic")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--base", default="generic")
    verify_parser.add_argument("--saved")
    verify_parser.add_argument("--exceptions", action="append", default=[])
    reparent_parser = sub.add_parser("reparent")
    reparent_parser.add_argument("--onto", required=True)
    reparent_parser.add_argument("--preserve-dates", action="store_true")
    fold_parser = sub.add_parser("fold-patches")
    fold_parser.add_argument("branch")
    fold_parser.add_argument("files", nargs="+")
    fold_parser.add_argument("--preserve-dates", action="store_true")
    fold_parser.add_argument("--owner", type=int, default=None)
    fold_parser.add_argument("--mode", action="append", default=[],
                              metavar="PATH=MODE",
                              help="force a mode (e.g. 100755) for a folded "
                                   "file; default: keep the mode from the base "
                                   "tree")
    args = parser.parse_args()
    repo = root()
    if args.cmd == "save":
        save(args.outfile, args.base, repo)
    elif args.cmd == "reparent":
        reparent(args.onto, repo, preserve_dates=args.preserve_dates)
    elif args.cmd == "fold-patches":
        overrides = {}
        for item in args.mode:
            if "=" not in item:
                raise SystemExit(f"--mode expects PATH=MODE, got {item!r}")
            path, mode = item.rsplit("=", 1)
            overrides[path] = mode
        fold_patches(args.branch, args.files, repo,
                     preserve_dates=args.preserve_dates,
                     owner_override=args.owner,
                     mode_overrides=overrides)
    else:
        verify(args.base, args.exceptions, args.saved, repo)


if __name__ == "__main__":
    main()
