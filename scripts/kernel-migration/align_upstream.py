#!/usr/bin/env python3
"""One-command upstream alignment for a kernel-migration repo.

Runs the full routine used by hand:

  1. fetch openwrt/main (unless --no-fetch) and build the alignment plan;
  2. if behind, run align_engine.py --execute (rebase generic, reparent
     all targets, mechanical carry, replay/regen, readme prerequisites,
     verify-carry, audit);
  3. device-seeded compile tests for every affected target with
     compile_test.py --stalest --record (or explicit --compile specs);
  4. stop with the step's exit code on any failure.

It never invents manual ports.  Manual shadow items (including accepted
entries whose upstream path changed since the last alignment) stop after
the mechanical carry with exit 8 and a clear list; rebase/regen/readme/
audit/compile failures stop with their own non-zero exit code.

Usage:
  align_upstream.py [--ref openwrt/main] [--no-fetch]
                    [--fetch-retries N] [--fetch-delay SEC] [--dry-run]
                    [--no-compile] [--compile "target subtarget seed"]...
                    [--version 7.4] [--snapshot FILE] [--retry]

A non-zero outcome (manual items, compile failure, etc.) is recorded in
.git/align-upstream-<version>.pending.json; later runs keep returning the
same code instead of reporting a false "already aligned" success.  Resolve
the issue, then pass --retry once to clear it and continue.

Exit codes: 0 aligned/no-op and tests OK; 2 rebase conflict; 3 compile
failure; 4 audit failure; 5 verify-carry failure; 6 regen failure; 7 readme
failure; 8 manual items require review; 9 precondition/lock/fetch/plan error.
"""
import argparse
import fcntl
import json
import subprocess
import sys
from pathlib import Path

from common import disk_guard, fetch_with_retry, git, root

SERIES = "7.4"


def stream(cmd, repo):
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=repo).returncode


def exit_reason(rc):
    return {
        2: "rebase conflict (resolve manually)",
        3: "compile test failed",
        4: "audit failed",
        5: "verify-carry failed",
        6: "patch re-anchor/regen failed",
        7: "readme prerequisite update failed",
        8: "manual items require review",
        9: "precondition/lock/fetch/plan error",
    }.get(rc, f"failed with exit {rc}")


def target_compile_specs(plan, args):
    """Return (auto_targets, explicit_specs)."""
    if args.compile:
        return [], list(args.compile)
    if args.compile_mode == "none":
        return [], []
    return ([t for t in plan.get("affected_targets", [])
             if t and t != "generic"], [])


