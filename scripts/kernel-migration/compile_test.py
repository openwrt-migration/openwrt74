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
  compile_test.py --stalest --record <target> ...      # also update readme row

The stalest subtarget is the readme row with the lowest tested 7.4.x version.
Results are appended to --manifest (default
/tmp/opencode/compile-results-<version>.txt, so repositories/versions do not
mix).  Per-target logs are kept in /tmp/opencode/ct-logs/.  `--record` updates
the tested subtarget's readme row to the kernel point version (dropping an
`iteration` qualifier and duplicate rows for the same subtarget/seed) and
folds the readme into the branch's implementation-readme commit.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from common import disk_guard, full_version, git, root

SERIES = "7.4"
TIMEOUT_PREPARE = 600
TIMEOUT_COMPILE = 600
TIMEOUT_TOOLCHAIN = 3000
LOG_DIR = Path("/tmp/opencode/ct-logs")


def log_path(target, subtarget, kind):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return str(LOG_DIR / f"{target}_{subtarget}-{kind}.log")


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


def kconfig_sweep_hint(target, subtarget, version, logpath):
    """If a build log contains non-interactive `(NEW)` prompts, the kernel
    silently takes defaults (or fails); point at kconfig_sweep.py."""
    try:
        text = Path(logpath).read_text(errors="replace")
    except OSError:
        return ""
    if "(NEW)" not in text:
        return ""
    syms = sorted({m.group(1) for m in re.finditer(
        r"\(([A-Z][A-Z0-9_]+)\)[^\n]*?\(NEW\)", text)})
    return ("\n  missed (NEW) Kconfig prompts"
            + (": " + ", ".join(syms[:8]) if syms else "")
            + f"; run: python3 scripts/kernel-migration/kconfig_sweep.py "
              f"{target} {subtarget} --version {version}")


