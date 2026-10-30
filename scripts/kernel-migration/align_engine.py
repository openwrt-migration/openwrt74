#!/usr/bin/env python3
"""Plan (and optionally execute) an upstream alignment.

The repeated task is: generic has fallen behind openwrt/main; rebase the six
generic commits, reparent every target, then carry the upstream *target*
changes into the 7.4 branches without silently discarding them (a plain
reparent overwrites each target payload with the branch's old subtree).

Default mode is plan-only: fetch is opt-in, nothing is rewritten.  It prints
the behind/ahead counts, path overlap with our generic commits, and a
per-path carry classification:

  inherit        package/* and target/linux/generic/* (arrives with the
                 rebase; generic 6.18 series/config changes do not apply to a
                 7.4 build)
  mirror         unversioned or *-6.18 target content: sync the branch copy to
                 the new base (owner 1/4)
  mirror-delete  the removed source of an upstream rename: drop the stale
                 6.18 copy from 1/4
  copy           the 7.4 shadow's pre-image blob equals the old 6.18 blob (or
                 its body equals the old 6.18 body): safe to copy the new 6.18
                 content to patches-7.4/files-7.4
  candidate      new upstream file/patch with no 7.4 counterpart yet: copy it,
                 then expect replay/regen + compile-test
  obsolete       a candidate whose unique change is already present in the
                 pristine <new> kernel source (all added lines found there):
                 do not add to the 7.4 series (it was a 2/4 deletion before);
                 copy it into 1/4 and delete it in 2/4 so the audit equivalence
                 check stays clean
  delete         upstream deleted the 6.18 patch: remove the 7.4 shadow in 2/4
  restore        the 7.4 shadow exists in 1/4 but was deleted in 2/4 locally
                 and upstream changed it: restore the 1/4 blob in 2/4 (no
                 change there) and apply the upstream update in 3/4 — never
                 re-add it in 3/4 (that is the delete-then-add shape error)
  keep           a diverged 7.4 shadow whose upstream delta is hunk offsets
                 only (no semantic change): keep the 7.4 adaptation
  aligned        the 7.4 shadow already holds the upstream content
  manual         real divergence (semantic upstream change in a diverged
                 shadow), a files-7.4 override of an unversioned file, a
                 config shadow, or a new target: needs a human port /
                 kconfig sweep

Shadows are matched by exact name first, then by normalised basename
(leading number / vX.Y- prefix stripped: renumbered series such as
`0096-v7.5-...` -> `0143-...`), then by an upstream rename's old name.  A
shadow found under a different name is moved to the upstream name (old name
deleted in 2/4); otherwise duplicate patches accumulate.

--execute additionally snapshots history, rebases generic, reparents all
targets, applies the mechanical actions with history.py fold-patches, runs a
replay/regen loop on the affected targets (re-anchoring failed or offsetting
patches with regen_patch.py), regenerates the readme patch lists of targets
whose patch set changed, and runs audit.  It never ports `manual` items and
never invents compile fixes; compile tests run only for explicit --compile
specs.  Stop on the first rebase conflict, fold failure, regen failure, audit
failure or compile failure.  Remaining `manual` items make it return 8 after
audit.  Items listed under a `## Upstream alignment: accepted manual items`
section in KERNEL-<new>.md are treated as reviewed ports and do not block.

`--merge-shadow <path>` (6.18 path or 7.4 shadow path) runs a 3-way merge of
the shadow's patch text (base = old 6.18 blob, ours = 7.4 shadow, theirs = new
6.18 blob) and writes the result to /tmp/opencode/merge-<name> for the manual
port step.
"""
import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from common import (branches, disk_guard, fetch_with_retry,
                    full_version, git, git_bytes, root)

OLD = "6.18"
NEW = "7.4"


def rev(repo, spec, check=False):
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", spec],
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                       check=check)
    return r.stdout.decode().strip() if r.returncode == 0 else None