def main():
    ap = argparse.ArgumentParser(
        description="Fetch, align, verify and compile-test upstream changes.")
    ap.add_argument("--ref", default="openwrt/main")
    ap.add_argument("--base", default="generic")
    ap.add_argument("--version", default=SERIES)
    ap.add_argument("--no-fetch", action="store_true",
                    help="do not git fetch openwrt main first")
    ap.add_argument("--fetch-retries", type=int, default=4,
                    help="git fetch attempts on transient DNS/network errors")
    ap.add_argument("--fetch-delay", type=float, default=2.0,
                    help="initial fetch retry delay in seconds (doubles)")
    ap.add_argument("--dry-run", action="store_true",
                    help="show the plan and proposed tests, change nothing")
    ap.add_argument("--compile-mode", choices=["stalest", "none"],
                    default="stalest",
                    help="auto compile tests for affected targets (default: "
                         "stalest subtarget per target)")
    ap.add_argument("--no-compile", action="store_true",
                    help="alias for --compile-mode none")
    ap.add_argument("--compile", action="append", default=[], metavar="SPEC",
                    help='explicit compile spec "target subtarget seed" '
                         "(repeatable; replaces auto selection)")
    ap.add_argument("--snapshot",
                    default="/tmp/opencode/hist-pre-upstream-align.json")
    ap.add_argument("--retry", action="store_true",
                    help="clear a recorded pending failure and continue")
    args = ap.parse_args()
    if args.no_compile:
        args.compile_mode = "none"

    repo = root()
    cur = git("branch", "--show-current", repo=repo).strip()
    if cur != args.base:
        print(f"align-upstream: refusing: on branch {cur!r}, expected "
              f"{args.base!r}", file=sys.stderr)
        return 9
    if git("status", "--porcelain", repo=repo).strip():
        print("align-upstream: refusing: worktree is dirty", file=sys.stderr)
        return 9
    try:
        disk_guard()
    except SystemExit as e:
        print(f"align-upstream: {e}", file=sys.stderr)
        return 9

    lock_dir = Path("/tmp/opencode/kernel-migration")
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_path = lock_dir / f"align-{repo.name}-{args.version}.lock"
    lock_fh = open(lock_path, "w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"align-upstream: another run holds {lock_path}", file=sys.stderr)
        return 9

    git_dir = Path(git("rev-parse", "--absolute-git-dir", repo=repo).strip())
    pending_path = git_dir / f"align-upstream-{args.version}.pending.json"
    pending = {}
    if pending_path.is_file():
        try:
            pending = json.loads(pending_path.read_text())
        except Exception:
            pending = {"rc": 9, "message": "unreadable pending state"}
        if not args.retry:
            prc = int(pending.get("rc", 9))
            print(f"align-upstream: previous run stopped: "
                  f"{pending.get('message') or exit_reason(prc)} "
                  f"(exit {prc}); resolve it and rerun with --retry",
                  file=sys.stderr)
            fcntl.flock(lock_fh, fcntl.LOCK_UN)
            lock_fh.close()
            return prc
        pending_path.unlink(missing_ok=True)
        pending = pending or {}

    def save_pending(rc, upstream, compile_plan, message=None):
        pending_path.write_text(json.dumps({
            "rc": rc, "upstream": upstream,
            "compile_plan": compile_plan,
            "message": message or exit_reason(rc),
        }, indent=2) + "\n")

    try:
        if not args.no_fetch:
            print(f"+ git -C {repo} fetch --no-tags openwrt main", flush=True)
            rc, out = fetch_with_retry(repo, attempts=args.fetch_retries,
                                       delay=args.fetch_delay)
            if out:
                sys.stdout.write(out)
            if rc:
                print(f"align-upstream: fetch failed after "
                      f"{args.fetch_retries} attempt(s) ({exit_reason(9)})",
                      file=sys.stderr)
                return 9

        cmd = [sys.executable, "scripts/kernel-migration/align_engine.py",
               "--ref", args.ref, "--base", args.base, "--json"]
        r = subprocess.run(cmd, cwd=repo, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True)
        if r.returncode:
            sys.stderr.write(r.stdout + r.stderr)
            print("align-upstream: plan failed", file=sys.stderr)
            return 9
        plan = json.loads(r.stdout)
        behind = plan["behind"]
        ahead = plan["ahead"]
        affected = [t for t in plan.get("affected_targets", [])
                    if t and t != "generic"]
        auto_targets, explicit = target_compile_specs(plan, args)
        manual = [a for a in plan["actions"]
                  if a["action"] == "manual" and not a.get("accepted")]
        counts = {}
        for a in plan["actions"]:
            counts[a["action"]] = counts.get(a["action"], 0) + 1
        print(f"align-upstream ({args.version}): behind {behind}, ahead {ahead}, "
              f"merge-base {plan['merge_base'][:10]}")
        print("  actions: " + ", ".join(f"{k}={v}"
                                        for k, v in sorted(counts.items())))
        print("  affected targets: " + (", ".join(affected) or "(none)"))
        for a in manual:
            print(f"  MANUAL {a['target']} {a['path']}: {a.get('note', '')}")

        if behind == 0:
            retry_specs = ((pending.get("compile_plan") or [])
                           if args.retry else [])
            if not retry_specs:
                print("align-upstream: already aligned; nothing to do")
                return 0
            print(f"align-upstream: retrying {len(retry_specs)} compile "
                  f"spec(s) from previous run")
            for entry in retry_specs:
                if "target" in entry:
                    cmd = [sys.executable, "-u",
                           "scripts/kernel-migration/compile_test.py",
                           "--stalest", "--record", "--version", args.version,
                           entry["target"]]
                    label = f"{entry['target']} (stalest)"
                else:
                    cmd = [sys.executable, "-u",
                           "scripts/kernel-migration/compile_test.py",
                           "--record", "--version", args.version,
                           entry["spec"]]
                    label = entry["spec"]
                print(f"align-upstream: compile-testing {label}", flush=True)
                rc = stream(cmd, repo)
                if rc:
                    save_pending(3, plan["upstream"], retry_specs,
                                 f"compile test failed for {label}")
                    print(f"align-upstream: compile test failed for {label} "
                          f"(logs in /tmp/opencode/ct-logs/)", file=sys.stderr)
                    return 3
            pending_path.unlink(missing_ok=True)
            print("align-upstream: retried compile tests OK")
            return 0
        if args.dry_run:
            if explicit:
                print("  compile specs: " + " | ".join(explicit))
            else:
                print("  compile specs: " + (" | ".join(
                    f"{t} (stalest)" for t in auto_targets) or "(none)"))
            return 0

        # Persist the compile plan before executing.  A manual-item stop
        # (exit 8) leaves the branch rebased and reparented, so a later
        # --retry reaches the `behind == 0` path; without a recorded plan it
        # would report "already aligned" and silently skip the tests.
        compile_plan = [(t, None) for t in auto_targets]
        compile_plan += [(None, spec) for spec in explicit]
        pending_compile = [
            {"target": t} if t is not None else {"spec": spec}
            for t, spec in compile_plan]

        cmd = [sys.executable, "-u",
               "scripts/kernel-migration/align_engine.py", "--execute",
               "--ref", args.ref, "--base", args.base,
               "--snapshot", args.snapshot]
        rc = stream(cmd, repo)
        if rc:
            save_pending(rc, plan["upstream"], pending_compile)
            print(f"align-upstream: alignment stopped: {exit_reason(rc)} "
                  f"(exit {rc})", file=sys.stderr)
            return rc

        for target, spec in compile_plan:
            if target is not None:
                cmd = [sys.executable, "-u",
                       "scripts/kernel-migration/compile_test.py",
                       "--stalest", "--record", "--version", args.version,
                       target]
                label = f"{target} (stalest)"
            else:
                cmd = [sys.executable, "-u",
                       "scripts/kernel-migration/compile_test.py",
                       "--record", "--version", args.version, spec]
                label = spec
            print(f"align-upstream: compile-testing {label}", flush=True)
            rc = stream(cmd, repo)
            if rc:
                save_pending(3, plan["upstream"], pending_compile,
                             f"compile test failed for {label}")
                print(f"align-upstream: compile test failed for {label} "
                      f"(logs in /tmp/opencode/ct-logs/)", file=sys.stderr)
                return 3
        pending_path.unlink(missing_ok=True)
        print(f"align-upstream: done; aligned to {plan['upstream'][:10]}, "
              f"compiled {len(compile_plan)} spec(s)")
        return 0
    finally:
        fcntl.flock(lock_fh, fcntl.LOCK_UN)
        lock_fh.close()


if __name__ == "__main__":
    raise SystemExit(main())
