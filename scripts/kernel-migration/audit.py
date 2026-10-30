#!/usr/bin/env python3
import argparse
import json
import re
from common import (branch_shape_issues, commits_since, commit_subject, full_version, git, migration_branches, readme_section, root)


def parse_exceptions(values):
    out = {}
    for v in values or []:
        if "=" in v:
            name, count = v.split("=", 1)
            out[name] = int(count)
    return out


def patch_changes(commits, repo):
    changes = {}
    for c in commits[1:]:
        if "readme" in commit_subject(c, repo).lower():
            continue
        for line in git("diff-tree", "--no-commit-id", "--name-status", "-r", c, repo=repo).splitlines():
            parts = line.split("\t", 1)
            if len(parts) != 2:
                continue
            status, path = parts
            if status in ("A", "M", "D") and "/patches-" in path and path.endswith(".patch"):
                changes[path.split("/")[-1]] = status
    return changes


def config_count(commits, version, repo):
    if not commits:
        return 0
    c4 = [c for c in commits if "(4/4)" in commit_subject(c, repo)]
    if not c4:
        return None
    c4 = c4[0]
    syms = set()
    for line in git("diff-tree", "--no-commit-id", "--name-status", "-r", c4, repo=repo).splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        status, path = parts
        if status not in ("A", "M") or "config-" not in path:
            continue
        diff = git("diff", c4 + "^", c4, "--", path, repo=repo)
        syms.update(re.findall(r"^\+(?:# )?(CONFIG_[A-Za-z0-9_]+)", diff, re.M))
    return len(syms)


def readme_placement_issues(commits, target, repo):
    issues = []
    pattern = re.compile(r"(^|/)readme\." + re.escape(target) + r"\.md$|(^|/)knowngood\d*\.config$")
    for c in commits:
        subject = commit_subject(c, repo)
        if "readme" in subject.lower():
            continue
        for line in git("diff-tree", "--no-commit-id", "--name-status", "-r", c, repo=repo).splitlines():
            parts = line.split("\t", 1)
            if len(parts) == 2 and parts[0] in ("A", "D", "M") and pattern.search(parts[1]):
                issues.append([target, "readme-file-placement", parts[0], parts[1], subject])
    return issues


def readme_claims(section, target, version):
    lines = section.split("\n")
    idx = [i for i, line in enumerate(lines) if line.startswith("- ")]
    blocks = []
    for j, i in enumerate(idx):
        end = idx[j + 1] if j + 1 < len(idx) else len(lines)
        blocks.append(lines[i:end])
    patch_block = next((b for b in blocks if b[0].startswith("- `target/linux/" + target + "/patches-" + version + "`")), [])
    claimed = set(re.findall(r"`([^`]+\.patch)`", "\n".join(patch_block)))
    match = re.search(r"(\d+) new defaults appended", section)
    count = int(match.group(1)) if match else None
    return claimed, count


def tested_seeds(target, repo):
    text = git("show", target + ":readme." + target + ".md", repo=repo)
    tested = set(re.findall(r"^- `([^`]+)` —", text, re.M))
    seeds = {s for s in git("ls-tree", "--name-only", target, repo=repo).split() if re.fullmatch(r"knowngood\d*\.config", s)}
    return tested, seeds


