#!/usr/bin/env python3
import os
import re
import shutil
import subprocess
from pathlib import Path


def root():
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    return Path(out.stdout.decode().strip())


def git(*args, repo=None, check=True):
    cmd = ["git", "-C", str(repo or root())] + [str(a) for a in args]
    out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=check)
    if not check and out.returncode:
        return ""
    return out.stdout.decode(errors="replace")


def git_bytes(*args, repo=None, check=True):
    cmd = ["git", "-C", str(repo or root())] + [str(a) for a in args]
    out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=check)
    return out.stdout


def tree_mode(tree, path, repo=None):
    """Mode (e.g. '100755') of `path` in `tree`, or None if it is absent.

    Regular-file and symlink modes are returned: `git ls-tree` also
    reports directory entries ('040000 tree ...'), which are not storable.
    """
    out = git("ls-tree", tree, "--", path, repo=repo, check=False)
    for line in out.splitlines():
        meta = line.split("\t", 1)[0].split()
        if len(meta) >= 2 and meta[0] in ("100644", "100755", "120000"):
            return meta[0]
    return None


def worktree_mode(path):
    """Mode of a worktree file as git would record it: a symlink stays a
    symlink (120000), otherwise the execute bit decides."""
    if os.path.islink(path):
        return "120000"
    try:
        st = os.stat(path)
    except OSError:
        return "100644"
    return "100755" if st.st_mode & 0o111 else "100644"


def resolve_mode(base_tree, tip_tree, path, repo=None, override=None):
    """Mode for a path that is about to be written into a tree.

    The base tree (the 1/4 commit's parent, i.e. the upstream-derived
    generic tip) wins, because modes are structural and a migration
    branch inherits them: this also heals a mode that a previous fold
    flattened.  A path that the branch added itself falls back to the
    branch tip and then to the worktree file.
    """
    if override:
        return override
    for tree in (base_tree, tip_tree):
        mode = tree_mode(tree, path, repo)
        if mode:
            return mode
    return worktree_mode(Path(repo or root(), path))


def branches(repo=None, exclude=()):
    names = git("for-each-ref", "--format=%(refname:short)", "refs/heads/", repo=repo).split()
    return sorted(n for n in names if n not in exclude)


def full_version(version, repo=None):
    path = (repo or root()) / "target/linux/generic" / ("kernel-" + version)
    text = path.read_text(errors="replace")
    match = re.search(r"^LINUX_VERSION-" + re.escape(version) + r"[ \t]*=[ \t]*(\S*)", text, re.M)
    suffix = match.group(1).strip() if match else ""
    if suffix.startswith("-"):
        return version + suffix
    if suffix:
        return version + suffix if suffix.startswith(".") else version + "-" + suffix
    return version


def patch_dirs(version, repo=None):
    repo = repo or root()
    return [repo / "target/linux/generic" / (d + "-" + version) for d in ("backport", "pending", "hack")]


def patch_files(version, repo=None):
    files = []
    for d in patch_dirs(version, repo):
        if d.is_dir():
            files.extend(sorted(d.glob("*.patch")))
    return files


def config_filter_patterns(repo=None):
    repo = repo or root()
    patterns = []
    path = repo / "target/linux/generic/config-filter"
    if not path.is_file():
        return patterns
    for line in path.read_text(errors="replace").splitlines():
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("# CONFIG_") and line.endswith(" is not set"):
            pat = line[len("# "):-len(" is not set")]
            patterns.append(re.compile("^" + pat + " is not set$"))
        elif line.startswith("CONFIG_") and "=" in line:
            patterns.append(re.compile("^" + line.split("=", 1)[0] + "="))
    return patterns


def is_filtered(line, patterns):
    line = line.rstrip("\n")
    return any(p.match(line) for p in patterns)


def commit_subject(commit, repo=None):
    return git("log", "-1", "--format=%s", commit, repo=repo).strip()


def commit_subjects(base, branch, repo=None):
    return git("log", "--format=%s", "--reverse", base + ".." + branch, repo=repo).splitlines()


def branch_shape_issues(branch, commits, repo=None, expected=5):
    issues = []
    subjects = [commit_subject(c, repo) for c in commits]
    if len(subjects) != expected:
        issues.append((branch, "commit-count", len(subjects), expected))
    for tag in ("(1/4)", "(2/4)", "(3/4)", "(4/4)"):
        if not any(tag in s for s in subjects):
            issues.append((branch, "missing-commit", tag))
    if not any("readme" in s.lower() for s in subjects):
        issues.append((branch, "missing-readme-commit"))
    return issues


def commits_since(base, branch, repo=None):
    return git("rev-list", "--reverse", base + ".." + branch, repo=repo).split()


def readme_section(branch, repo=None):
    text = git("show", branch + ":readme." + branch + ".md", repo=repo, check=False)
    rest = text.split("## Kernel and target prerequisites", 1)
    if len(rest) != 2:
        return None
    return rest[1].split("\n## ", 1)[0]


def version_key(v):
    """Sort key that orders 7.4.9 < 7.4.10 (lexical sort gets this wrong)."""
    return tuple(int(x) for x in re.findall(r"\d+", v))


def materialize_generic_series(repo, version, dest, ref="generic"):
    """Materialize the generic patch dirs from a git ref (never the working
    tree) into dest, returning the sorted patch file list. Kills the
    stale-checked-out-branch class of bugs."""
    import tempfile
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    rel = f"target/linux/generic"
    out = subprocess.run(["git", "-C", str(repo), "archive", ref, rel],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest)], input=out, check=True)
    files = []
    for d in ("backport-" + version, "pending-" + version, "hack-" + version):
        files.extend(sorted((dest / "target/linux/generic" / d).glob("*.patch")))
    return files
