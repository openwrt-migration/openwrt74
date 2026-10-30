#!/usr/bin/env python3
"""Assess the rebase risk of upstream commits generic does not carry yet.

Categorises every commit in <merge-base>..<upstream-ref> and prints the risk
table used for "we are N commits behind" decisions:

  - build/pkg commits (kernel-compile risk: only if they touch kernel-build
    machinery: include/kernel*, scripts/kconfig, rules.mk, toolchain gcc)
  - generic-series / generic-config commits (fold work + (NEW)-prompt risk)
  - target commits, split into:
      * unversioned files/ (flows into EVERY 7.4 build of that target -- the
        only genuine kernel-compile surface)
      * versioned 6.18 paths (frozen-overlay divergence only, no compile risk)
      * new targets (branch-coverage gaps)
  - patch-name collisions between new upstream generic patches and our 7.4
    series (fold conflicts)
  - config-6.18 deltas that shadow symbols our config-7.4 also carries
    (the arm64 GCS/SVE-style watch list)
"""
import argparse
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from common import git, root

KERNEL_BUILD_RE = re.compile(r"^(include/kernel.*|scripts/kconfig.*|rules\.mk|toolchain/gcc|toolchain/binutils)")


def rev(repo, spec):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", spec],
                          stdout=subprocess.PIPE, check=True).stdout.decode().strip()


def merge_base(repo, a, b):
    return subprocess.run(["git", "-C", str(repo), "merge-base", a, b],
                          stdout=subprocess.PIPE, check=True).stdout.decode().strip()


def name_only(repo, sha):
    return [l for l in git("show", "--name-only", "--format=", sha, repo=repo).splitlines() if l]


