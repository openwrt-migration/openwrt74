#!/usr/bin/env python3
"""Plan (and optionally execute) an upstream alignment.

The repeated task is: generic has fallen behind openwrt/main; rebase the six
generic commits, reparent every target, then carry the upstream *target*
changes into the 7.4 branches without silently discarding them (a plain
reparent overwrites each target payload with the branch's old subtree).

Default mode is plan-only: fetch is opt-in, nothing is rewritten.  It prints
the behind/ahead counts, path overlap with our generic commits, and a
per-path carry classification:

  inherit     package/* and target/linux/generic/* (arrives with the rebase;
              generic 6.18 series/config changes do not apply to a 7.4 build)
  mirror      unversioned or *-6.18 target content: sync the branch copy to
              the new base (owner 1/4)
  copy        the 7.4 shadow's pre-image blob equals the old 6.18 blob, so
              copying the new 6.18 content to patches-7.4/files-7.4 is safe
  candidate   new upstream file/patch with no 7.4 counterpart yet: copy it,
              then expect replay/regen + compile-test
  manual      divergent shadow (e.g. realtek_multiport.c), a files-7.4
              override of an unversioned file, a config shadow, or any
              upstream deletion: needs a human port / kconfig sweep

--execute additionally snapshots history, rebases generic, reparents all
targets, applies mirror/copy/candidate actions with history.py fold-patches,
and runs audit.  It never ports `manual` items and never invents compile
fixes; compile tests run only for explicit --compile specs.  Stop on the
first rebase conflict, fold failure, audit failure or compile failure.
"""
import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from common import branches, git, git_bytes, root

OLD = "6.18"
NEW = "7.4"


def rev(repo, spec, check=False):
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", spec],
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                       check=check)
    return r.stdout.decode().strip() if r.returncode == 0 else None


def blob(repo, ref, path):
    return rev(repo, f"{ref}:{path}")


def merge_base(repo, a, b):
    return rev(repo, "x") or subprocess.run(
        ["git", "-C", str(repo), "merge-base", a, b],
        stdout=subprocess.PIPE, check=True).stdout.decode().strip()


def to_new(path, old=OLD, new=NEW):
    if f"/patches-{old}/" in path:
        return path.replace(f"/patches-{old}/", f"/patches-{new}/", 1)
    if f"/files-{old}/" in path:
        return path.replace(f"/files-{old}/", f"/files-{new}/", 1)
    if path.endswith(f"/config-{old}"):
        return path[: -len(old)] + new
    return None


def is_versioned_old(path, old=OLD):
    return to_new(path, old) is not None


def parse_name_status(raw):
    out = []
    for line in raw.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0]
        if status.startswith("R") and len(parts) >= 3:
            out.append((status, parts[1], parts[2]))
        else:
            out.append((status, parts[1], None))
    return out


def readme_seeds(repo, target):
    text = git("show", f"{target}:readme.{target}.md", repo=repo, check=False)
    return [{"subtarget": s, "seed": seed}
            for s, seed in re.findall(r"^- `([^`]+)` — `([^`]+)`", text, re.M)]