def readme_structure_issues(target, version, repo):
    """Structural checks on readme.<target>.md: trailing newline, duplicate
    seed rows, an `iteration` qualifier left on the current point version,
    and a patch name listed in more than one of the removed / added /
    refreshed lists."""
    text = git("show", target + ":readme." + target + ".md", repo=repo, check=False)
    issues = []
    if not text:
        return [[target, "readme-missing"]]
    if not text.endswith("\n"):
        issues.append([target, "readme-newline"])
    try:
        full = full_version(version, repo)
    except OSError:
        full = version
    rows = re.findall(r"^- `([a-z0-9_]+)` — `(knowngood\d*\.config)`", text, re.M)
    seen, dup = set(), []
    for r in rows:
        if r in seen and r not in dup:
            dup.append(r)
        seen.add(r)
    if dup:
        issues.append([target, "readme-duplicate-seed", dup[:4]])
    if re.search(r"\(Linux " + re.escape(full) + r"[^)]*\biteration\b", text):
        issues.append([target, "readme-iteration", full])
    section = readme_section(target, repo) or ""
    cur, lists = None, {}
    for line in section.split("\n"):
        m = re.match(r"  - (.*)$", line)
        if m:
            h = m.group(1)
            if "outdated backports removed" in h:
                cur = "removed"
            elif "new patch" in h and "added" in h:
                cur = "added"
            elif "refreshed" in h:
                cur = "refreshed"
            else:
                cur = None
            continue
        if cur:
            for n in re.findall(r"`([^`]+\.patch)`", line):
                lists.setdefault(cur, set()).add(n)
    rem, add, ref = (lists.get("removed", set()), lists.get("added", set()),
                     lists.get("refreshed", set()))
    names = sorted((rem & (add | ref)) | (add & ref))
    if names:
        issues.append([target, "readme-patch-dup", names[:4]])
    return issues


EXTRA_PAYLOAD_PREFIXES = {
    # qualcommbe's non-migration commit carries a mac80211 ath12k patch
    # outside the target payload (see AGENTS.md, "Commit shape is fixed").
    "qualcommbe": ("package/kernel/mac80211/patches/ath12k/",),
}


def extra_payload_prefixes(target):
    """Documented per-branch allowances: paths outside the standard payload
    that the branch deliberately carries. The reparent rebuild must carry
    them; the purity gate and audit must not flag them."""
    return EXTRA_PAYLOAD_PREFIXES.get(target, ())


def tree_purity_paths(target, base, repo):
    """Paths where target differs from base outside its own payload:
    target/linux/<target>/, readme.<target>.md and knowngood* seeds,
    minus documented extra-payload allowances."""
    spec = [".", f":(exclude)target/linux/{target}", f":(exclude)readme.{target}.md",
            ":(exclude)knowngood*.config", ":(exclude)knowngood.config"]
    names = [n for n in git("diff", "--name-only", f"{base}..{target}", "--", *spec, repo=repo).splitlines() if n]
    return sorted(n for n in names
                  if not any(n.startswith(p) for p in extra_payload_prefixes(target)))


def _tree_blobs(repo, ref, prefix):
    out = {}
    for line in git("ls-tree", "-r", ref, "--", prefix, repo=repo).splitlines():
        if "\t" not in line:
            continue
        meta, path = line.split("\t", 1)
        parts = meta.split()
        if len(parts) >= 3 and parts[1] == "blob":
            out[path] = parts[2]
    return out


def _to_old(path, old, new):
    if f"/patches-{new}/" in path:
        return path.replace(f"/patches-{new}/", f"/patches-{old}/", 1)
    if f"/files-{new}/" in path:
        return path.replace(f"/files-{new}/", f"/files-{old}/", 1)
    if path.endswith(f"/config-{new}"):
        return path[: -len(new)] + old
    return None


def _to_new(path, old, new):
    if f"/patches-{old}/" in path:
        return path.replace(f"/patches-{old}/", f"/patches-{new}/", 1)
    if f"/files-{old}/" in path:
        return path.replace(f"/files-{old}/", f"/files-{new}/", 1)
    if path.endswith(f"/config-{old}"):
        return path[: -len(old)] + new
    return None