def target_of(path):
    m = re.match(r"target/linux/([^/]+)/", path)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="openwrt/main")
    ap.add_argument("--base", default="generic")
    ap.add_argument("--version", default="7.4",
                    help="our kernel series (for collision/config checks)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    repo = root()

    mb = merge_base(repo, args.base, args.ref)
    tip = rev(repo, args.ref)
    shas = git("log", "--format=%H %s", f"{mb}..{tip}", repo=repo).strip().splitlines()
    if not shas:
        print("0 commits behind — nothing to assess")
        return

    cat = Counter()
    unversioned = []          # (sha, target, path, subject)
    versioned = defaultdict(list)
    generic_series = []
    generic_config = []
    build_machinery = []
    new_targets = set()
    known = {t for t in git("ls-tree", "--name-only", f"{args.base}:target/linux/", repo=repo).split()}
    seen_targets = set()

    for line in shas:
        sha, subj = line.split(" ", 1)
        files = name_only(repo, sha)
        tl_files = [f for f in files if f.startswith("target/linux/")]
        gen_series = [f for f in files if re.match(r"target/linux/generic/(pending|backport|hack)-6\.18/", f)]
        gen_cfg = [f for f in files if f == "target/linux/generic/config-6.18"]
        gen_files = [f for f in files if f.startswith("target/linux/generic/files")]
        if gen_series:
            cat["generic-series"] += 1
            generic_series.append((sha[:9], subj))
        if gen_cfg:
            cat["generic-config"] += 1
            generic_config.append((sha[:9], subj))
        if gen_files:
            cat["generic-files"] += 1
        tl_others = [f for f in tl_files
                     if not re.match(r"target/linux/generic/", f)]
        for f in tl_others:
            t = target_of(f)
            if t not in known:
                new_targets.add(t)
        if tl_others:
            cat["target"] += 1
            seen_targets.update(target_of(f) for f in tl_others)
        for f in tl_others:
            m = re.match(r"target/linux/([^/]+)/(.*)", f)
            if not m:
                continue
            t, rest = m.groups()
            if re.match(r"files/", rest):
                unversioned.append((sha[:9], t, f, subj))
            elif "-6.18/" in rest or rest.endswith("-6.18"):
                versioned[t].append((f, subj))
        rest = [f for f in files if not f.startswith("target/linux/")]
        if rest and not (gen_series or gen_cfg or gen_files):
            if any(KERNEL_BUILD_RE.match(f) for f in rest):
                cat["build-kernel-machinery"] += 1
                build_machinery.append((sha[:9], subj, [f for f in rest if KERNEL_BUILD_RE.match(f)]))
            elif rest:
                cat["build-pkg"] += 1
        if not files:
            cat["empty"] += 1

    # collisions: new upstream generic patches vs our 7.4 series basenames
    our = {p.split("/")[-1] for p in
           git("ls-tree", "-r", "--name-only", f"{args.base}:target/linux/generic/",
               repo=repo).splitlines()
           if re.match(r"(backport|pending|hack)-" + args.version + r"/.*\.patch$", p.split("target/linux/generic/")[-1])
           or True}
    our = set()
    for d in ("backport", "pending", "hack"):
        for line in git("ls-tree", "--name-only", f"{args.base}:target/linux/generic/{d}-{args.version}/", repo=repo).splitlines():
            if line.strip():
                our.add(line.strip())
    collisions = []
    for line in shas:
        sha, subj = line.split(" ", 1)
        for f in name_only(repo, sha):
            if re.match(r"target/linux/generic/(pending|backport|hack)-6\.18/.*\.patch$", f):
                base = f.split("/")[-1]
                m = re.match(r"(\d+(?:-\d+)*)-", base)
                num = m.group(1) if m else base
                for o in our:
                    if re.match(rf"^{re.escape(num)}-", o) or o == base:
                        collisions.append((base, o, sha[:9], subj))
                        break

    # config-6.18 deltas shadowing our config-7.4 symbols
    shadow = []
    for line in shas:
        sha, subj = line.split(" ", 1)
        files = name_only(repo, sha)
        cfgs = [f for f in files if f.endswith("config-6.18")]
        if not cfgs:
            continue
        d = git("show", "--format=", "-U0", sha, "--", *cfgs, repo=repo)
        for m in re.finditer(r"^[+-]#? ?(CONFIG_[A-Za-z0-9_]+)", d, re.M):
            sym = m.group(1)
            for t in {target_of(f) for f in cfgs}:
                for sub in git("ls-tree", "--name-only", f"{args.base}:target/linux/{t}/", repo=repo).split():
                    cfg73 = f"target/linux/{t}/{sub}/config-{args.version}" if sub not in ("image", "base-files", "files-6.18", "patches-6.18", "dts", "profiles") and not sub.startswith("config-") else f"target/linux/{t}/config-{args.version}"
                    if tree_has(repo, f"{args.base}:{cfg73}"):
                        text = git("show", f"{args.base}:{cfg73}", repo=repo)
                        if sym in text:
                            shadow.append((sym, t, cfg73, sha[:9], subj))
                        break

    if args.json:
        import json
        print(json.dumps({"behind": len(shas), "mb": mb, "tip": tip,
                          "unversioned": unversioned, "collisions": collisions,
                          "shadow": shadow, "new_targets": sorted(new_targets)}, indent=2))
        return

    print(f"{len(shas)} commits behind ({mb[:9]}..{tip[:9]})")
    print(f"categories: {dict(cat)}")
    if build_machinery:
        print("\nKERNEL-BUILD MACHINERY touched (compile-process risk):")
        for s, j, fs in build_machinery:
            print(f"  {s} {j[:70]}")
            for f in fs:
                print(f"     {f}")
    if generic_series or generic_config:
        print("\nGENERIC SERIES/CONFIG commits (fold work + (NEW)-prompt risk):")
        for s, j in generic_series + generic_config:
            print(f"  {s} {j[:80]}")
    else:
        print("\nno generic-series/config commits: no fold work, no (NEW)-prompt risk from generic")
    print(f"\nUNVERSIONED files/ (flows into 7.4 builds — the only kernel-compile surface):")
    if unversioned:
        by_t = defaultdict(list)
        for h, t, f, s in unversioned:
            by_t[t].append((h, f, s))
        for t in sorted(by_t):
            print(f"  [{t}] {len(by_t[t])} file-change(s) from {len({h for h, _, _ in by_t[t]})} commit(s)")
    else:
        print("  (none)")
    vcounts = Counter()
    for k in versioned:
        for path, _s in versioned[k]:
            t = target_of(path)
            if t:
                vcounts[t] += 1
    print(f"\nVERSIONED 6.18 (frozen-overlay divergence only, no compile impact): {dict(vcounts)}")
    if collisions:
        print("\nPATCH-NUMBER/BASENAME COLLISIONS with our 7.4 series:")
        for base, o, s, j in collisions:
            print(f"  {base} <-> {o} ({s} {j[:50]})")
    else:
        print("\nno patch-number collisions with our 7.4 series")
    if shadow:
        print("\nCONFIG-6.18 deltas shadowing our config-7.4 symbols (watch list):")
        seen = set()
        for sym, t, cfg73, s, j in shadow:
            if (sym, t) in seen:
                continue
            seen.add((sym, t))
            print(f"  {sym} [{t}] ({cfg73}) <- {s} {j[:45]}")
    else:
        print("\nno config-6.18 deltas shadowing our config-7.4")
    if new_targets:
        print(f"\nNEW TARGETS (branch-coverage gaps): {sorted(new_targets)}")
    else:
        print("\nno new targets")


def tree_has(repo, spec):
    import subprocess
    return subprocess.run(["git", "-C", str(repo), "cat-file", "-e", spec],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


if __name__ == "__main__":
    main()