def build_plan(repo, base, upstream, old=OLD, new=NEW):
    mb = merge_base(repo, base, upstream)
    behind = git("rev-list", "--count", f"{base}..{upstream}", repo=repo).strip()
    ahead = git("rev-list", "--count", f"{upstream}..{base}", repo=repo).strip()
    commits = []
    for line in git("log", "--format=%H %s", "--reverse", f"{mb}..{upstream}",
                    repo=repo).splitlines():
        if line.strip():
            sha, subj = line.split(" ", 1)
            commits.append({"sha": sha, "subject": subj})
    up_changes = parse_name_status(
        git("diff", "--name-status", "-M", f"{mb}..{upstream}", repo=repo))
    gen_paths = set(git("diff", "--name-only", f"{mb}..{base}",
                        repo=repo).splitlines())
    up_paths = [p for _s, p, _d in up_changes]
    overlap = sorted(set(up_paths) & gen_paths)
    known = set(branches(repo))
    actions = []

    for status, path, dst in up_changes:
        eff = dst or path
        m = re.match(r"target/linux/([^/]+)/(.*)", eff)
        if not m:
            actions.append({"target": None, "path": eff, "status": status,
                            "action": "inherit", "kind": "package/outside"})
            continue
        target, rel = m.groups()
        if target == "generic":
            actions.append({"target": target, "path": eff, "status": status,
                            "action": "inherit", "kind": "generic"})
            continue
        if target not in known:
            actions.append({"target": target, "path": eff, "status": status,
                            "action": "manual", "kind": "new-target",
                            "note": "no migration branch for this target"})
            continue
        up_blob = blob(repo, upstream, eff) if status != "D" else None
        old_blob = blob(repo, mb, eff)
        tip_old_blob = blob(repo, target, eff)
        act = {"target": target, "path": eff, "status": status}
        if is_versioned_old(eff, old):
            act["kind"] = "versioned-6.18"
            act["mirror"] = (up_blob != tip_old_blob)
            shadow = to_new(eff, old, new)
            act["shadow"] = shadow
            if shadow.endswith(f"/config-{new}"):
                act["action"] = "manual"
                act["note"] = "config shadow: mirror *-6.18, then kconfig-sweep/config port"
            elif status == "D":
                act["action"] = "manual"
                act["note"] = "upstream deletion: decide 2/4 deletion vs local keep"
            else:
                sh_tip = blob(repo, target, shadow)
                if sh_tip is not None and sh_tip == up_blob:
                    act["action"] = "aligned"
                    act["note"] = "7.4 shadow already holds the upstream content"
                elif sh_tip is None:
                    act["action"] = "candidate"
                    act["note"] = "new upstream file/patch: copy to 7.4, then replay/regen + compile"
                elif sh_tip == old_blob:
                    act["action"] = "copy"
                    act["note"] = "7.4 shadow pre-image identical to old 6.18 blob"
                else:
                    act["action"] = "manual"
                    act["note"] = "7.4 shadow diverged from old 6.18 blob: manual port"
        else:
            act["kind"] = "unversioned"
            act["mirror"] = (up_blob != tip_old_blob)
            if not act["mirror"]:
                act["action"] = "aligned"
            elif rel.startswith("files/"):
                shadow = f"target/linux/{target}/files-{new}/" + rel[len("files/"):]
                if blob(repo, target, shadow) is not None:
                    act["action"] = "manual"
                    act["shadow"] = shadow
                    act["note"] = "files-7.4 shadow overrides this unversioned file: port manually"
                else:
                    act["action"] = "mirror"
            elif rel == "Makefile":
                act["action"] = "manual"
                act["note"] = "target Makefile carries KERNEL_TESTING_PATCHVER: merge manually"
            else:
                act["action"] = "mirror"
        actions.append(act)

    affected = sorted({a["target"] for a in actions
                       if a["target"] not in (None, "generic")})
    seeds = {t: readme_seeds(repo, t) for t in affected}
    return {
        "base": base, "upstream": upstream, "merge_base": mb,
        "behind": int(behind), "ahead": int(ahead),
        "commits": commits, "overlap": overlap, "actions": actions,
        "affected_targets": affected, "seeds": seeds,
    }


def verify_carry(repo, plan):
    """Tip-tree equivalence for the mechanical classes.

    For mirror/copy/candidate/aligned actions the branch tip blob must equal
    the upstream blob (mirror: same path; copy/candidate: the 7.4 shadow).
    `manual` items are skipped and reported: they are expected to differ
    until a human port lands, after which they should reclassify as aligned
    on the next plan.  Returns a list of failure strings."""
    failures = []
    for a in plan["actions"]:
        t = a["target"]
        if t in (None, "generic") or a["action"] == "manual":
            continue
        up = blob(repo, plan["upstream"], a["path"])
        if a.get("mirror") or a["action"] == "mirror":
            got = blob(repo, t, a["path"])
            if got != up:
                failures.append(f"{t} mirror mismatch: {a['path']}")
        if a["action"] in ("copy", "candidate", "aligned") and a.get("shadow"):
            got = blob(repo, t, a["shadow"])
            if got != up:
                failures.append(f"{t} shadow mismatch: {a['shadow']} != {a['path']}")
    return failures