def equivalence_issues(target, commits, base, version, old_version, repo):
    """Early-warning drift check (same classification as drift_scan.py).

    Only the unambiguous classes are hard issues:
      stale-clean    tip still holds the frozen 1/4 blob while the base
                     6.18 blob changed (carry missed this path)
      stale-new      upstream added a 6.18 file with no 7.4 copy yet
      stale-deleted  upstream deleted the 6.18 file but the identical 7.4
                     copy is still present
    stale-modified (intentional 7.4 adaptation), stale-aligned (carried),
    stale-removed-locally (2/4 deletion) and upstream-added-present-locally
    are expected states and are not flagged.
    """
    from align_engine import blob_text as _blob_text
    c1 = next((c for c in commits
               if "(1/4)" in commit_subject(c, repo)
               and "generic" not in commit_subject(c, repo).lower()), None)
    if c1 is None:
        return []
    prefix = f"target/linux/{target}"
    b1 = _tree_blobs(repo, c1, prefix)
    tip = _tree_blobs(repo, target, prefix)
    oldmap = {}
    for path, sha in _tree_blobs(repo, base, prefix).items():
        n = _to_new(path, old_version, version)
        if n:
            oldmap[n] = (path, sha)
    v_new = {p: sha for p, sha in b1.items() if _to_old(p, old_version, version)}
    issues = []
    for path in sorted(set(v_new) | set(oldmap)):
        if path in oldmap and path not in v_new:
            if path not in tip:
                issues.append([target, "equivalence-stale-new", path])
            continue
        if path in v_new and path not in oldmap:
            if tip.get(path) == v_new[path]:
                issues.append([target, "equivalence-stale-deleted", path])
            continue
        s1, s6 = v_new[path], oldmap[path][1]
        if s1 != s6 and tip.get(path) == s1:
            # A shadow kept alongside an upstream hunk-offset-only change
            # (same added/removed lines, different headers/context/offsets)
            # is intentional, not stale.
            if path.endswith(".patch"):
                def _changes(t):
                    return [l for l in t.splitlines()
                            if l.startswith(("+", "-"))
                            and not l.startswith(("+++", "---"))]
                if _changes(_blob_text(repo, s6)) == _changes(_blob_text(repo, tip.get(path))):
                    continue
            issues.append([target, "equivalence-stale-clean", path])
    return issues


def tree_purity_issues(target, base, repo):
    """A branch may only differ from its base in its own payload:
    target/linux/<target>/, readme.<target>.md and knowngood* seeds.
    Anything else (scripts, include/, package/, other targets' files,
    the generic series) is either stale base content or a lost base
    change -- typically from a tree-preserving reparent across a
    content-changing generic update."""
    names = tree_purity_paths(target, base, repo)
    if names:
        return [[target, "tree-purity", names[:6], len(names)]]
    return []


