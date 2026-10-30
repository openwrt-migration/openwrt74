#!/usr/bin/env python3
"""Re-derive target branches from the previous kernel version's reference.

When a kernel migration is done twice (7.3 then 7.4) the branches of the
newer kernel are the same migration one kernel version later.  This tool
rebuilds every target chain on the current generic tip using the older
kernel's branches (fetched as ``refs/remotes/<ref>/*``) as the reference:

  1/4  = the reference (1/4) payload verbatim with the versioned
         directories renamed (patches-<old> -> patches-<new>,
         files-<old> -> files-<new>, config-<old> -> config-<new>); the
         unversioned part of the target tree comes from the current
         upstream base, so upstream's new target files land in 1/4.
  2/4  = deletions only (the new kernel's deletion set, which is a superset
         of the old one: the extra patches are obsolete on the new kernel
         but still needed by the old one).
  3/4  = modifications only (the reviewed new-kernel re-anchors and
         modifications, preserved verbatim -- they are new-API specific).
  4/4  = config-<new>, the target's Makefile (KERNEL_TESTING_PATCHVER) and
         any other 4/4 file the branch carries.
  readme + seeds.

The existing branches are read from ``refs/backup/<target>.pre-rederive74``
(or the live branch on the first run), so a re-run is idempotent.  Targets
that have no branch yet are derived from the reference chain entirely
(2/4, 3/4, 4/4 and readme+seeds come from the reference too).

Two payload defects carried over from the 6.18 snapshots are repaired:
  * starfive/sunxi: `brcmfmac43430a0-sdio.txt` was materialised as a
    regular file instead of a symlink;
  * realtek: (1/4) carried a stale `files-6.18` subtree instead of the
    base content.

Nothing here re-derives patch content: the new-kernel 3/4 work is reviewed
and new-API specific, so it is carried over unchanged.

Usage:
  rederive_from_ref.py                      # report only
  rederive_from_ref.py --apply [--targets t ...]
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import git, root  # noqa: E402

OLD = "7.3"
NEW = "7.4"
REF = "l73"
UPSTREAM = "openwrt/main"
IDX = Path(f"/tmp/opencode/kernel-migration/rederive-from-ref-index-{os.getpid()}")

# payload defect to repair (materialised symlink)
SYMLINK_FIX = "base-files/lib/firmware/brcm/brcmfmac43430a0-sdio.txt"


def rev(repo, spec):
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet",
                        spec], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return r.stdout.decode().strip() or None


def tree(repo, ref, prefix=""):
    """path -> (blob, mode)."""
    out = {}
    args = ["ls-tree", "-r", ref]
    if prefix:
        args += ["--", prefix]
    for line in git(*args, repo=repo).splitlines():
        meta, path = line.split("\t", 1)
        mode, typ, sha = meta.split()
        out[path] = (sha, mode)
    return out


def chain(repo, ref, base):
    out = {}
    for line in git("log", "--format=%H %s", f"{base}..{ref}", repo=repo).splitlines():
        sha, subj = line.split(" ", 1)
        for k in ("(1/4)", "(2/4)", "(3/4)", "(4/4)"):
            if k in subj and k not in out and not subj.startswith("generic"):
                out[k] = sha
    return out


def nstat(repo, a, b, pathspec=None):
    out = {}
    args = ["diff", "--name-status", "--no-renames", a, b]
    if pathspec:
        args += ["--", pathspec]
    for line in git(*args, repo=repo).splitlines():
        p = line.split("\t")
        if len(p) >= 2:
            out[p[1]] = p[0]
    return out


def blob_of(repo, ref, path):
    """(sha, mode) of a path in a tree, or None."""
    for line in git("ls-tree", ref, "--", path, repo=repo).splitlines():
        meta, pth = line.split("\t", 1)
        if pth == path:
            mode, typ, sha = meta.split()
            return (sha, mode)
    return None


def to_new(path):
    """Old-kernel tree path -> new-kernel tree path.

    The 1/4 tree holds BOTH the base copy (patches-6.18, files-6.18,
    config-6.18) and the new shadow (patches-<old>, files-<old>,
    config-<old>).  The base copy keeps its name; the shadow is renamed.
    """
    p = path.replace(f"/patches-{OLD}/", f"/patches-{NEW}/")
    p = p.replace(f"/files-{OLD}/", f"/files-{NEW}/")
    if p.endswith(f"config-{OLD}"):
        p = p[: -len(OLD)] + NEW
    return p


def is_shadow(path):
    """True for the versioned shadow (the new kernel's own copy)."""
    return (f"/patches-{OLD}/" in path or f"/files-{OLD}/" in path
            or path.endswith(f"config-{OLD}"))


class Plan:
    """Everything needed to rebuild one target's chain."""

    def __init__(self, repo, name, ref, ref_base, upstream):
        self.repo = repo
        self.name = name
        self.ref = ref
        self.ref73 = f"{ref}/{name}"
        self.upstream = upstream
        self.c73 = chain(repo, self.ref73, ref_base)
        self.has74 = rev(repo, name) is not None
        # The old chain is read from the backup ref, not from the live
        # branch: after the first re-derivation the live branch already
        # holds the new chain, and re-running must stay idempotent.
        self.old_ref = f"refs/backup/{name}.pre-rederive74"
        self.old_rev = rev(repo, self.old_ref) or (
            rev(repo, name) if self.has74 else None)
        self.c74 = {}
        self.old_base = None
        if self.old_rev:
            # the old chain's base is the parent of its (1/4) commit
            for ln in git("log", "--format=%H %s", self.old_rev, repo=repo).splitlines():
                sha, subj = ln.split(" ", 1)
                if "(1/4)" in subj and not subj.startswith("generic"):
                    self.old_base = rev(repo, sha + "^")
                    break
            if self.old_base:
                self.c74 = chain(repo, self.old_rev, self.old_base)
        self.p73_1 = tree(repo, self.c73["(1/4)"], f"target/linux/{name}/")
        self.tip74 = tree(repo, self.old_rev, f"target/linux/{name}/") if self.old_rev else {}
        self.up = tree(repo, upstream, f"target/linux/{name}/")
        self.old1 = tree(repo, self.c74["(1/4)"], f"target/linux/{name}/") if self.c74 else {}
        self.old2 = tree(repo, self.c74["(2/4)"], f"target/linux/{name}/") if self.c74 else {}
        self.old3 = tree(repo, self.c74["(3/4)"], f"target/linux/{name}/") if self.c74 else {}
        self.old4 = tree(repo, self.c74["(4/4)"], f"target/linux/{name}/") if self.c74 else {}

    # -- 1/4 ---------------------------------------------------------------
    def one_four(self):
        """path -> (sha, mode) for the new 1/4 payload.

        The reference (1/4) payload is copied verbatim with the versioned
        directories renamed; the reference branch is itself aligned with
        the same upstream base, so its unversioned tree already holds
        upstream's current target content.
        """
        out = {}
        for path, v in self.p73_1.items():
            out[to_new(path)] = v
        # repair: the stale files-6.18 subtree must equal the base
        out = self._fix_stale_files618(out)
        # repair: materialised symlinks
        out = self._fix_symlinks(out)
        return out

    def _fix_stale_files618(self, out):
        """files-6.18 is base content: it must equal the upstream base."""
        pre = f"target/linux/{self.name}/files-6.18/"
        base = tree(self.repo, self.upstream, pre)
        for path in list(out):
            if path.startswith(pre):
                if path in base:
                    out[path] = base[path]
                else:
                    del out[path]
        for path, v in base.items():
            out.setdefault(path, v)
        return out

    def _fix_symlinks(self, out):
        """Restore symlinks that the payload materialised as regular files."""
        for path in list(out):
            if not path.endswith(SYMLINK_FIX):
                continue
            base = tree(self.repo, self.upstream, path)
            if base and base[path][1] == "120000":
                out[path] = base[path]
        return out

    # -- 2/4 ---------------------------------------------------------------
    def two_four(self):
        """Deleted paths (new-version names).

        With an existing branch the set is derived from its old
        1/4 -> 2/4 deletions, re-expressed against the NEW 1/4 payload.
        For a brand-new branch the reference's 2/4 deletions are used.
        """
        deleted = set()
        if not self.has74:
            for path, st in nstat(self.repo, self.c73["(1/4)"],
                                  self.c73["(2/4)"]).items():
                if st == "D":
                    deleted.add(to_new(path))
            return deleted
        old_del = {p for p, st in nstat(self.repo, self.c74["(1/4)"],
                                        self.c74["(2/4)"]).items() if st == "D"}
        one = self.one_four()
        # map: file name -> new path, for the patches the new 1/4 carries
        by_name = {}
        for path in one:
            if f"/patches-{NEW}/" in path:
                by_name.setdefault(path.rsplit("/", 1)[1], []).append(path)
        for path in old_del:
            deleted.update(by_name.get(path.rsplit("/", 1)[1], []))
        return deleted

    # -- 3/4 ---------------------------------------------------------------
    def three_four(self):
        """Modified paths (new-version names) and their content."""
        out = {}
        if not self.has74:
            for path, st in nstat(self.repo, self.c73["(2/4)"],
                                  self.c73["(3/4)"]).items():
                if st in ("M", "A"):
                    b = blob_of(self.repo, self.ref73, path)
                    if b:
                        out[to_new(path)] = b
            return out
        for path, st in nstat(self.repo, self.c74["(2/4)"], self.c74["(3/4)"]).items():
            if st in ("M", "A") and path in self.tip74:
                out[path] = self.tip74[path]
        return out

    # -- 4/4 ---------------------------------------------------------------
    def four_four(self):
        out = {}
        if not self.has74:
            for path, st in nstat(self.repo, self.c73["(3/4)"],
                                  self.c73["(4/4)"]).items():
                if st not in ("M", "A"):
                    continue
                b = blob_of(self.repo, self.ref73, path)
                if not b:
                    continue
                newpath = to_new(path)
                if newpath.endswith("/Makefile"):
                    sha, mode = b
                    txt = git("show", f"{self.ref73}:{path}", repo=self.repo)
                    txt = txt.replace(f"KERNEL_TESTING_PATCHVER:={OLD}",
                                      f"KERNEL_TESTING_PATCHVER:={NEW}")
                    sha = subprocess.run(["git", "-C", str(self.repo),
                                          "hash-object", "-w", "--stdin"],
                                         input=txt.encode(), check=True,
                                         stdout=subprocess.PIPE).stdout.decode().strip()
                    b = (sha, mode)
                out[newpath] = b
            return out
        for path in nstat(self.repo, self.c74["(3/4)"], self.c74["(4/4)"]):
            if path in self.tip74:
                out[path] = self.tip74[path]
        return out


# ------------------------------------------------------------- rebuilding

def build(repo, plan, newbase):
    name = plan.name
    env = dict(os.environ, GIT_INDEX_FILE=str(IDX))

    def tree_from(mapping, base_tree, remove=()):
        """base_tree with `mapping` applied and `remove` deleted."""
        IDX.unlink(missing_ok=True)
        subprocess.run(["git", "-C", str(repo), "read-tree", base_tree], env=env,
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for path, (sha, mode) in mapping.items():
            subprocess.run(["git", "-C", str(repo), "update-index", "--add",
                            "--cacheinfo", f"{mode},{sha},{path}"], env=env, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # removals come last: a path that is not in the index yet is a
        # no-op for --force-remove
        for path in remove:
            subprocess.run(["git", "-C", str(repo), "update-index", "--force-remove",
                            "--", path], env=env, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        out = subprocess.run(["git", "-C", str(repo), "write-tree"], env=env, check=True,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        IDX.unlink(missing_ok=True)
        return out.stdout.decode().strip()

    def commit(tree_sha, parent, msg):
        msg = msg.rstrip("\n") + "\n"
        out = subprocess.run(["git", "-C", str(repo), "commit-tree", tree_sha,
                              "-p", parent], input=msg.encode(),
                             env=dict(os.environ), check=True,
                             stdout=subprocess.PIPE)
        return out.stdout.decode().strip()

    base_tree = git("rev-parse", newbase + "^{tree}", repo=repo).strip()
    one = plan.one_four()
    two = plan.two_four()
    three = plan.three_four()
    four = plan.four_four()

    # 1/4 replaces the target subtree with the reference payload: paths the
    # base carries but the reference 1/4 does not (e.g. patches-6.18 files
    # the reference branch removed) must be dropped.
    base_sub = tree(repo, newbase, f"target/linux/{name}/")
    drop = sorted(set(base_sub) - set(one))
    t1 = tree_from(one, base_tree, remove=drop)
    c1 = commit(t1, newbase, f"{name} {NEW} (1/4): copy patches and config from 6.18")
    # 2/4: delete the obsolete patches (the rest of the 1/4 payload is
    # inherited unchanged)
    t2 = tree_from(one, t1, remove=two)
    c2 = commit(t2, c1, f"{name} {NEW} (2/4): delete outdated backports")
    t3 = tree_from(three, t2)
    c3 = commit(t3, c2, f"{name} {NEW} (3/4): update patches")
    t4 = tree_from(four, t3)
    c4 = commit(t4, c3, f"{name} {NEW} (4/4): fix configuration")
    add = {}
    src_ref = name if plan.has74 else plan.ref73
    for p in git("ls-tree", "--name-only", src_ref, repo=repo).split():
        if p == f"readme.{name}.md" or (p.startswith("knowngood") and p.endswith(".config")):
            add[p] = (rev(repo, f"{src_ref}:{p}"), "100644")
    t5 = tree_from(add, t4)
    c5 = commit(t5, c4, f"{name} {NEW} implementation readme")
    # documented extra payload (e.g. qualcommbe's ath12k patch) lives in
    # the non-migration commit above the readme: carry it over too
    extra = {}
    src_extra = plan.old_rev
    if src_extra and plan.old_base:
        from audit import extra_payload_prefixes
        prefixes = extra_payload_prefixes(name)
        if prefixes:
            base_extra = tree(repo, plan.old_base, "")
            for p in git("ls-tree", "-r", "--name-only", src_extra,
                         repo=repo).split():
                if not any(p.startswith(x) for x in prefixes):
                    continue
                # only files the old branch added/changed over its base
                tipl = blob_of(repo, src_extra, p)
                if tipl and tipl != base_extra.get(p):
                    extra[p] = tipl
    if extra:
        t6 = tree_from(extra, t5)
        if t6 != t5:
            msg = git("log", "-1", "--format=%B", src_extra, repo=repo).strip()
            if not msg:
                msg = f"{name} {NEW} extra payload"
            c6 = commit(t6, c5, msg)
            return c1, c2, c3, c4, c5, c6
    return c1, c2, c3, c4, c5


def main():
    global OLD, NEW, REF, UPSTREAM
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--targets", nargs="*", default=None)
    ap.add_argument("--base", default="generic")
    ap.add_argument("--version", default=NEW)
    ap.add_argument("--old-version", default=OLD)
    ap.add_argument("--ref", default=None,
                    help="reference branch namespace (default l<old-version>)")
    ap.add_argument("--ref-base", default=None,
                    help="reference generic tip (default <ref>/generic)")
    ap.add_argument("--upstream", default=UPSTREAM)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    OLD = args.old_version
    NEW = args.version
    REF = args.ref or ("l" + OLD.replace(".", ""))
    UPSTREAM = args.upstream
    repo = root()
    ref_base = args.ref_base or rev(repo, f"{REF}/generic")
    if not ref_base:
        raise SystemExit(f"reference base not found: {REF}/generic")
    upstream = rev(repo, UPSTREAM)
    if not upstream:
        raise SystemExit(f"upstream ref not found: {UPSTREAM}")

    names = sorted(n.split("/", 1)[1] for n in
                   git("for-each-ref", "--format=%(refname:short)",
                       f"refs/remotes/{REF}", repo=repo).split()
                   if (repo / "target/linux" / n.split("/", 1)[1]).is_dir())
    if args.targets:
        names = [n for n in names if n in args.targets]

    report = {}
    for name in names:
        p = Plan(repo, name, REF, ref_base, upstream)
        one = p.one_four()
        two = p.two_four()
        three = p.three_four()
        four = p.four_four()
        report[name] = dict(one4=len(one), two4=len(two), three4=len(three),
                            four4=len(four), has74=p.has74)
        print(f"{name:12s} has74={str(p.has74):5s} 1/4={len(one):5d} 2/4={len(two):4d} "
              f"3/4={len(three):4d} 4/4={len(four):3d}")
        if args.apply:
            if not p.has74:
                print(f"   NEW branch {name} (derived from the {OLD} reference)")
            newbase = rev(repo, args.base)
            old = rev(repo, name)
            result = build(repo, p, newbase)
            tip = result[-1]
            if old:
                # keep the first backup: a re-run must not overwrite the
                # pre-rederivation tip with an intermediate one
                if not rev(repo, f"refs/backup/{name}.pre-rederive74"):
                    git("update-ref", f"refs/backup/{name}.pre-rederive74", old,
                        repo=repo)
                git("update-ref", f"refs/heads/{name}", tip, old, repo=repo)
                print(f"   rebuilt {name}: {old[:9]} -> {tip[:9]}")
            else:
                git("update-ref", f"refs/heads/{name}", tip, repo=repo)
                print(f"   created {name}: {tip[:9]}")
    if args.json:
        print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