def compile_one(repo, target, subtarget, seed, version=SERIES, dry_run=False):
    disk_guard()
    r = subprocess.run(["git", "-C", str(repo), "switch", "-q", target],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode:
        return False, "git switch failed"

    cfg = repo / ".config"
    cfg.write_text(git("show", f"{target}:{seed}", repo=repo))
    rc, tail = run_make(repo, ["defconfig"], 300,
                        log_path(target, subtarget, "defconfig"))
    if rc:
        return False, f"defconfig rc={rc}\n{tail}"

    text = cfg.read_text()
    dev = next((l for l in text.splitlines()
                if l.startswith(f"CONFIG_TARGET_{target}_{subtarget}_DEVICE_")
                and l.endswith("=y")), None)
    if not dev:
        # Targets with no devices (e.g. UML) select only the target and
        # subtarget (AGENTS.md: "Targets with no devices (e.g. UML) are the
        # exception").
        has_devices = git("grep", "-l", "-E", "define Device/", "--",
                          f"target/linux/{target}", repo=repo, check=False)
        if (not has_devices
                and f"CONFIG_TARGET_{target}_{subtarget}=y" in text):
            dev = f"CONFIG_TARGET_{target}_{subtarget}=y (no device)"
        else:
            return False, "DEVICE line missing after defconfig"
    for want in ("CONFIG_TESTING_KERNEL=y",
                 "CONFIG_LINUX_" + version.replace(".", "_") + "=y",
                 "CONFIG_CCACHE=y", "CONFIG_DEVEL=y"):
        if f"{want}\n" not in text:
            return False, f"{want} missing after defconfig"
    print(f"  device: {dev}")

    for d in (repo / "build_dir").glob(f"target-*/linux-{target}_*"):
        shutil.rmtree(d, ignore_errors=True)

    if not toolchain_has_compiler(repo, text):
        print("  toolchain stub detected — building toolchain")
        rc, tail = run_make(repo, ["toolchain/compile"], TIMEOUT_TOOLCHAIN,
                            log_path(target, subtarget, "toolchain"))
        if rc:
            return False, f"toolchain rc={rc}\n{tail}"
        # The ~4G build_dir/toolchain-* is obsolete once installed in staging_dir.
        for d in (repo / "build_dir").glob("toolchain-*"):
            shutil.rmtree(d, ignore_errors=True)

    if dry_run:
        return True, f"dry-run OK | {dev}"

    rc, tail = run_make(repo, ["target/linux/prepare"], TIMEOUT_PREPARE,
                        log_path(target, subtarget, "prepare"))
    if rc:
        hint = kconfig_sweep_hint(target, subtarget, version,
                                  log_path(target, subtarget, "prepare"))
        return False, f"prepare rc={rc}\n{tail}{hint}"
    print("  prepare OK")

    rc, tail = run_make(repo, ["target/linux/compile"], TIMEOUT_COMPILE,
                        log_path(target, subtarget, "compile"))
    if rc:
        hint = kconfig_sweep_hint(target, subtarget, version,
                                  log_path(target, subtarget, "compile"))
        return False, f"compile rc={rc}\n{tail}{hint}"

    # The kernel tree is linux-<major>.<minor> (e.g. linux-7.4) when the
    # version has no point-release suffix, or linux-<major>.<minor>.<patch>
    # when it does. Match both, preferring the exact unsuffixed directory.
    dirs = sorted((repo / "build_dir").glob(f"target-*/linux-{target}_*/linux-{version}"))
    dirs += sorted((repo / "build_dir").glob(f"target-*/linux-{target}_*/linux-{version}.*"))
    base = next((d for d in dirs if (d / "vmlinux").is_file()), None)
    if not base:
        return False, "no vmlinux"
    mods = sum(1 for _ in base.glob("**/*.ko"))
    print(f"  OK: vmlinux + {mods} modules")
    return True, f"{dev} | modules={mods}"


def _relocate_to_compiled(text, row_text):
    """Move a just-recorded seed row into the primary compile-tested block.
    A row under an "Additional ... not compile-tested" heading would keep
    claiming it is untested after a passing run.  Empty additional headings
    are dropped."""
    lines = text.split("\n")
    ridx = next((i for i, l in enumerate(lines) if l == row_text), None)
    if ridx is None:
        return text

    def block_end(start):
        end = start + 1
        while end < len(lines) and lines[end].strip():
            end += 1
        return end

    pidx = next((i for i, l in enumerate(lines)
                 if l.startswith("**Compile-tested")), None)
    if pidx is None or pidx < ridx < block_end(pidx):
        return text
    lines.pop(ridx)
    pidx = next((i for i, l in enumerate(lines)
                 if l.startswith("**Compile-tested")), None)
    lines.insert(block_end(pidx), row_text)
    # Drop additional-seed headings that no longer hold a row.
    i = 0
    while i < len(lines):
        if lines[i].startswith("**Additional"):
            end = block_end(i)
            has_row = any(l.startswith("- ") for l in lines[i + 1:end])
            if not has_row:
                del lines[i:end + (1 if end < len(lines) else 0)]
                continue
        i += 1
    return "\n".join(lines)


def record_result(repo, target, subtarget, seed, version):
    """Update the tested subtarget's readme row to the point version and
    fold the readme into the branch's implementation-readme commit.

    Must be called with the target branch checked out (compile_one leaves it
    checked out)."""
    full = full_version(version, repo)
    path = repo / f"readme.{target}.md"
    orig = path.read_text()
    text = orig
    row_re = re.compile(
        rf"^- `{re.escape(subtarget)}` — `{re.escape(seed)}`"
        rf"(?: \([^)]*\))?\.?$",
        re.M)
    rows = list(row_re.finditer(text))
    if not rows:
        print(f"  record: no row for {subtarget}/{seed} in readme.{target}.md")
        return False

    def fix(line):
        line = line.replace(" iteration", "")
        m = re.match(r"^(- `[^`]+` — `[^`]+`)(?: \(([^)]*)\))?(\.?)$", line)
        if not m:
            return line
        base, note, period = m.group(1), m.group(2) or "", m.group(3) or ""
        if "Linux " in note:
            note = re.sub(r"Linux\s+[^,;)\s]+", f"Linux {full}", note, count=1)
        else:
            note = f"Linux {full}" + (f"; {note}" if note else "")
        return f"{base} ({note}){period}"

    out = []
    last = 0
    for i, m in enumerate(rows):
        out.append(text[last:m.start()])
        if i == 0:
            out.append(fix(m.group(0)))
        last = m.end()
        if i > 0 and text[last:last + 1] == "\n":
            last += 1
    out.append(text[last:])
    text = "".join(out)
    # Move the row into the compile-tested block if it sat under an
    # "Additional ... not compile-tested" heading.
    m = re.search(
        rf"^- `{re.escape(subtarget)}` — `{re.escape(seed)}`"
        rf"(?: \([^)]*\))?\.?$", text, re.M)
    if m:
        text = _relocate_to_compiled(text, m.group(0))
    # Optional heading form: "**Compile-tested subtargets (`CONFIG_TESTING_KERNEL=y`, Linux X; seed config used):**"
    text = re.sub(
        r"(\(`CONFIG_TESTING_KERNEL=y`, )Linux [^;]+(; seed config used:)",
        rf"\1Linux {full}\2", text)
    old_note = ("the seeds above were compile-tested on earlier iterations and "
                "must be re-tested against this branch.")
    if old_note in text:
        rest = (f"the other subtargets were compile-tested on earlier "
                f"{version}.x point releases.")
        text = text.replace(
            old_note,
            f"`{subtarget}` was re-tested against the current branch at Linux {full}; "
            + rest, 1)
    if text == orig:
        print(f"  record: readme.{target}.md already current ({full})")
        return True
    path.write_text(text)
    r = subprocess.run(
        ["python3", "scripts/kernel-migration/history.py", "fold-patches",
         target, path.name], cwd=repo, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    if r.returncode:
        print(r.stdout[-1000:])
        return False
    print("  recorded readme row:", full)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--stalest", action="store_true",
                    help="pick the stalest subtarget per target from its readme")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--record", action="store_true",
                    help="update the tested subtarget's readme row and fold it")
    ap.add_argument("--version", default=SERIES)
    ap.add_argument("--manifest", default=None,
                    help="default: /tmp/opencode/compile-results-<version>.txt")
    args = ap.parse_args()
    repo = root()
    manifest = args.manifest or f"/tmp/opencode/compile-results-{args.version}.txt"
    orig = git("branch", "--show-current", repo=repo).strip()

    failed = False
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
            ok, msg = compile_one(repo, target, sub, seed,
                                  version=args.version, dry_run=args.dry_run)
            print(f"  {msg}")
            if not ok:
                failed = True
            if not args.dry_run:
                if ok and args.record:
                    record_result(repo, target, sub, seed, args.version)
                with open(manifest, "a") as mf:
                    mf.write(f"{'OK' if ok else 'FAIL'} {target}/{sub} | {msg}\n")
            # clean the per-subtarget build dir and .config after every run
            for d in (repo / "build_dir").glob(f"target-*/linux-{target}_*"):
                shutil.rmtree(d, ignore_errors=True)
            (repo / ".config").unlink(missing_ok=True)
        if failed:
            raise SystemExit(1)
    finally:
        if orig:
            subprocess.run(["git", "-C", str(repo), "switch", "-q", orig],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
