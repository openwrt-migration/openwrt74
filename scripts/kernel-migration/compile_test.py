#!/usr/bin/env python3
"""Compile-test targets with device-seeded configs (one seed per target).

Replaces the ad-hoc bash driver. The three traps it prevents:
  - shell `$?` after an `echo` always reads 0 — here every subprocess return
    code is captured immediately from subprocess.run();
  - a missing `.config` makes OpenWrt's toplevel launch interactive
    menuconfig, which hangs until the timeout — here the seed is written and
    `make defconfig` run before every prepare/compile;
  - a "staged" toolchain directory can be a prepare-time stub with an empty
    bin/ — here the compiler binary is checked and `toolchain/compile` run
    when it is missing.

Usage:
  compile_test.py <target> <subtarget> [seed]          # one target
  compile_test.py --stalest <target> [<target> ...]    # pick stalest subtarget
  compile_test.py --dry-run <target> <subtarget> [seed]

The stalest subtarget is the readme row with the lowest tested 7.4.x version.
Results are appended to --manifest (default /tmp/opencode/compile-results.txt).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from common import git, root

DISK_MIN_ROOT_GB = 5
DISK_MIN_TMP_GB = 3
TIMEOUT_PREPARE = 600
TIMEOUT_COMPILE = 600
TIMEOUT_TOOLCHAIN = 3000
DEFAULT_MANIFEST = "/tmp/opencode/compile-results.txt"


def free_gb(mount):
    st = os.statvfs(mount)
    return (st.f_bavail * st.f_bsize) // (1024 ** 3)


def disk_guard():
    for mnt, need in (("/", DISK_MIN_ROOT_GB), ("/tmp", DISK_MIN_TMP_GB)):
        got = free_gb(mnt)
        if got < need:
            raise SystemExit(f"disk low on {mnt}: {got}G < {need}G")


def stalest_subtarget(repo, target):
    """Pick (subtarget, seed) for the readme row with the lowest tested version."""
    txt = git("show", f"{target}:readme.{target}.md", repo=repo)
    best = None
    pat = re.compile(
        r"^- `([a-z0-9_]+)` — `(knowngood\d*)\.config` \(Linux "
        r"(\d+)\.(\d+)(?:\.(\d+))?(?:-rc(\d+))?", re.M)
    for m in pat.finditer(txt):
        sub, seed = m.group(1), m.group(2) + ".config"
        # rc < final < point release: (maj, min, patch, stage, rc)
        major, minor = int(m.group(3)), int(m.group(4))
        patch = int(m.group(5) or 0)
        rc = m.group(6)
        key = (major, minor, patch, 0 if rc else 1, int(rc or 0))
        if best is None or key < best[0]:
            best = (key, sub, seed)
    if best is None:
        # 7.4 readmes may put the version in the heading instead of per-row
        # (e.g. "Compile-tested against Linux 7.4-rc5 with these seeds:").
        m = re.search(r"^- `([a-z0-9_]+)` — `(knowngood\d*)\.config`", txt, re.M)
        if m:
            return m.group(1), m.group(2) + ".config"
        raise SystemExit(f"no tested rows in readme.{target}.md")
    return best[1], best[2]


def toolchain_has_compiler(repo, cfg_text):
    """The target's own toolchain must have a real gcc — a prepare-time stub
    directory (empty bin/) exists for some archs and looks staged. The config
    arch name uses '_' where the toolchain dir uses '+' (e.g.
    arm_arm1176jzf-s_vfp vs arm_arm1176jzf-s+vfp), so normalize both."""
    m = re.search(r'^CONFIG_TARGET_ARCH_PACKAGES="([^"]+)"', cfg_text, re.M)
    arch = m.group(1) if m else None
    want = arch.replace("+", "_") if arch else None
    for d in (repo / "staging_dir").glob("toolchain-*"):
        if want:
            got = d.name[len("toolchain-"):].split("_gcc-")[0]
            if got.replace("+", "_") != want:
                continue
        if any(p.name.endswith("gcc") or "-gcc-" in p.name
               for p in (d / "bin").glob("*")):
            return True
    return False


def run_make(repo, args, timeout, log_path):
    """Run make with a bounded timeout; return (rc, tail)."""
    with open(log_path, "w") as log:
        try:
            r = subprocess.run(["make", "-j8", *args], cwd=repo,
                               stdout=log, stderr=subprocess.STDOUT,
                               timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, f"timeout after {timeout}s"
    tail = Path(log_path).read_text(errors="replace").splitlines()[-6:]
    return r.returncode, "\n".join(tail)


def compile_one(repo, target, subtarget, seed, dry_run=False):
    disk_guard()
    r = subprocess.run(["git", "-C", str(repo), "switch", "-q", target],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode:
        return False, "git switch failed"

    cfg = repo / ".config"
    cfg.write_text(git("show", f"{target}:{seed}", repo=repo))
    rc, tail = run_make(repo, ["defconfig"], 300, "/tmp/opencode/ct-defconfig.log")
    if rc:
        return False, f"defconfig rc={rc}\n{tail}"

    text = cfg.read_text()
    dev = next((l for l in text.splitlines()
                if l.startswith(f"CONFIG_TARGET_{target}_{subtarget}_DEVICE_")
                and l.endswith("=y")), None)
    if not dev:
        return False, "DEVICE line missing after defconfig"
    for want in ("CONFIG_TESTING_KERNEL=y", "CONFIG_LINUX_7_4=y",
                 "CONFIG_CCACHE=y", "CONFIG_DEVEL=y"):
        if f"{want}\n" not in text:
            return False, f"{want} missing after defconfig"
    print(f"  device: {dev}")

    for d in (repo / "build_dir").glob(f"target-*/linux-{target}_*"):
        shutil.rmtree(d, ignore_errors=True)

    if not toolchain_has_compiler(repo, text):
        print("  toolchain stub detected — building toolchain")
        rc, tail = run_make(repo, ["toolchain/compile"], TIMEOUT_TOOLCHAIN,
                            "/tmp/opencode/ct-toolchain.log")
        if rc:
            return False, f"toolchain rc={rc}\n{tail}"

    if dry_run:
        return True, f"dry-run OK | {dev}"

    rc, tail = run_make(repo, ["target/linux/prepare"], TIMEOUT_PREPARE,
                        "/tmp/opencode/ct-prepare.log")
    if rc:
        return False, f"prepare rc={rc}\n{tail}"
    print("  prepare OK")

    rc, tail = run_make(repo, ["target/linux/compile"], TIMEOUT_COMPILE,
                        "/tmp/opencode/ct-compile.log")
    if rc:
        return False, f"compile rc={rc}\n{tail}"

    # The kernel tree is linux-<major>.<minor> (e.g. linux-7.4) when the
    # version has no point-release suffix, or linux-<major>.<minor>.<patch>
    # when it does. Match both, preferring the exact unsuffixed directory.
    dirs = sorted((repo / "build_dir").glob(f"target-*/linux-{target}_*/linux-7.4"))
    dirs += sorted((repo / "build_dir").glob(f"target-*/linux-{target}_*/linux-7.4.*"))
    base = next((d for d in dirs if (d / "vmlinux").is_file()), None)
    if not base:
        return False, "no vmlinux"
    mods = sum(1 for _ in base.glob("**/*.ko"))
    print(f"  OK: vmlinux + {mods} modules")
    return True, f"{dev} | modules={mods}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--stalest", action="store_true",
                    help="pick the stalest subtarget per target from its readme")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST)
    args = ap.parse_args()
    repo = root()
    orig = git("branch", "--show-current", repo=repo).strip()

    try:
        for spec in args.targets:
            parts = spec.split()
            if args.stalest or len(parts) == 1:
                target = parts[0]
                sub, seed = stalest_subtarget(repo, target)
            else:
                target, sub = parts[0], parts[1]
                seed = parts[2] if len(parts) > 2 else None
                if not seed:
                    raise SystemExit(f"seed required for {target}/{sub}")
            print(f"=== {target}/{sub} ({seed})")
            ok, msg = compile_one(repo, target, sub, seed, dry_run=args.dry_run)
            print(f"  {msg}")
            if not args.dry_run:
                with open(args.manifest, "a") as mf:
                    mf.write(f"{'OK' if ok else 'FAIL'} {target}/{sub} | {msg}\n")
            # clean the per-subtarget build dir and .config after every run
            for d in (repo / "build_dir").glob(f"target-*/linux-{target}_*"):
                shutil.rmtree(d, ignore_errors=True)
            (repo / ".config").unlink(missing_ok=True)
    finally:
        if orig:
            subprocess.run(["git", "-C", str(repo), "switch", "-q", orig],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
