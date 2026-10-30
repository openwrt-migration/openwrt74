#!/usr/bin/env python3
import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from common import migration_branches, branches, disk_guard, full_version, git_bytes, materialize_generic_series, root


def run(cmd, cwd=None, stdin=None):
    return subprocess.run(cmd, cwd=cwd, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def apply_patch(tree, patch, strict=True, dry_run=False):
    cmd = ["patch", "-f", "-p1"]
    if strict:
        cmd.insert(1, "-F0")
    if dry_run:
        cmd.append("--dry-run")
    cmd += ["-d", str(tree)]
    with open(patch, "rb") as fh:
        result = run(cmd, stdin=fh)
    return result.returncode, result.stdout.decode(errors="replace")


def write_snapshot(tree, patch, out, snapdir):
    """Record the pre-patch state of the files a failing patch touches:
    positional snapshot for re-anchoring. Layout:
    <snapdir>/<patch-name>/ holds the referenced files that exist at this
    point of the series, plus dryrun.log and MISSING.txt."""
    sdir = snapdir / patch.name
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "dryrun.log").write_text(out)
    txt = patch.read_text(errors="replace")
    paths = set()
    for m in re.finditer(r"^(?:--- a/|\+\+\+ b/)(\S+)", txt, re.M):
        if m.group(1) != "/dev/null":
            paths.add(m.group(1))
    missing = []
    for rel in sorted(paths):
        src = tree / rel
        if src.is_file():
            dest = sdir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
        else:
            missing.append(rel)
    (sdir / "MISSING.txt").write_text("".join(p + "\n" for p in missing))


def scan_output(text):
    return {
        "offset": len(re.findall(r"\(offset -?\d+ lines?\)", text)),
        "fuzz": len(re.findall(r"with fuzz \d+", text)),
        "failed": "FAILED" in text or "****" in text,
        "skipped": "previously applied" in text or "Skipping patch" in text,
    }


def extract_base(repo, version, workdir):
    # Natural version sort: plain reverse-string sort would pick linux-7.4.9
    # over linux-7.4.10 when given a partial version like "7.4".
    def _key(path):
        return tuple(int(x) if x.isdigit() else x
                     for x in re.split(r"(\d+)", path.name))
    tarball = None
    for candidate in sorted(repo.glob("dl/linux-" + version + "*.tar.xz"),
                            key=_key, reverse=True):
        tarball = candidate
        break
    if not tarball:
        raise RuntimeError("no tarball for linux-" + version)
    shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True)
    run(["tar", "-xf", str(tarball), "-C", str(workdir)])
    dirs = list(workdir.glob("linux-" + version + "*"))
    if not dirs:
        raise RuntimeError("extracted tree not found")
    base = workdir / "kernel-base"
    dirs[0].rename(base)
    generic_files = repo / "target/linux/generic/files"
    if generic_files.is_dir():
        run(["cp", "-a", str(generic_files) + "/.", str(base) + "/"])
    return base


def materialise_target(repo, target, workdir):
    dest = workdir / "target/linux" / target
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    archive = subprocess.Popen(["git", "-C", str(repo), "archive", target, "target/linux/" + target], stdout=subprocess.PIPE)
    extract = subprocess.Popen(["tar", "-xf", "-", "-C", str(workdir)], stdin=archive.stdout)
    archive.stdout.close()
    extract.communicate()
    return dest


def replay_generic(base, files):
    result = {"patches": len(files), "offset": [], "fuzz": [], "failed": [], "skipped": []}
    for patch in files:
        rc, out = apply_patch(base, patch)
        info = scan_output(out)
        if info["offset"]:
            result["offset"].append(patch.name)
        if info["fuzz"]:
            result["fuzz"].append(patch.name)
        if info["skipped"]:
            result["skipped"].append(patch.name)
        if rc or info["failed"]:
            result["failed"].append(patch.name)
    return result


