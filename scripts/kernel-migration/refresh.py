#!/usr/bin/env python3
"""Refresh generic and/or target patch series to zero-offset against the
current base.

Applies every patch at -F0 in series order. If a patch fails strictly,
restores the pre-state and retries at default fuzz; if the fuzz apply
makes the same change, the patch is regenerated from its exact
preceding-patch base (making it -F0-clean). Content changes are refused.

The generic series is materialized from a git ref (default: generic),
never from the working tree.
"""
import argparse
import atexit
import re
import shutil
import subprocess
from pathlib import Path

from common import (diff_entry, disk_guard, materialize_generic_series,
                    restore_tree, root, snapshot_tree, version_key)

WORK = Path("/tmp/opencode/kernel-migration/refresh")


def run(cmd, cwd=None, stdin=None, check=True, capture=True):
    kw = {"cwd": str(cwd) if cwd else None}
    if stdin is not None:
        kw["input"] = stdin
    if capture:
        kw["stdout"] = subprocess.PIPE
        kw["stderr"] = subprocess.STDOUT
    r = subprocess.run(cmd, **kw)
    if check and r.returncode:
        out = r.stdout.decode(errors="replace") if capture else ""
        raise RuntimeError(" ".join(map(str, cmd)) + "\n" + out[-2000:])
    return r


def touched(raw):
    paths = []
    for line in raw.splitlines():
        if line.startswith("+++ b/"):
            p = line[6:].split("\t")[0]
            if p not in paths:
                paths.append(p)
    return paths


def diff_one(pre, post, path, created):
    label_old = "/dev/null" if created else "a/" + path
    pre_path = "/dev/null" if created else str(pre)
    r = run(["diff", "-u", "--label", label_old, "--label", "b/" + path, pre_path, str(post)], check=False)
    return r.stdout.decode(errors="replace")


def header_and_body(body, raw):
    m = re.search(r"^--- (?:a/|/dev/null)", raw, re.M)
    new = (raw[:m.start()] if m else "") + body
    if not new.endswith("\n"):
        new += "\n"
    return new


def changes(text):
    return sorted(l for l in text.splitlines()
                  if l.startswith(("+", "-")) and not l.startswith(("+++", "---")))


def tarball(repo, version):
    found = sorted((repo / "dl").glob(f"linux-{version}*.tar.xz"),
                   key=lambda p: version_key(p.name), reverse=True)
    if not found:
        raise RuntimeError("no tarball for linux-" + version)
    return found[0]


def build_base(repo, base_dir, files_dir="target/linux/generic/files"):
    base_dir.mkdir(parents=True)
    version = None
    kf = repo / "target/linux/generic" / "kernel-7.4"
    if not kf.is_file():
        raise RuntimeError("only the 7.4 tree is supported by refresh.py")
    version = "7.4"
    m = re.search(r"^LINUX_VERSION-7\.4[ \t]*=[ \t]*(\S*)", kf.read_text(errors="replace"), re.M)
    suffix = m.group(1) if m else ""
    if suffix.startswith(".") or suffix.startswith("-"):
        version = "7.4" + suffix
    run(["tar", "-xJf", str(tarball(repo, version)), "-C", str(base_dir)])
    d = list(base_dir.glob(f"linux-{version}*"))[0]
    d.rename(base_dir / "kernel")
    kernel = base_dir / "kernel"
    gf = repo / files_dir
    if gf.is_dir():
        run(["cp", "-a", str(gf) + "/.", str(kernel) + "/"])
    return kernel


