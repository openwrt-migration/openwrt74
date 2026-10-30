#!/usr/bin/env python3
import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from common import branch_shape_issues, branches, commit_subjects, commits_since, git, root


def save(outfile, base, repo):
    base_sha = git("rev-parse", base, repo=repo).strip()
    lines = [
        "# kernel-migration history snapshot",
        "# base " + base + " " + base_sha,
        "# saved " + datetime.now(timezone.utc).isoformat(timespec="seconds"),
    ]
    names = branches(repo, exclude=(base, "openwrt618"))
    for branch in names:
        sha = git("rev-parse", branch, repo=repo).strip()
        subjects = commit_subjects(base_sha, branch, repo=repo)
        lines.append(branch + " " + sha + " " + str(len(subjects)))
        lines.extend("  " + s for s in subjects)
    Path(outfile).write_text("\n".join(lines) + "\n")
    print("saved", len(names), "branches to", outfile)


def load_snapshot(path):
    base = base_sha = None
    data = {}
    current = None
    for line in Path(path).read_text().splitlines():
        if line.startswith("# "):
            parts = line[2:].split()
            if parts and parts[0] == "base" and len(parts) >= 3:
                base, base_sha = parts[1], parts[2]
            continue
        if line.startswith("  "):
            if current:
                data[current]["subjects"].append(line[2:])
            continue
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) >= 3:
            current = parts[0]
            data[current] = {"sha": parts[1], "subjects": []}
    return base, base_sha, data


def saved_issues(saved, repo):
    issues = []
    sbase, sbase_sha, data = load_snapshot(saved)
    if not sbase or not sbase_sha:
        return [("snapshot", "unreadable", saved)]
    if git("cat-file", "-t", sbase_sha, repo=repo, check=False) != "commit\n":
        return [("snapshot", "base-missing", sbase, sbase_sha)]
    names = branches(repo, exclude=(sbase, "openwrt618"))
    for name, rec in data.items():
        if name not in names:
            issues.append((name, "branch-deleted", rec["sha"]))
            continue
        new_subjects = commit_subjects(sbase_sha, name, repo=repo)
        missing = list((Counter(rec["subjects"]) - Counter(new_subjects)).elements())
        added = list((Counter(new_subjects) - Counter(rec["subjects"])).elements())
        if missing:
            issues.append((name, "lost-subjects", missing))
        if added:
            issues.append((name, "new-subjects", added))
    for name in names:
        if name not in data:
            issues.append((name, "branch-new"))
    return issues


def verify(base, exceptions, saved, repo):
    expected = {}
    for item in exceptions or []:
        if "=" in item:
            name, count = item.split("=", 1)
            expected[name] = int(count)
    issues = []
    for branch in branches(repo, exclude=(base, "openwrt618")):
        issues += branch_shape_issues(branch, commits_since(base, branch, repo), repo, expected.get(branch, 5))
    if saved:
        issues += saved_issues(saved, repo)
    print("issues", len(issues))
    for issue in issues:
        print(json.dumps(list(issue), ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    save_parser = sub.add_parser("save")
    save_parser.add_argument("outfile")
    save_parser.add_argument("--base", default="openwrt618")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--base", default="generic")
    verify_parser.add_argument("--saved")
    verify_parser.add_argument("--exceptions", action="append", default=[])
    args = parser.parse_args()
    repo = root()
    if args.cmd == "save":
        save(args.outfile, args.base, repo)
    else:
        verify(args.base, args.exceptions, args.saved, repo)


if __name__ == "__main__":
    main()
