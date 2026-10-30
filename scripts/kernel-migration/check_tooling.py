#!/usr/bin/env python3
"""Check that the migration helpers are self-consistent and version-correct.

Checks:
  * no helper script carries a hard-coded other-kernel-version token
    (the sibling series in a single-series tree); rederive_from_ref.py and
    this checker are exempt because they intentionally mention both series.
  * if the sibling repo (openwrt73 <-> openwrt74) is present, every helper
    file matches after normalising both series tokens to <VER>, and the shared
    AGENTS.md body (everything from `## Working method` on) matches too.  The
    dual-series rederive_from_ref.py is compared verbatim because it names both
    series.

Usage: check_tooling.py [--sibling PATH]
"""
import argparse
import difflib
import re
import sys
from pathlib import Path

from common import root

EXEMPT_VERSION_SCAN = {"rederive_from_ref.py", "check_tooling.py"}


def read_series(repo):
    p = repo / "scripts/kernel-migration/compile_test.py"
    m = re.search(r'^SERIES\s*=\s*"([0-9]+\.[0-9]+)"', p.read_text(), re.M)
    if not m:
        raise SystemExit(f"check_tooling: cannot read SERIES from {p}")
    return m.group(1)


def normalize(text, version):
    for token in (version.replace(".", "\\."), version, version.replace(".", "_")):
        text = text.replace(token, "<VER>")
    return text


def helper_files(repo):
    base = repo / "scripts/kernel-migration"
    out = {}
    for p in sorted(base.rglob("*")):
        if (not p.is_file() or "__pycache__" in p.parts
                or p.suffix in (".pyc", ".orig", ".rej", ".bak")):
            continue
        out[str(p.relative_to(base))] = p
    return out


def scan_wrong_tokens(repo, version):
    errors = []
    want_minor = version.split(".")[1]
    pat = re.compile(r"7(?:\\\.|\.|_)([34])")
    for p in sorted((repo / "scripts/kernel-migration").glob("*.py")):
        if p.name in EXEMPT_VERSION_SCAN:
            continue
        for i, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
            for m in pat.finditer(line):
                if m.group(1) != want_minor:
                    errors.append(
                        f"{p.name}:{i}: wrong version token {m.group(0)!r} "
                        f"(this tree is {version})")
    return errors


def compare_sibling(repo, version, sibling):
    errors = []
    if sibling is None:
        return [f"sibling repo not found for {repo.name} (use --sibling)"], False
    if not (sibling / "scripts/kernel-migration").is_dir():
        return [f"sibling has no scripts/kernel-migration: {sibling}"], False
    sib_version = read_series(sibling)
    ours = helper_files(repo)
    theirs = helper_files(sibling)
    for rel in sorted(set(ours) | set(theirs)):
        if rel not in ours:
            errors.append(f"missing here: {rel} (present in {sibling.name})")
            continue
        if rel not in theirs:
            errors.append(f"missing in {sibling.name}: {rel}")
            continue
        if rel == "rederive_from_ref.py":
            # Intentionally names both series identically in both trees.
            a = ours[rel].read_text(errors="replace")
            b = theirs[rel].read_text(errors="replace")
        else:
            a = normalize(ours[rel].read_text(errors="replace"), version)
            b = normalize(theirs[rel].read_text(errors="replace"), sib_version)
        if a != b:
            diff = list(difflib.unified_diff(
                a.splitlines(), b.splitlines(),
                fromfile=f"{repo.name}/{rel}", tofile=f"{sibling.name}/{rel}",
                lineterm=""))
            errors.append(f"tooling drift in {rel}:\n" + "\n".join(diff[:80]))
    for doc in ("AGENTS.md",):
        pa, pb = repo / doc, sibling / doc
        if not pa.is_file() or not pb.is_file():
            errors.append(f"{doc} missing in one repo")
            continue
        ta = pa.read_text(errors="replace")
        tb = pb.read_text(errors="replace")
        if "## Working method" in ta:
            ta = ta[ta.index("## Working method"):]
        if "## Working method" in tb:
            tb = tb[tb.index("## Working method"):]
        na = normalize(ta, version)
        nb = normalize(tb, sib_version)
        if na != nb:
            diff = list(difflib.unified_diff(
                na.splitlines(), nb.splitlines(),
                fromfile=f"{repo.name}/{doc}", tofile=f"{sibling.name}/{doc}",
                lineterm=""))
            errors.append(f"docs drift in {doc}:\n" + "\n".join(diff[:80]))
    return errors, True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sibling", default=None)
    args = ap.parse_args()
    repo = root()
    version = read_series(repo)
    errors = scan_wrong_tokens(repo, version)
    sibling = Path(args.sibling).resolve() if args.sibling else None
    if sibling is None:
        name = repo.name
        cand = repo.parent / ("openwrt74" if name == "openwrt73" else
                              "openwrt73" if name == "openwrt74" else "")
        if cand and (cand / "scripts/kernel-migration").is_dir():
            sibling = cand
    sib_errors, checked_sibling = compare_sibling(repo, version, sibling)
    errors += sib_errors
    if errors:
        for e in errors:
            print("check_tooling: " + e, file=sys.stderr)
        return 1
    msg = f"check_tooling: OK (version {version}"
    if checked_sibling:
        msg += f", sibling {sibling.name} identical modulo version tokens"
    msg += ")"
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