def print_plan(plan):
    print(f"{plan['behind']} commit(s) behind {plan['upstream'][:9]}, "
          f"{plan['ahead']} ahead (merge-base {plan['merge_base'][:9]})")
    print(f"generic overlap: {len(plan['overlap'])} path(s)")
    for p in plan["overlap"]:
        print(f"  OVERLAP {p}")
    by_target = defaultdict(list)
    for a in plan["actions"]:
        by_target[a["target"]].append(a)
    for t in sorted(by_target, key=lambda x: (x is None, x or "")):
        acts = by_target[t]
        counts = defaultdict(int)
        for a in acts:
            counts[a["action"]] += 1
        print(f"\n[{t or 'package/outside'}] " +
              ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
        for a in acts:
            extra = f" shadow={a['shadow']}" if a.get("shadow") else ""
            note = f" -- {a['note']}" if a.get("note") else ""
            print(f"  {a['action']:9s} {a['status']:2s} {a['path']}{extra}{note}")
        seeds = plan["seeds"].get(t) if t else None
        if seeds:
            print("  readme seeds (choose ones that compile the changed files):")
            for s in seeds:
                print(f"    compile_test.py \"{t} {s['subtarget']} {s['seed']}\"")


def run(cmd, repo, check=True):
    r = subprocess.run(cmd, cwd=repo, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    if check and r.returncode:
        raise SystemExit(r.stdout.decode(errors="replace")[-4000:])
    return r


def fold(repo, branch, files, owner=None):
    if not files:
        return
    cmd = ["python3", "scripts/kernel-migration/history.py", "fold-patches", branch]
    if owner is not None:
        cmd += ["--owner", str(owner)]
    cmd += list(files)
    run(cmd, repo)


def execute(repo, plan, args):
    if plan["behind"] == 0:
        print("already aligned: nothing to do")
        return 0
    if git("status", "--porcelain", repo=repo).strip():
        raise SystemExit("refusing --execute with a dirty worktree")
    orig_branch = git("branch", "--show-current", repo=repo).strip()
    try:
        run(["python3", "scripts/kernel-migration/history.py", "save",
             args.snapshot, "--base", args.base], repo)
        run(["git", "update-ref", "refs/backup/generic-pre-upstream-align",
             args.base], repo)
        print(run(["git", "rev-parse", "--short", args.base], repo).stdout.decode())
        r = run(["git", "rebase", "--onto", plan["upstream"],
                 plan["merge_base"], args.base], repo, check=False)
        sys.stdout.write(r.stdout.decode(errors="replace"))
        if r.returncode:
            print("rebase stopped on conflict: resolve manually, then rerun "
                  "the carry stage (see --help); branches were not reparented")
            return 2
        if git("branch", "--show-current", repo=repo).strip() != args.base:
            run(["git", "switch", "-q", args.base], repo)
        run(["python3", "scripts/kernel-migration/history.py", "reparent",
             "--onto", args.base], repo)

        # Mechanical carry only: mirror *-6.18/unversioned content into 1/4,
        # copy identical shadows and new candidates into 3/4.  Config shadows
        # and divergent shadows stay manual.
        by_target = defaultdict(lambda: {"owner0": [], "owner2": []})
        for a in plan["actions"]:
            t = a["target"]
            if t in (None, "generic"):
                continue
            if a.get("mirror") and a["action"] in ("mirror", "copy",
                                                    "candidate", "manual"):
                by_target[t]["owner0"].append(a["path"])
            if a["action"] in ("copy", "candidate") and a.get("shadow"):
                by_target[t]["owner2"].append(a["shadow"])
        for t in sorted(by_target):
            run(["git", "switch", "-q", t], repo)
            for grp, owner in (("owner0", 0), ("owner2", None)):
                files = []
                for path in by_target[t][grp]:
                    src_path = path
                    if grp == "owner2":
                        # shadow path -> upstream old-version path
                        src_path = re.sub(r"-(%s)/" % re.escape(args.new),
                                          r"-\1/", path)
                        src_path = src_path.replace(f"/config-{args.new}",
                                                    f"/config-{args.old}")
                        src_path = src_path.replace(f"/patches-{args.new}/",
                                                    f"/patches-{args.old}/")
                        src_path = src_path.replace(f"/files-{args.new}/",
                                                    f"/files-{args.old}/")
                    dst = repo / path
                    src_blob = blob(repo, plan["upstream"], src_path)
                    if src_blob is None:
                        dst.unlink(missing_ok=True)
                    else:
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        dst.write_bytes(git_bytes("cat-file", "blob", src_blob,
                                                  repo=repo))
                    files.append(path)
                fold(repo, t, files, owner=owner)
        failures = verify_carry(repo, plan)
        for f in failures:
            print(f"CARRY MISMATCH {f}")
        if failures:
            print("tip-tree equivalence failed for mechanical carry items")
            return 5
        # audit.py exits 0 even with issues; treat any reported issue as fatal.
        r = run(["python3", "scripts/kernel-migration/audit.py", "--base", args.base,
                 "--exceptions", "qualcommbe=6"], repo, check=False)
        out = r.stdout.decode(errors="replace")
        sys.stdout.write(out)
        m = re.search(r"issues (\d+)", out)
        if r.returncode or (m and int(m.group(1))):
            print("audit failed: fix readmes/shape before compiling")
            return 4
        for spec in args.compile:
            r = run(["python3", "-u", "scripts/kernel-migration/compile_test.py",
                     spec], repo, check=False)
            sys.stdout.write(r.stdout.decode(errors="replace"))
            if r.returncode:
                print(f"compile failed: {spec} (manual fix required)")
                return 3
        manual = [a for a in plan["actions"] if a["action"] == "manual"]
        for a in manual:
            print(f"MANUAL {a['target']} {a['path']}: {a.get('note', '')}")
        return 0
    finally:
        if orig_branch and git("branch", "--show-current", repo=repo).strip() != orig_branch:
            run(["git", "switch", "-q", orig_branch], repo, check=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default=None, help="upstream ref (default: openwrt/main or FETCH_HEAD)")
    ap.add_argument("--fetch", action="store_true", help="fetch openwrt main first")
    ap.add_argument("--base", default="generic")
    ap.add_argument("--old", default=OLD)
    ap.add_argument("--new", default=NEW)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--execute", action="store_true",
                    help="rebase + reparent + mechanical carry (stops on manual items)")
    ap.add_argument("--verify-carry", action="store_true",
                    help="only verify tip-tree equivalence for a past alignment "
                         "(combine with --base <old-generic> --ref <upstream>)")
    ap.add_argument("--snapshot", default="/tmp/opencode/hist-pre-upstream-align.json")
    ap.add_argument("--compile", action="append", default=[],
                    help='compile spec "target subtarget seed" (repeatable; execute only)')
    args = ap.parse_args()
    repo = root()
    if args.fetch:
        run(["git", "fetch", "--no-tags", "openwrt", "main"], repo)
    upstream = args.ref or rev(repo, "openwrt/main") or rev(repo, "FETCH_HEAD")
    if not upstream:
        raise SystemExit("no upstream ref; use --fetch or --ref")
    plan = build_plan(repo, args.base, upstream, args.old, args.new)
    if args.verify_carry:
        failures = verify_carry(repo, plan)
        for f in failures:
            print(f"CARRY MISMATCH {f}")
        manual = [a for a in plan["actions"] if a["action"] == "manual"]
        for a in manual:
            print(f"MANUAL (skipped) {a['target']} {a['path']}: {a.get('note', '')}")
        print("tip-tree equivalence: " + ("FAIL" if failures else "OK for mechanical classes"))
        raise SystemExit(5 if failures else 0)
    if args.execute:
        raise SystemExit(execute(repo, plan, args))
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        print_plan(plan)


if __name__ == "__main__":
    main()