def generic_issues(base, version, old_version, repo):
    """Audit the base (generic) branch's own shape, which the target loop
    never inspects.  Catches commits stacked above the helpers commit (e.g.
    cherry-picks left on top), a wrong commit count, a missing commit, and
    the same delete-then-add placement defect the target loop checks."""
    if not git("rev-parse", "--verify", base, repo=repo, check=False).strip():
        return [[base, "branch-missing"]]
    # Walk back to the (1/4) commit so stacked commits above the helpers
    # commit are still counted (a fixed ~6 window would hide them).
    lines = git("log", "--format=%H %s", base, repo=repo).splitlines()
    start = None
    for i, line in enumerate(lines):
        if "(1/4)" in line:
            start = i
            break
    if start is None:
        return [[base, "missing-commit", "(1/4)"]]
    commits = [l.split(" ", 1)[0] for l in lines[:start + 1]]
    commits.reverse()
    tags = [commit_subject(c, repo) for c in commits]
    issues = []
    if len(tags) != 6:
        issues.append((base, "commit-count", len(tags), 6))
    for tag in ("(1/4)", "(2/4)", "(3/4)", "(4/4)"):
        if not any(tag in s for s in tags):
            issues.append((base, "missing-commit", tag))
    if not any("feed fixes" in s for s in tags):
        issues.append((base, "missing-commit", "feed fixes"))
    if not any("helper scripts" in s for s in tags):
        issues.append((base, "missing-commit", "helpers"))
    c2 = next((c for c in commits if "(2/4)" in commit_subject(c, repo)), None)
    c3 = next((c for c in commits if "(3/4)" in commit_subject(c, repo)), None)
    if c2 and c3:
        del2 = {line.split("\t", 1)[1] for line in git(
            "diff-tree", "-M", "--no-commit-id", "--name-status", "-r", c2,
            repo=repo).splitlines()
            if "\t" in line and line.split("\t", 1)[0] == "D"}
        add3 = {line.split("\t", 1)[1] for line in git(
            "diff-tree", "-M", "--no-commit-id", "--name-status", "-r", c3,
            repo=repo).splitlines()
            if "\t" in line and line.split("\t", 1)[0] == "A"}
        overlap = sorted(p for p in del2 & add3 if "/patches-" in p)
        if overlap:
            issues.append([base, "delete-then-add", overlap[:5], len(overlap)])
    return issues


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="generic")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--version", default="7.4")
    parser.add_argument("--old-version", default="6.18",
                        help="previous kernel series whose tree the base carries")
    parser.add_argument("--exceptions", action="append", default=[])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    repo = root()
    exceptions = parse_exceptions(args.exceptions)
    excludes = set(args.exclude)
    issues = []
    issues += generic_issues(args.base, args.version, args.old_version, repo)
    targets = migration_branches(repo, exclude=excludes | {args.base})
    for target in targets:
        issues += tree_purity_issues(target, args.base, repo)
        commits = commits_since(args.base, target, repo)
        issues += branch_shape_issues(target, commits, repo, exceptions.get(target, 5))
        issues += readme_placement_issues(commits, target, repo)
        issues += readme_structure_issues(target, args.version, repo)
        issues += equivalence_issues(target, commits, args.base, args.version,
                                       args.old_version, repo)
        for tag, flag in (("(2/4)", "A"), ("(3/4)", "D")):
            matches = [c for c in commits if tag in commit_subject(c, repo)]
            if not matches:
                issues.append([target, tag, "missing"])
                continue
            for line in git("diff-tree", "-M", "--no-commit-id", "--name-status", "-r", matches[0], repo=repo).splitlines():
                parts = line.split("\t", 1)
                if len(parts) == 2 and parts[0] == flag and "/patches-" in parts[1]:
                    issues.append([target, tag, "placement", parts[1]])
                    break
        c2 = next((c for c in commits if "(2/4)" in commit_subject(c, repo)), None)
        c3 = next((c for c in commits if "(3/4)" in commit_subject(c, repo)), None)
        if c2 and c3:
            del2 = {line.split("\t", 1)[1] for line in git(
                "diff-tree", "-M", "--no-commit-id", "--name-status", "-r", c2,
                repo=repo).splitlines()
                if "\t" in line and line.split("\t", 1)[0] == "D"}
            add3 = {line.split("\t", 1)[1] for line in git(
                "diff-tree", "-M", "--no-commit-id", "--name-status", "-r", c3,
                repo=repo).splitlines()
                if "\t" in line and line.split("\t", 1)[0] == "A"}
            overlap = sorted(p for p in del2 & add3 if "/patches-" in p)
            if overlap:
                issues.append([target, "delete-then-add", overlap[:5], len(overlap)])
        section = readme_section(target, repo)
        if not section:
            issues.append([target, "readme-section", "missing"])
            continue
        claimed, claim_count = readme_claims(section, target, args.version)
        actual = patch_changes(commits, repo)
        if claimed != set(actual):
            issues.append([target, "patch-list", sorted(claimed - set(actual))[:5], sorted(set(actual) - claimed)[:5]])
        cfg_count = config_count(commits, args.version, repo)
        if claim_count != cfg_count:
            issues.append([target, "config-count", claim_count, cfg_count])
        tested, seeds = tested_seeds(target, repo)
        if len(tested) != len(seeds):
            issues.append([target, "seed-coverage", len(tested), len(seeds)])
    result = {"branches": len(targets), "issues": issues}
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("branches", result["branches"], "issues", len(issues))
        for issue in issues:
            print(issue)


if __name__ == "__main__":
    main()