def blob(repo, ref, path):
    return rev(repo, f"{ref}:{path}")


def blob_text(repo, sha):
    if not sha:
        return ""
    return git("cat-file", "-p", sha, repo=repo, check=False)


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


def norm_name(name):
    """Basename with series numbering and a vX.Y- prefix stripped, so
    `0096-v7.5-foo.patch`, `0143-foo.patch` and `044-01-v7.4-foo.patch`
    all compare equal on `foo.patch` / `v7.4-foo.patch`."""
    n = name
    while True:
        n2 = re.sub(r"^\d+-", "", n)
        n2 = re.sub(r"^v\d+\.\d+-", "", n2)
        if n2 == n:
            break
        n = n2
    return n


def patch_body(text):
    return [l for l in text.splitlines()
            if not l.startswith("@@") and not l.startswith("--- ")
            and not l.startswith("+++ ")]


def semantic_delta(old_text, new_text):
    """Count changed body lines (hunk headers ignored).  Zero means the
    upstream change is hunk offsets only."""
    d = difflib.unified_diff(patch_body(old_text), patch_body(new_text),
                             lineterm="", n=0)
    return sum(1 for l in d if l.startswith(("+", "-"))
               and not l.startswith(("+++", "---")))


def find_shadow(repo, target, eff, old, new, old_eff=None, ref=None):
    """Find the <new>-version shadow of an upstream path.  Returns
    (path, how) where how is exact/renumbered/renamed/ambiguous.
    `ref` defaults to the target branch tip (pass a commit to look in 1/4)."""
    ref = ref or target
    exact = to_new(eff, old, new)
    if exact is None:
        return None, None
    if blob(repo, ref, exact) is not None:
        return exact, "exact"

    def _normalized(dirpath, base):
        names = git("ls-tree", "-r", "--name-only", ref, "--", dirpath,
                    repo=repo).splitlines()
        want = norm_name(base)
        return [n for n in names if norm_name(n.rsplit("/", 1)[-1]) == want]

    d, b = exact.rsplit("/", 1)
    hits = _normalized(d, b)
    if len(hits) == 1:
        return hits[0], "renumbered"
    if len(hits) > 1:
        return None, "ambiguous:" + ",".join(hits)
    if old_eff:
        old_exact = to_new(old_eff, old, new)
        if blob(repo, ref, old_exact) is not None:
            return old_exact, "renamed"
        d2, b2 = old_exact.rsplit("/", 1)
        hits = _normalized(d2, b2)
        if len(hits) == 1:
            return hits[0], "renamed"
        if len(hits) > 1:
            return None, "ambiguous:" + ",".join(hits)
    return None, None


def accepted_manual_paths(repo, new):
    """Paths accepted as manually ported, listed under the section
    `## Upstream alignment: accepted manual items` in KERNEL-<new>.md."""
    p = repo / f"KERNEL-{new}.md"
    if not p.is_file():
        return set()
    txt = p.read_text(errors="replace")
    m = re.search(r"^## Upstream alignment: accepted manual items\s*$(.*?)(?=^## |\Z)",
                  txt, re.M | re.S)
    if not m:
        return set()
    return set(re.findall(r"^-\s+`([^`]+)`", m.group(1), re.M))


def mark_accepted_manuals(actions, accepted):
    """Mark accepted manual actions as reviewed, but only while upstream has
    not changed that path since the last alignment (semantic_delta == 0)."""
    if not accepted:
        return
    for a in actions:
        if a["action"] == "manual" and (a["path"] in accepted
                                        or a.get("shadow") in accepted):
            if "semantic_delta" in a and a["semantic_delta"]:
                a["accepted_stale"] = True
                a["note"] = ((a.get("note") or "") +
                             "; accepted entry is stale: upstream changed "
                             "since the last alignment")
            else:
                a["accepted"] = True


