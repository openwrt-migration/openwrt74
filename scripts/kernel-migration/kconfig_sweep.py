#!/usr/bin/env python3
"""Collect the (NEW) Kconfig prompts a target/subtarget would hit.

The sweep mirrors what OpenWrt itself does when it configures the kernel
(see include/kernel-defaults.mk: Kernel/Configure/Default) so that the
merged configuration is the one the build would really use:

  * the same config list (generic, target, subtarget, env/kernel-config),
  * the same CONFIG_KERNEL_* copy-out of the top-level .config,
  * the same forced KALLSYMS lines,
  * the same package-metadata override,
  * the same kernel ARCH and the *target* cross toolchain.

Running oldconfig with the host compiler (or without the target compiler in
PATH) makes the kernel probe the wrong compiler: CC_HAS_* / GCC_VERSION and
every other compiler-probed symbol is resolved against gcc of the build
machine instead of the toolchain that will actually compile the kernel.
Such symbols then never show up as (NEW) and the sweep under-reports.
"""
import argparse
import glob
import os
import re
import shutil
import subprocess
from pathlib import Path

from common import (config_filter_patterns, disk_guard, full_version, git,
                    is_filtered, root)


def config_paths(repo, target, subtarget, version):
    """The config files OpenWrt merges, in LINUX_KCONFIG_LIST order."""
    return [
        "target/linux/generic/config-" + version,
        "target/linux/" + target + "/config-" + version,
        "target/linux/" + target + "/" + subtarget + "/config-default",
        "target/linux/" + target + "/" + subtarget + "/config-" + version,
        "env/kernel-config",
    ]


def read_config(repo, path):
    """A config file's content, preferring the worktree over HEAD."""
    wt = repo / path
    if wt.is_file():
        return wt.read_text(errors="replace")
    return git("show", "HEAD:" + path, repo=repo, check=False)

def kernel_config_list(repo, target, subtarget, version):
    """The config list OpenWrt actually uses (wildcard order).

    The target's config files live on the target branch, not on generic, so
    they are read from the branch that is checked out (the worktree when it
    carries them, HEAD otherwise).
    """
    paths = []
    generic = repo / ("target/linux/generic/config-" + version)
    if generic.is_file():
        paths.append(generic)
    for path in ("target/linux/" + target + "/config-" + version,
                 "target/linux/" + target + "/" + subtarget + "/config-default",
                 "target/linux/" + target + "/" + subtarget + "/config-" + version,
                 "env/kernel-config"):
        if (repo / path).is_file() or git("cat-file", "-e", "HEAD:" + path,
                                          repo=repo, check=False) != "":
            paths.append(repo / path)
    return paths


def kernel_patch_version(repo, target, version):
    """The KERNEL_PATCHVER the build uses for this target.

    include/kernel-version.mk overrides KERNEL_PATCHVER with
    KERNEL_TESTING_PATCHVER when CONFIG_TESTING_KERNEL is selected, so the
    package override has to use the same version the build would use.
    """
    text = git("show", "HEAD:target/linux/" + target + "/Makefile",
               repo=repo, check=False)
    patchver = re.search(r"^KERNEL_PATCHVER\s*:?=\s*(\S+)", text, re.M)
    testing = re.search(r"^KERNEL_TESTING_PATCHVER\s*:?=\s*(\S+)", text, re.M)
    top = repo / ".config"
    if testing and top.is_file():
        if re.search(r"^CONFIG_TESTING_KERNEL=y", top.read_text(errors="replace"), re.M):
            return testing.group(1)
    if patchver:
        return patchver.group(1)
    return version


def merge_configs(repo, target, subtarget, version, workdir, kernel_patchver):
    """Build the merged kernel .config the way Kernel/Configure/Default does."""
    inputs = []
    for idx, path in enumerate(kernel_config_list(repo, target, subtarget, version)):
        text = read_config(repo, str(path.relative_to(repo)))
        if not text:
            continue
        out = workdir / ("input-" + str(idx) + ".cfg")
        out.write_text(text)
        inputs.append(out)

    target_cfg = workdir / ".config.target"
    with open(target_cfg, "wb") as tf:
        cmd = [str(repo / "scripts/kconfig.pl")]
        if inputs:
            cmd += ["+"] * (len(inputs) - 1)
            cmd += [str(p) for p in inputs]
        subprocess.run(cmd, stdout=tf, check=True)

    # CONFIG_KERNEL_* settings are copied over to .config.target.
    # Same transformation as the awk in Kernel/Configure/Default: only the
    # CONFIG_KERNEL_ prefix is replaced, the "# " of a disabled symbol stays.
    top = repo / ".config"
    if top.is_file():
        with open(target_cfg, "a") as tf:
            for line in top.read_text(errors="replace").splitlines():
                if re.match(r"^(#\s+)?CONFIG_KERNEL", line):
                    tf.write(line.replace("CONFIG_KERNEL_", "CONFIG_", 1) + "\n")
    with open(target_cfg, "a") as tf:
        tf.write("# CONFIG_KALLSYMS_ALL is not set\n")
        tf.write("CONFIG_KALLSYMS_UNCOMPRESSED=y\n")

    override = workdir / ".config.override"
    packageinfo = repo / "tmp/.packageinfo"
    if packageinfo.is_file():
        with open(override, "wb") as of:
            subprocess.run(
                [str(repo / "scripts/package-metadata.pl"), "kconfig",
                 str(packageinfo), str(top), kernel_patchver],
                stdout=of, check=True)
    else:
        override.write_text("")

    merged = workdir / "merged.cfg"
    # Same shape as Kernel/Configure/Default:
    #   kconfig.pl 'm+' '+' .config.target /dev/null .config.override
    cmd = [str(repo / "scripts/kconfig.pl"), "m+", "+", str(target_cfg),
           "/dev/null", str(override)]
    subprocess.run(cmd, stdout=open(merged, "wb"), check=True)
    return merged


