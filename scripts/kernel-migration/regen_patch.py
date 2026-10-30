#!/usr/bin/env python3
import argparse
import atexit
import glob
import os
import re
import shutil
import subprocess
from pathlib import Path
from common import (diff_entry, disk_guard, full_version,
                    materialize_generic_series, restore_tree, root, snapshot_tree)


def run(cmd, cwd=None, stdin=None, check=False):
    kwargs = {"cwd": str(cwd) if cwd else None, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
    if stdin is not None:
        kwargs["stdin"] = stdin
    result = subprocess.run(cmd, **kwargs)
    if check and result.returncode:
        raise RuntimeError(" ".join(map(str, cmd)) + "\n" + result.stdout.decode(errors="replace"))
    return result


def tarball(repo, version):
    from common import version_key
    found = sorted(repo.glob("dl/linux-" + version + "*.tar.xz"),
                   key=lambda p: version_key(p.name), reverse=True)
    if not found:
        raise RuntimeError("no tarball for linux-" + version)
    return found[0]


def current_branch(repo):
    out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"], stdout=subprocess.PIPE, check=True)
    return out.stdout.decode().strip()


def materialize(repo, branch, rel, dest):
    proc = subprocess.run(["git", "-C", str(repo), "archive", branch, rel], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode:
        return
    if not proc.stdout:
        return
    p = subprocess.run(["tar", "-x", "-C", str(dest)], input=proc.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError("materialize failed: " + rel + "\n" + p.stderr.decode(errors="replace"))


def build_base(repo, version, workdir, target=None, branch=None, short_version=None):
    shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True)
    run(["tar", "-xf", str(tarball(repo, version)), "-C", str(workdir)], check=True)
    dirs = list(workdir.glob("linux-" + version + "*"))
    if not dirs:
        raise RuntimeError("extracted tree not found")
    base = workdir / "kernel"
    dirs[0].rename(base)
    generic_files = repo / "target/linux/generic/files"
    if generic_files.is_dir():
        run(["cp", "-a", str(generic_files) + "/.", str(base) + "/"], check=True)
    if target:
        for suffix in ("files", "files-" + (short_version or version)):
            stage = workdir / ("stage-" + suffix)
            materialize(repo, branch, "target/linux/" + target + "/" + suffix, workdir)
            staged = workdir / ("target/linux/" + target + "/" + suffix)
            if staged.is_dir():
                run(["cp", "-a", str(staged) + "/.", str(base) + "/"], check=True)
                shutil.rmtree(workdir / "target", ignore_errors=True)
    return base


def apply_one(tree, patch, fuzz=None):
    cmd = ["patch", "-f", "-p1", "-d", str(tree)]
    if fuzz is not None:
        cmd.insert(1, "-F" + str(fuzz))
    with open(patch, "rb") as fh:
        result = run(cmd, stdin=fh)
    return result.returncode, result.stdout.decode(errors="replace")


def touched_paths(raw):
    paths = []
    for line in raw.splitlines():
        if line.startswith("+++ b/"):
            path = line[6:].split("\t")[0]
            if path not in paths:
                paths.append(path)
    return paths


def diff_one(old, new, path, created):
    label_old = "/dev/null" if created else "a/" + path
    old_path = "/dev/null" if created else str(old)
    cmd = ["diff", "-u", "--label", label_old, "--label", "b/" + path, old_path, str(new)]
    result = subprocess.run(cmd, stdout=subprocess.PIPE)
    return result.stdout.decode(errors="replace")


def workdir_arg(args):
    from pathlib import Path as _P
    return _P(args.workdir)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("patch")
    parser.add_argument("--edit")
    parser.add_argument("--pre-edit")
    parser.add_argument("--version", default="7.4")
    parser.add_argument("--fuzz", type=int, default=0,
                        help="patch fuzz to tolerate while applying the "
                             "pre-existing patch before regenerating "
                             "(default 0: offsets are fine, fuzz is not)")
    parser.add_argument("--target")
    parser.add_argument("--workdir", default="/tmp/opencode/kernel-migration/regen")
    parser.add_argument("--ref", default="generic")
    parser.add_argument("--keep", action="store_true",
                        help="keep the scratch kernel tree after the regen")
    args = parser.parse_args()
    disk_guard()
    repo = root()
    version = full_version(args.version, repo)
    branch = current_branch(repo)
    patch = None
    if args.target:
        directory = repo / "target/linux" / args.target / ("patches-" + args.version)
        candidate = directory / args.patch
        if candidate.is_file():
            patch = candidate
    if not patch and not args.target:
        # Resolve from the repo worktree first: the /tmp lookup copy is
        # destroyed by build_base's rmtree before the patch is applied.
        for d in ("backport", "pending", "hack"):
            candidate = repo / "target/linux/generic" / (d + "-" + args.version) / args.patch
            if candidate.is_file():
                patch = candidate
                break
    if not patch:
        generic = materialize_generic_series(repo, args.version, workdir_arg(args) / "generic-series-lookup", args.ref)
        for candidate in generic:
            if candidate.name == args.patch:
                patch = candidate
                break
    if not patch:
        raise SystemExit("patch not found: " + args.patch)
    raw = patch.read_text(errors="replace")
    workdir = workdir_arg(args)
    if not args.keep:
        atexit.register(shutil.rmtree, workdir, ignore_errors=True)
    base = build_base(repo, version, workdir, args.target, branch, args.version)
    generic = materialize_generic_series(repo, args.version, workdir / "generic-series", args.ref)
    if args.target:
        staged = workdir / "target-patches"
        staged.mkdir(exist_ok=True)
        materialize(repo, branch, "target/linux/" + args.target + "/patches-" + args.version, staged)
        target_dir = staged / ("target/linux/" + args.target + "/patches-" + args.version)
        files = generic + (sorted(target_dir.glob("*.patch")) if target_dir.is_dir() else [])
    else:
        files = generic
    idx = [i for i, p in enumerate(files) if p.name == args.patch]
    if len(idx) != 1:
        raise SystemExit("patch not unique in series: " + args.patch)
    for preceding in files[:idx[0]]:
        rc, out = apply_one(base, preceding)
        if rc:
            raise SystemExit("predecessor failed " + preceding.name + "\n" + out[:500])
    snapdir = workdir / "snap"
    shutil.rmtree(snapdir, ignore_errors=True)
    paths = touched_paths(raw)
    if args.pre_edit:
        # Adapt the tree *before* the patch is applied and before the
        # pre-patch snapshot is taken: use this when the patch's context
        # lines reference an API that upstream changed (e.g. a
        # devm_kzalloc_obj conversion). Running it before the snapshot
        # keeps the tree adaptation out of the regenerated diff.
        namespace = {"post": base, "base": base, "pre": snapdir}
        exec(Path(args.pre_edit).read_text(errors="replace"), namespace)
    created, links = snapshot_tree(base, paths, snapdir)
    rc, out = apply_one(base, patch, args.fuzz)
    print("apply rc", rc)
    print(out[-300:])
    if rc or "FAILED" in out or "****" in out:
        if args.fuzz == 0:
            raise SystemExit(
                "patch does not apply cleanly at fuzz 0 (offset is fine, fuzz "
                "is not); re-anchor it by hand or rerun with --fuzz N after "
                "reviewing the fuzzy hunk placement")
        if not args.edit:
            raise SystemExit("patch has failed hunks; use --edit to apply source fixes")
    elif "with fuzz" in out:
        raise SystemExit(
            "patch applied with fuzz at --fuzz " + str(args.fuzz) + "; fuzz "
            "means a hunk landed by approximate context. Re-anchor it "
            "deliberately instead of folding a fuzzed regeneration")
    if args.edit:
        namespace = {"post": base, "base": base, "pre": snapdir}
        exec(Path(args.edit).read_text(errors="replace"), namespace)
    cands = [i for i in (raw.find("\n--- a/"), raw.find("\n--- /dev/null")) if i >= 0]
    if raw.startswith("--- "):
        cands.append(-1)  # header-less patch: the diff starts at line 1
    if not cands:
        raise SystemExit("no diff header")
    idx = min(cands)
    header = raw[:idx + 1] if idx >= 0 else ""
    body = ""
    for path in paths:
        if path in links or (base / path).is_symlink():
            body += diff_entry(snapdir, base, path, created, links)
        else:
            body += diff_one(snapdir / path, base / path, path, path in created)
    text = header + body
    if not text.endswith("\n"):
        text += "\n"
    restore_tree(base, snapdir, paths, created, links)
    patch.write_text(text)
    rc, out = apply_one(base, patch, 0)
    bad = "fuzz" in out or "FAILED" in out or "****" in out or rc != 0
    print("verify rc", rc, "fuzz", len(re.findall(r"with fuzz", out)), "failed", "FAILED" in out or "****" in out)
    if bad:
        raise SystemExit(out[:800])


if __name__ == "__main__":
    main()