def _latest_tarball(repo, version):
    def key(p):
        return tuple(int(x) if x.isdigit() else x
                     for x in re.split(r"(\d+)", p.name))
    cands = sorted(repo.glob("dl/linux-" + version + "*.tar.xz"),
                   key=key, reverse=True)
    return cands[0] if cands else None


def _pristine_files(repo, version, paths):
    """Text of `paths` from the pristine kernel tarball, or None for a path
    that is absent (or when no tarball is available)."""
    tarball = _latest_tarball(repo, version)
    if tarball is None:
        return None
    stem = tarball.name[:-len(".tar.xz")]
    cache = Path(tempfile.gettempdir()) / "opencode" / "kernel-migration"
    cache = cache / ("pristine-" + stem)
    out = {}
    for p in paths:
        dest = cache / p
        if not dest.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(
                ["tar", "-xJf", str(tarball), "-C", str(cache),
                 "--strip-components=1", f"{stem}/{p}"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if r.returncode or not dest.is_file():
                out[p] = None
                continue
        out[p] = dest.read_text(errors="replace")
    return out


def candidate_obsolete(repo, version, patch_text):
    """True when every added line of `patch_text` already exists in the
    pristine <version> kernel source of the file that hunk patches: the
    patch's unique change is upstream in the new kernel, so a backport is
    obsolete.  Each file section is checked against its own pristine file
    (not a concatenation of all touched files), and a one-line patch must be
    specific (at least 40 characters) to avoid false positives."""
    if not patch_text:
        return False
    per_file = {}
    cur = None
    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:].strip()
            per_file.setdefault(cur, [])
            continue
        if line.startswith("--- ") or line.startswith("+++ "):
            continue
        if cur is None:
            continue
        if line.startswith("+") and len(line) > 1:
            c = line[1:].strip()
            if c and not c.startswith(("/*", "*", "//")):
                per_file[cur].append(c)
    per_file = {k: v for k, v in per_file.items() if v}
    if not per_file:
        return False
    added = [c for v in per_file.values() for c in v]
    if max(len(c) for c in added) < 20:
        return False
    if len(added) == 1 and len(added[0]) < 40:
        return False
    pristine = _pristine_files(repo, version, sorted(per_file))
    if pristine is None or any(pristine.get(p) is None for p in per_file):
        return False

    def norm(s):
        return " ".join(s.split())

    for path, lines in per_file.items():
        hay = norm(pristine[path])
        if not all(norm(a) in hay for a in lines):
            return False
    return True


def _full_pristine_version(repo, version):
    try:
        return full_version(version, repo)
    except OSError:
        return version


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
    pristine_ver = _full_pristine_version(repo, new)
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
        old_eff = path if dst is not None else None
        if is_versioned_old(eff, old):
            act["kind"] = "versioned-6.18"
            act["mirror"] = (up_blob != tip_old_blob)
            new_shadow = to_new(eff, old, new)
            act["shadow"] = new_shadow
            sh_path, how = find_shadow(repo, target, eff, old, new, old_eff)
            sh_tip = blob(repo, target, sh_path) if sh_path else None
            if new_shadow.endswith(f"/config-{new}"):
                act["action"] = "manual"
                act["note"] = "config shadow: mirror *-6.18, then kconfig-sweep/config port"
            elif status == "D":
                act["action"] = "delete"
                if sh_tip is not None:
                    if sh_path != new_shadow:
                        act["shadow"] = sh_path
                    act["note"] = "upstream deleted: remove 7.4 shadow in 2/4"
                else:
                    act["action"] = "aligned"
                    act["note"] = "upstream deleted: no 7.4 shadow"
            else:
                old_text = blob_text(repo, old_blob)
                up_text = blob_text(repo, up_blob) if up_blob else ""
                sem = semantic_delta(old_text, up_text)
                act["semantic_delta"] = sem
                if sh_path is not None and sh_path != new_shadow:
                    act["old_shadow"] = sh_path
                if sh_tip is None:
                    c1 = branch_14(repo, base, target)
                    in_14 = bool(c1 and blob(repo, c1, new_shadow) is not None)
                    sh1_path = None
                    if c1 and not in_14:
                        sh1_path, _how1 = find_shadow(repo, target, eff, old,
                                                      new, old_eff, ref=c1)
                        if sh1_path and blob(repo, c1, sh1_path) is None:
                            sh1_path = None
                    if how and how.startswith("ambiguous"):
                        act["action"] = "manual"
                        act["note"] = "ambiguous 7.4 shadow: " + how
                    elif (f"/patches-{old}/" in eff
                          and candidate_obsolete(repo, pristine_ver, up_text)):
                        act["action"] = "obsolete"
                        act["note"] = ("shared content already in pristine "
                                       + pristine_ver + ": 1/4 copy + 2/4 delete")
                    elif in_14:
                        act["action"] = "restore"
                        act["note"] = ("7.4 shadow exists in 1/4 but was deleted "
                                       "in 2/4 locally: restore it in 2/4 and "
                                       "update it in 3/4")
                    elif sh1_path:
                        act["action"] = "manual"
                        act["note"] = ("7.4 shadow exists in 1/4 under another "
                                       "name and was deleted in 2/4: " +
                                       sh1_path + "; port/rename manually")
                    else:
                        act["action"] = "candidate"
                        act["note"] = "new upstream file/patch: copy to 7.4, then replay/regen + compile"
                elif sh_tip == up_blob:
                    act["action"] = "aligned"
                    if sh_path != new_shadow:
                        act["note"] = "7.4 shadow moved to upstream name"
                    else:
                        act["note"] = "7.4 shadow already holds the upstream content"
                else:
                    sh_text = blob_text(repo, sh_tip)
                    if semantic_delta(sh_text, up_text) == 0:
                        act["action"] = "keep"
                        act["note"] = "7.4 shadow already holds upstream semantics (re-anchored)"
                    elif sh_tip == old_blob:
                        act["action"] = "copy"
                        act["note"] = "7.4 shadow pre-image identical to old 6.18 blob"
                    elif semantic_delta(sh_text, old_text) == 0:
                        act["action"] = "copy"
                        act["note"] = "7.4 shadow is a re-anchor of old 6.18; copy new content"
                    elif sem == 0:
                        act["action"] = "keep"
                        act["note"] = "7.4 shadow adapted; upstream delta is hunk offsets only"
                    else:
                        act["action"] = "manual"
                        act["note"] = ("7.4 shadow diverged from old 6.18 blob: manual port"
                                       f" (upstream semantic delta {sem} lines)")
            if (act["action"] in ("copy", "candidate", "obsolete", "keep")
                    and sh_path is not None and sh_path == new_shadow):
                act.pop("old_shadow", None)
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

        if dst is not None:
            # Upstream rename: the removed source path must vanish from the
            # branch's stale 6.18 tree too.
            m2 = re.match(r"target/linux/([^/]+)/", path)
            if m2 and m2.group(1) not in ("generic",) and m2.group(1) in known:
                actions.append({
                    "target": m2.group(1), "path": path, "status": "R",
                    "kind": ("versioned-6.18" if is_versioned_old(path, old)
                             else "unversioned"),
                    "action": "mirror-delete", "mirror": True,
                    "note": "renamed upstream to " + eff})

    mark_accepted_manuals(actions, accepted_manual_paths(repo, new))
    affected = sorted({a["target"] for a in actions
                       if a["target"] not in (None, "generic")})
    seeds = {t: readme_seeds(repo, t) for t in affected}
    return {
        "base": base, "upstream": upstream, "merge_base": mb,
        "behind": int(behind), "ahead": int(ahead),
        "commits": commits, "overlap": overlap, "actions": actions,
        "affected_targets": affected, "seeds": seeds,
    }


def branch_14(repo, base, target):
    for line in git("log", "--format=%H %s", f"{base}..{target}",
                    repo=repo).splitlines():
        sha, subj = line.split(" ", 1)
        if "(1/4)" in subj and "generic" not in target:
            return sha
    return None


def verify_carry(repo, plan):
    """Tip-tree equivalence for the mechanical classes.

    Checks: mirror/mirror-delete/delete source paths and 1/4 mirrors; new
    shadow content for copy/candidate/aligned; obsolete/deleted shadows and
    renamed old shadows absent from the tip; `keep` uses the 7.4 adaptation
    (no content check).  `manual` items are skipped and reported.  Returns a
    list of failure strings."""
    failures = []
    for a in plan["actions"]:
        t = a["target"]
        if t in (None, "generic"):
            continue
        act = a["action"]
        if act == "manual":
            continue
        up = blob(repo, plan["upstream"], a["path"])
        c1 = branch_14(repo, plan["base"], t) if act != "manual" else None
        if a.get("mirror"):
            got = blob(repo, t, a["path"])
            if got != up:
                failures.append(f"{t} mirror mismatch: {a['path']}")
            if c1:
                got1 = blob(repo, c1, a["path"])
                if got1 != up:
                    failures.append(f"{t} 1/4 mirror mismatch: {a['path']}")
        if act == "mirror-delete":
            if blob(repo, t, a["path"]) is not None:
                failures.append(f"{t} removed source still present: {a['path']}")
        sh = a.get("shadow")
        old_sh = a.get("old_shadow")
        if act in ("copy", "candidate", "restore") and sh:
            got = blob(repo, t, sh)
            if got != up:
                # A copy that needed re-anchoring after carry (hunk offsets
                # only) is still equivalent to the upstream content.
                ok = (sh.endswith(".patch") and got and up
                      and semantic_delta(blob_text(repo, up), blob_text(repo, got)) == 0)
                if not ok:
                    failures.append(f"{t} shadow mismatch: {sh} != {a['path']}")
        if act == "aligned" and sh and up is not None:
            got = blob(repo, t, sh)
            if got != up:
                ok = (sh.endswith(".patch") and got
                      and semantic_delta(blob_text(repo, up), blob_text(repo, got)) == 0)
                if not ok:
                    failures.append(f"{t} aligned mismatch: {sh} != {a['path']}")
        if act == "obsolete" and sh:
            if blob(repo, t, sh) is not None:
                failures.append(f"{t} obsolete shadow still present: {sh}")
        if act == "delete" and sh:
            if blob(repo, t, sh) is not None:
                failures.append(f"{t} deleted shadow still present: {sh}")
        if old_sh:
            if blob(repo, t, old_sh) is not None:
                failures.append(f"{t} renamed old shadow still present: {old_sh}")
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
            if a.get("old_shadow"):
                extra += f" old_shadow={a['old_shadow']}"
            note = f" -- {a['note']}" if a.get("note") else ""
            if a.get("accepted"):
                note += " [accepted]"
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


def write_blob(repo, path, sha):
    dst = repo / path
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(git_bytes("cat-file", "blob", sha, repo=repo))


def shadow_to_old(path, old, new):
    p = path.replace(f"/patches-{new}/", f"/patches-{old}/")
    p = p.replace(f"/files-{new}/", f"/files-{old}/")
    if p.endswith(f"/config-{new}"):
        p = p[: -len(new)] + old
    return p


def regen_target(repo, target, version, workdir, max_rounds=6):
    """Replay the target series; re-anchor every failed/offsetting/fuzzy
    patch with regen_patch.py (folding after each so predecessors are in the
    ref) until a clean replay or failure.  Returns a list of failure notes."""
    run(["git", "switch", "-q", target], repo)
    for rnd in range(max_rounds):
        r = run(["python3", "scripts/kernel-migration/replay.py",
                 "--version", version, "--targets", target, "--classify",
                 "--workdir", workdir], repo, check=False)
        try:
            data = json.loads(r.stdout.decode(errors="replace"))
        except Exception:
            return [f"{target}: replay output is not JSON"]
        tres = next((t for t in data.get("targets", [])
                     if t.get("target") == target), None)
        if tres is None:
            return [f"{target}: no replay result"]
        bad = sorted(set(tres["offset"]) | set(tres["fuzz"]) | set(tres["failed"]))
        if not bad:
            return []
        print(f"  {target}: {len(bad)} patch(es) to re-anchor (round {rnd + 1}): {bad}")
        progress = False
        for name in bad:
            patch_path = f"target/linux/{target}/patches-{version}/{name}"
            if not (repo / patch_path).is_file():
                return [f"{target}: replay reported missing patch {name}"]
            r2 = run(["python3", "scripts/kernel-migration/regen_patch.py",
                      name, "--version", version, "--target", target],
                     repo, check=False)
            if r2.returncode:
                out = r2.stdout.decode(errors="replace")
                return [f"regen failed for {target} {name}:\n{out[-1500:]}"]
            fold(repo, target, [patch_path])
            progress = True
        if not progress:
            return [f"{target}: stuck re-anchoring {bad}"]
    return [f"{target}: replay still not clean after {max_rounds} rounds"]


def update_readmes(repo, plan, args):
    targets = {t for t in plan["affected_targets"]
               if t not in (None, "generic")}
    for t in sorted(targets):
        run(["git", "switch", "-q", t], repo)
        r = run(["python3", "scripts/kernel-migration/readme_prereqs.py",
                 t, "--version", args.new, "--write"], repo, check=False)
        if r.returncode:
            return r.stdout.decode(errors="replace")[-1000:]
        path = "readme." + t + ".md"
        if git("diff", "--stat", "--", path, repo=repo).strip():
            fold(repo, t, [path])


def execute(repo, plan, args):
    if plan["behind"] == 0:
        print("already aligned: nothing to do")
        return 0
    disk_guard()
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

        # Bucket the mechanical carry per target.
        by_target = defaultdict(lambda: {
            "mirror": [], "write": [], "copy_keep": [], "unlink": [],
            "obsolete": [], "restore": []})
        for a in plan["actions"]:
            t = a["target"]
            if t in (None, "generic"):
                continue
            act = a["action"]
            b = by_target[t]
            if a.get("mirror"):
                b["mirror"].append(a["path"])
            if act in ("copy", "candidate") and a.get("shadow"):
                b["write"].append((a["shadow"], a["path"]))
            if act in ("aligned", "keep") and a.get("old_shadow") and a.get("shadow"):
                if act == "aligned":
                    b["write"].append((a["shadow"], a["path"]))
                else:
                    b["copy_keep"].append((a["old_shadow"], a["shadow"]))
                b["unlink"].append(a["old_shadow"])
            if act in ("copy", "candidate") and a.get("old_shadow"):
                b["unlink"].append(a["old_shadow"])
            if act == "delete" and a.get("shadow"):
                b["unlink"].append(a["shadow"])
            if act == "obsolete" and a.get("shadow"):
                b["obsolete"].append((a["shadow"], a["path"]))
            if act == "restore" and a.get("shadow"):
                b["restore"].append((a["shadow"], a["path"]))

        changed = False
        for t in sorted(by_target):
            run(["git", "switch", "-q", t], repo)
            b = by_target[t]
            # 1) 6.18/unversioned mirrors into 1/4 (upstream blob or removal).
            files = []
            for path in b["mirror"]:
                src_blob = blob(repo, plan["upstream"], path)
                dst = repo / path
                if src_blob is None:
                    dst.unlink(missing_ok=True)
                else:
                    write_blob(repo, path, src_blob)
                files.append(path)
            if files:
                fold(repo, t, files, owner=0)
            # 2) new/updated 7.4 shadows (3/4).
            files = []
            for shadow, src_path in b["write"]:
                src_blob = blob(repo, plan["upstream"], src_path)
                if src_blob is None:
                    continue
                write_blob(repo, shadow, src_blob)
                files.append(shadow)
            if files:
                fold(repo, t, files)
                changed = True
            # 3) keep-rename: same 7.4 content under the upstream name.
            files = []
            for old_sh, new_sh in b["copy_keep"]:
                src_blob = blob(repo, t, old_sh)
                if src_blob is None:
                    continue
                write_blob(repo, new_sh, src_blob)
                files.append(new_sh)
            if files:
                fold(repo, t, files)
                changed = True
            # 4) deletions in 2/4 (renamed old shadows, upstream deletions).
            files = []
            for path in b["unlink"]:
                (repo / path).unlink(missing_ok=True)
                files.append(path)
            if files:
                fold(repo, t, files, owner=1)
                changed = True
            # 4b) restore shadows deleted in 2/4: keep 1/4 blob through 2/4,
            # then apply the upstream content in 3/4 (never re-add in 3/4).
            for shadow, src_path in b["restore"]:
                c1 = branch_14(repo, plan["base"], t)
                old1_blob = blob(repo, c1, shadow) if c1 else None
                if old1_blob is None:
                    print(f"  {t}: restore shadow missing in 1/4: {shadow}")
                    continue
                write_blob(repo, shadow, old1_blob)
                fold(repo, t, [shadow], owner=1)
                src_blob = blob(repo, plan["upstream"], src_path)
                if src_blob is not None and src_blob != old1_blob:
                    write_blob(repo, shadow, src_blob)
                    fold(repo, t, [shadow], owner=2)
                changed = True
            # 5) obsolete candidates: 1/4 copy then 2/4 delete.
            for shadow, src_path in b["obsolete"]:
                src_blob = blob(repo, plan["upstream"], src_path)
                if src_blob is None:
                    continue
                write_blob(repo, shadow, src_blob)
                fold(repo, t, [shadow], owner=0)
                (repo / shadow).unlink(missing_ok=True)
                fold(repo, t, [shadow], owner=1)
                changed = True
        manual = [a for a in plan["actions"]
                  if a["action"] == "manual" and not a.get("accepted")]
        manual_targets = {a["target"] for a in manual}
        if changed and not args.no_regen:
            for t in sorted(by_target):
                if t in manual_targets:
                    print(f"  {t}: skipping replay/regen (manual items pending)")
                    continue
                fails = regen_target(repo, t, args.new,
                                     "/tmp/opencode/kernel-migration/replay-align")
                if fails:
                    for f in fails:
                        print("REGEN FAILED", f)
                    print("re-anchor failed for a mechanically carried target")
                    return 6
        if changed and not args.no_readme:
            err = update_readmes(repo, plan, args)
            if err:
                print("readme update failed:", err)
                return 7
        failures = verify_carry(repo, plan)
        for f in failures:
            print(f"CARRY MISMATCH {f}")
        if failures:
            print("tip-tree equivalence failed for mechanical carry items")
            return 5
        for a in manual:
            print(f"MANUAL {a['target']} {a['path']}: {a.get('note', '')}")
        # audit.py exits 0 even with issues; treat any reported issue as fatal.
        r = run(["python3", "scripts/kernel-migration/audit.py", "--base", args.base,
                 "--exceptions", "qualcommbe=6"], repo, check=False)
        out = r.stdout.decode(errors="replace")
        sys.stdout.write(out)
        m = re.search(r"issues (\d+)", out)
        if manual:
            print("manual items remain: port them, then re-run replay/regen/audit")
            return 8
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
        return 0
    finally:
        if orig_branch and git("branch", "--show-current", repo=repo).strip() != orig_branch:
            run(["git", "switch", "-q", orig_branch], repo, check=False)


def merge_shadow(repo, plan, spec):
    """3-way merge of a diverged shadow's patch text: base = old 6.18 blob,
    ours = 7.4 shadow, theirs = new 6.18 blob.  Writes the result (with
    conflict markers if any) to /tmp/opencode/merge-<name> and reports
    conflict line numbers.  Does not write into the branch."""
    matches = [x for x in plan["actions"]
               if x["path"] == spec or x.get("shadow") == spec]
    if not matches:
        matches = [x for x in plan["actions"]
                   if x["path"].rsplit("/", 1)[-1] == spec
                   or (x.get("shadow") or "").rsplit("/", 1)[-1] == spec]
    if len(matches) != 1:
        raise SystemExit("--merge-shadow: need exactly one matching action, got "
                         + str(len(matches)))
    a = matches[0]
    t = a["target"]
    shadow = a.get("shadow")
    if t in (None, "generic") or not shadow:
        raise SystemExit("--merge-shadow: no shadow on this action: " + a["path"])
    base_sha = blob(repo, plan["merge_base"], a["path"])
    ours_sha = blob(repo, t, shadow)
    theirs_sha = blob(repo, plan["upstream"], a["path"])
    if not (base_sha and ours_sha and theirs_sha):
        raise SystemExit("--merge-shadow: missing base/ours/theirs for " + a["path"])
    with tempfile.TemporaryDirectory(dir="/tmp/opencode") as d:
        d = Path(d)
        (d / "base").write_text(blob_text(repo, base_sha))
        (d / "ours").write_text(blob_text(repo, ours_sha))
        (d / "theirs").write_text(blob_text(repo, theirs_sha))
        r = subprocess.run(["git", "merge-file", "-p", str(d / "ours"),
                            str(d / "base"), str(d / "theirs")],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True)
    out = Path("/tmp/opencode/merge-" + Path(shadow).name)
    out.write_text(r.stdout)
    conflicts = [i for i, l in enumerate(r.stdout.splitlines(), 1)
                 if l.startswith("<<<<<<<")]
    print(f"merge-shadow: {t} {shadow}: conflicts={len(conflicts)} wrote {out}")
    if conflicts:
        print("  conflict lines:", conflicts)
    return 0 if not conflicts else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default=None, help="upstream ref (default: openwrt/main or FETCH_HEAD)")
    ap.add_argument("--fetch", action="store_true", help="fetch openwrt main first")
    ap.add_argument("--fetch-retries", type=int, default=4,
                    help="git fetch attempts on transient DNS/network errors")
    ap.add_argument("--fetch-delay", type=float, default=2.0,
                    help="initial fetch retry delay in seconds (doubles)")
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
    ap.add_argument("--no-regen", action="store_true",
                    help="skip the replay/regen loop after the mechanical carry")
    ap.add_argument("--no-readme", action="store_true",
                    help="skip readme_prereqs regeneration after the carry")
    ap.add_argument("--merge-shadow", default=None,
                    help="3-way merge a diverged shadow for manual porting")
    args = ap.parse_args()
    repo = root()
    if args.fetch:
        rc, out = fetch_with_retry(repo, attempts=args.fetch_retries,
                                   delay=args.fetch_delay)
        if out:
            sys.stdout.write(out)
        if rc:
            raise SystemExit(out[-4000:] or "git fetch failed")
    upstream = args.ref or rev(repo, "openwrt/main") or rev(repo, "FETCH_HEAD")
    if not upstream:
        raise SystemExit("no upstream ref; use --fetch or --ref")
    plan = build_plan(repo, args.base, upstream, args.old, args.new)
    if args.merge_shadow:
        raise SystemExit(merge_shadow(repo, plan, args.merge_shadow))
    if args.verify_carry:
        failures = verify_carry(repo, plan)
        for f in failures:
            print(f"CARRY MISMATCH {f}")
        manual = [a for a in plan["actions"]
                  if a["action"] == "manual" and not a.get("accepted")]
        for a in manual:
            print(f"MANUAL (skipped) {a['target']} {a['path']}: {a.get('note', '')}")
        for a in plan["actions"]:
            if a.get("accepted"):
                print(f"ACCEPTED MANUAL {a['target']} {a['path']}")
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