def find_build_tree(repo, target, subtarget, version):
    pattern = str(repo / ("build_dir/target-*/linux-" + target + "_" + subtarget
                          + "/linux-" + version + "*"))
    found = sorted(glob.glob(pattern))
    if not found:
        raise RuntimeError("no build tree for " + target + "/" + subtarget
                           + " (run 'make target/linux/prepare' first)")
    return Path(found[0])


def _read_repo_file(repo, path):
    """Prefer the checked-out (possibly edited) copy over HEAD."""
    wt = repo / path
    if wt.is_file():
        return wt.read_text(errors="replace")
    return git("show", "HEAD:" + path, repo=repo, check=False)


def kernel_arch(repo, target, subtarget):
    """The ARCH the kernel is built with (LINUX_KARCH in include/kernel.mk)."""
    # include/kernel.mk: ifneq (,$(findstring uml,$(BOARD))) LINUX_KARCH=um
    if "uml" in target:
        return "um"
    arch = None
    for path in ("target/linux/" + target + "/Makefile",
                 "target/linux/" + target + "/" + subtarget + "/target.mk"):
        text = _read_repo_file(repo, path)
        match = re.search(r"^ARCH\s*:?=\s*(\S+)", text, re.M)
        if match:
            arch = match.group(1)
    if arch in ("aarch64", "aarch64_be"):
        return "arm64"
    if arch == "armeb":
        return "arm"
    if arch in ("mipsel", "mips64", "mips64el"):
        return "mips"
    if arch == "powerpc64":
        return "powerpc"
    if arch == "riscv64":
        return "riscv"
    if arch in ("i386", "x86_64"):
        return "x86"
    if arch == "loongarch64":
        return "loongarch"
    return arch or "arm"


def toolchain_env(repo, build_tree, target, subtarget):
    """PATH/CROSS_COMPILE for the *target* toolchain.

    The kernel probes the compiler for CC_HAS_*/GCC_VERSION; using the host
    compiler makes those probes resolve against the wrong compiler and hides
    the symbols that the real toolchain would change.

    The toolchain is derived from the build directory OpenWrt used for this
    subtarget (build_dir/target-<arch><cpu>_<libc> maps to
    staging_dir/toolchain-<arch><cpu>_gcc-*_<libc>); its info.mk carries the
    authoritative TARGET_CROSS.
    """
    env = dict(os.environ)
    prefix = None
    # build_dir/target-<arch><cpu>_<libc>/linux-<target>_<subtarget>/linux-<ver>
    stem = os.path.basename(os.path.dirname(os.path.dirname(build_tree)))
    stem = stem[len("target-"):] if stem.startswith("target-") else stem
    libc = ""
    for suffix in ("_musl", "_eabi", "_gnu", "_uclibc", "_glibc"):
        if stem.endswith(suffix):
            libc = suffix[1:]
            stem = stem[:-len(suffix)]
            break
    # The toolchain directory is toolchain-<arch><cpu>_gcc-<ver>_<libc>,
    # while the build directory is target-<arch><cpu>_<libc>.
    pattern = str(repo / ("staging_dir/toolchain-" + stem + "_gcc-*"))
    found = sorted(glob.glob(pattern))
    if libc:
        exact = [t for t in found if t.endswith("_" + libc)]
        found = exact or found
    for tc in found:
        info = os.path.join(tc, "info.mk")
        if not os.path.isfile(info):
            continue
        text = Path(info).read_text(errors="replace")
        match = re.search(r"^TARGET_CROSS\s*:?=\s*(\S+)", text, re.M)
        if not match:
            continue
        cross = match.group(1)
        bindir = os.path.join(tc, "bin")
        if not glob.glob(os.path.join(bindir, cross + "gcc")):
            continue
        env["PATH"] = os.pathsep.join([bindir, env.get("PATH", "")])
        env["CROSS_COMPILE"] = cross
        env["TARGET_CROSS"] = cross
        prefix = cross
        break
    # The mips toolchain probes STAGING_DIR; OpenWrt exports it during the
    # build (rules.mk: STAGING_DIR := $(TOPDIR)/staging_dir/$(TARGET_DIR_NAME)).
    staging = repo / "staging_dir" / (target + "_" + subtarget)
    if staging.is_dir():
        env["STAGING_DIR"] = str(staging)
    # The kernel also probes the rust compiler (RUSTC_VERSION, ...), which
    # OpenWrt provides from the host staging directory.
    hostbin = repo / "staging_dir/host/bin"
    if hostbin.is_dir():
        env["PATH"] = os.pathsep.join([str(hostbin), env.get("PATH", "")])
    return env, prefix