def apply_series(kernel, patches, staging, label, work):
    """Apply patches in order at -F0; on strict failure restore the pre-state,
    retry at default fuzz, and regenerate the patch from its exact base."""
    n_off = n_re = 0
    for p in patches:
        raw = p.read_text(errors="replace")
        paths = touched(raw)
        snap = work / "snap"
        shutil.rmtree(snap, ignore_errors=True)
        created, links = snapshot_tree(kernel, paths, snap)
        r = run(["patch", "-f", "-F0", "-p1", "-d", str(kernel)], stdin=p.read_bytes(), check=False)
        out = r.stdout.decode(errors="replace")
        strict_failed = "FAILED" in out
        re_anchor = False
        if strict_failed:
            restore_tree(kernel, snap, paths, created, links)
            r2 = run(["patch", "-f", "-p1", "-d", str(kernel)], stdin=p.read_bytes(), check=False)
            out2 = r2.stdout.decode(errors="replace")
            if "FAILED" in out2:
                raise RuntimeError(f"{label}: {p.name} FAILED at fuzz 0 and default\n{out2[-1500:]}")
            out = out2
            re_anchor = True
            n_re += 1
        if "with fuzz" in out and not re_anchor:
            raise RuntimeError(f"{label}: {p.name} FUZZ at -F0?!\n{out[-800:]}")
        if "offset" in out:
            n_off += 1
        if not ("offset" in out or re_anchor):
            continue
        body = ""
        for path in paths:
            if path in links or (kernel / path).is_symlink():
                body += diff_entry(snap, kernel, path, created, links)
            else:
                body += diff_one(snap / path, kernel / path, path, path in created)
        if re_anchor and changes(raw) != changes(header_and_body(body, raw)):
            raise RuntimeError(f"{label}: {p.name} re-anchor changed content; manual review needed")
        dest = staging / p.parent.name / p.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(header_and_body(body, raw))
    print(f"  {label}: {len(patches)} patches, {n_off} offsets, {n_re} re-anchored")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", nargs="*", default=[])
    ap.add_argument("--generic", action="store_true",
                    help="also refresh the generic series itself")
    ap.add_argument("--version", default="7.4")
    ap.add_argument("--ref", default="generic")
    ap.add_argument("--staging", default="/tmp/opencode/kernel-migration/refresh-staged")
    ap.add_argument("--keep", action="store_true",
                    help="keep the ~1.8G scratch tree after the refresh")
    args = ap.parse_args()
    disk_guard()
    repo = root()
    staging = Path(args.staging)
    staging.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    if not args.keep:
        atexit.register(shutil.rmtree, WORK, ignore_errors=True)

    print("building base...")
    kernel = build_base(repo, WORK / "base")

    if args.generic:
        print("refreshing generic series (from ref %s)..." % args.ref)
        files = materialize_generic_series(repo, args.version, WORK / "generic-series", args.ref)
        apply_series(kernel, files, staging, "generic", WORK)

    for target in args.targets:
        print(f"refreshing {target}...")
        # fresh copy per target from the base (which already carries the
        # generic series when --generic ran first, else the pristine tree)
        work_kernel = WORK / ("kernel-" + target)
        shutil.rmtree(work_kernel, ignore_errors=True)
        shutil.copytree(kernel, work_kernel, symlinks=True)
        if not args.generic:
            for dir_ in ("backport-" + args.version, "pending-" + args.version, "hack-" + args.version):
                for p in sorted((Path(args.ref) if False else repo / "target/linux/generic" / dir_).glob("*.patch")):
                    run(["patch", "-f", "-F0", "-p1", "-d", str(work_kernel)], stdin=p.read_bytes(), check=False)
        staged = WORK / "stage"
        shutil.rmtree(staged, ignore_errors=True)
        r = run(["git", "-C", str(repo), "archive", target, f"target/linux/{target}"], check=False)
        if r.returncode or not r.stdout:
            raise RuntimeError(f"cannot materialize {target}")
        run(["tar", "-x", "-C", str(WORK)], stdin=r.stdout)
        tdir = WORK / f"target/linux/{target}"
        for suffix in ("files", "files-" + args.version):
            if (tdir / suffix).is_dir():
                run(["cp", "-a", str(tdir / suffix) + "/.", str(work_kernel) + "/"])
        patches = sorted((tdir / ("patches-" + args.version)).glob("*.patch"))
        apply_series(work_kernel, patches, staging / target, target, WORK)
        shutil.rmtree(work_kernel, ignore_errors=True)
        shutil.rmtree(tdir, ignore_errors=True)


if __name__ == "__main__":
    main()