def replay_target(base, target_dir, version, classify=False, snapshots=None):
    patches = sorted((target_dir / ("patches-" + version)).glob("*.patch")) if (target_dir / ("patches-" + version)).is_dir() else []
    res = {"target": target_dir.name, "patches": len(patches), "offset": [], "fuzz": [], "failed": [], "skipped": []}
    for patch in patches:
        if classify:
            # Whole-patch gate: a failing patch contributes nothing (no
            # partial hunks) and the series continues, so one pass yields
            # the complete failure list.
            drc, dout = apply_patch(base, patch, dry_run=True)
            if drc or scan_output(dout)["failed"]:
                res["failed"].append(patch.name)
                if snapshots:
                    write_snapshot(base, patch, dout, snapshots)
                continue
        rc, out = apply_patch(base, patch)
        info = scan_output(out)
        if info["offset"]:
            res["offset"].append(patch.name)
        if info["fuzz"]:
            res["fuzz"].append(patch.name)
        if info["skipped"]:
            res["skipped"].append(patch.name)
        if rc or info["failed"]:
            res["failed"].append(patch.name)
            if classify:
                if snapshots:
                    write_snapshot(base, patch, out, snapshots)
            else:
                break
    return res


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default="7.4")
    parser.add_argument("--base", default="generic")
    parser.add_argument("--targets", nargs="*")
    parser.add_argument("--workdir", default="/tmp/opencode/kernel-migration/replay")
    parser.add_argument("--generic-only", action="store_true")
    parser.add_argument("--ref", default="generic")
    parser.add_argument("--classify", action="store_true",
                        help="target series: do not stop at the first failure; "
                             "skip failing patches (whole-patch gate, no partial "
                             "hunks) and report every failure")
    parser.add_argument("--snapshots", default=None,
                        help="with --classify, write per-failed-patch positional "
                             "file snapshots (pre-patch files, dryrun.log, "
                             "MISSING.txt) under <dir>/<target>/<patch>")
    parser.add_argument("--keep", action="store_true",
                        help="keep the ~1.8G scratch tree after the replay")
    parser.add_argument("--strict", action="store_true",
                        help="exit non-zero if any patch needed fuzz or "
                             "failed; offsets alone still pass")
    args = parser.parse_args()
    disk_guard()
    repo = root()
    version = full_version(args.version, repo)
    base_version = args.version
    workdir = Path(args.workdir)
    try:
        base = extract_base(repo, version, workdir)
        generic_files = materialize_generic_series(repo, base_version, workdir / "generic-series", args.ref)
        result = {"version": version, "generic": replay_generic(base, generic_files)}
        if not args.generic_only:
            targets = args.targets or migration_branches(repo, exclude=("generic",))
            for target in targets:
                tree = workdir / ("kernel-" + target)
                if tree.exists():
                    shutil.rmtree(tree)
                shutil.copytree(base, tree, copy_function=shutil.copy2, symlinks=True)
                target_dir = materialise_target(repo, target, workdir)
                for name in ("files", "files-" + base_version):
                    src = target_dir / name
                    if src.is_dir():
                        subprocess.run(["cp", "-a", str(src) + "/.", str(tree) + "/"], check=True)
                result.setdefault("targets", []).append(
                    replay_target(tree, target_dir, base_version,
                                  classify=args.classify,
                                  snapshots=(Path(args.snapshots) / target
                                             if args.snapshots else None)))
                shutil.rmtree(tree, ignore_errors=True)
        print(json.dumps(result, indent=2))
        if args.strict:
            bad = (result["generic"]["fuzz"] + result["generic"]["failed"]
                   + [n for t in result.get("targets", [])
                      for n in t["fuzz"] + t["failed"]])
            if bad:
                print("replay: fuzz/failed patches under --strict: "
                      + ", ".join(sorted(set(bad))), file=sys.stderr)
                raise SystemExit(1)
    finally:
        if not args.keep:
            shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