def collect_prompts(log, merged, patterns):
    """Symbols kconfig reported as (NEW), with their resolved value.

    kconfig prints the marker in two shapes:

      * before the prompt:  "(NEW) Symbol prompt (SYM) [value] "
      * after the prompt:   "Symbol prompt (SYM) [value] (NEW) "

    and a choice lists its members as "  1. Prompt (SYM) (NEW)".
    """
    text = log.read_text(errors="replace")
    syms = set()
    for pattern in (
        r"\(NEW\)\s*\(([0-9A-Z][A-Z0-9_]*)\)",      # marker before the prompt
        r"\(([0-9A-Z][A-Z0-9_]*)\)[^)]*\(NEW\)",     # marker after the prompt
        r"\(([0-9A-Z][A-Z0-9_]*)\)\s*\(NEW\)",       # choice member
    ):
        syms |= set(re.findall(pattern, text))

    resolved = {}
    for line in merged.read_text(errors="replace").splitlines():
        match = re.match(r"#?\s*CONFIG_([A-Za-z0-9_]+)", line)
        if match and match.group(1) in syms and not is_filtered(line, patterns):
            resolved[match.group(1)] = line.strip()
    # A symbol that oldconfig resolved to "not set" has no CONFIG_ line.
    for sym in syms - set(resolved):
        if re.search(r"^# " + re.escape(sym) + r" is not set$",
                     merged.read_text(errors="replace"), re.M):
            resolved[sym] = "# CONFIG_" + sym + " is not set"
    return resolved


def write_symbols(path, resolved):
    lines = path.read_text(errors="replace").splitlines()
    for sym, value in resolved.items():
        lines = [line for line in lines
                 if not re.match(r"#?\s*CONFIG_" + re.escape(sym) + r"\b", line)]
        lines.append(value)
    path.write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("subtarget")
    parser.add_argument("--version", default="7.4")
    parser.add_argument("--workdir", default="/tmp/opencode/kernel-migration/kconfig")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    disk_guard()
    repo = root()
    full = full_version(args.version, repo)
    workdir = Path(args.workdir)
    shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True)

    # The package override is keyed on KERNEL_PATCHVER, which is
    # KERNEL_TESTING_PATCHVER when the build selects CONFIG_TESTING_KERNEL
    # (include/kernel-version.mk) - not the point release of the tarball.
    kernel_patchver = kernel_patch_version(repo, args.target, args.version)

    try:
        merged = merge_configs(repo, args.target, args.subtarget, args.version,
                               workdir, kernel_patchver)
        build_tree = find_build_tree(repo, args.target, args.subtarget, full)

        arch = kernel_arch(repo, args.target, args.subtarget)
        env, prefix = toolchain_env(repo, build_tree, args.target, args.subtarget)

        # Run oldconfig in the prepared build tree (AGENTS.md: do not copy the
        # tree into /tmp) with a separate KCONFIG_CONFIG, so the build's own
        # .config is untouched.
        log = workdir / "oldconfig.log"
        cmd = ["make", "-s", "-C", str(build_tree), "ARCH=" + arch,
               "KCONFIG_CONFIG=" + str(merged), "oldconfig"]
        with open(log, "wb") as lf:
            subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env,
                           input=b"\n" * 4096)

        resolved = collect_prompts(log, merged, config_filter_patterns(repo))
        own = repo / "target/linux" / args.target / ("config-" + args.version)
        if not own.is_file():
            own = repo / "target/linux" / args.target / args.subtarget / ("config-" + args.version)
        print(args.target, args.subtarget, "arch", arch, "cross", prefix,
              "prompts", len(resolved))
        for sym in sorted(resolved):
            print("  ", resolved[sym])
        if not args.dry_run and resolved:
            write_symbols(own, resolved)
            print("added", len(resolved), "to", own.relative_to(repo))

    finally:
        if not args.keep:
            shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
