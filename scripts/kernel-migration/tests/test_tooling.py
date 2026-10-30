#!/usr/bin/env python3
"""Regression tests for the migration helpers (temp git repos, no kernel).

Run with:
  python3 -m unittest discover -s scripts/kernel-migration/tests -v
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import json  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import audit  # noqa: E402
import common  # noqa: E402
import compile_test  # noqa: E402
import history  # noqa: E402
import align_engine  # noqa: E402

V = compile_test.SERIES
OLD = "6.18"


def run_git(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), *args],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       text=True, check=True)
    return p.stdout.strip()


def init_repo():
    repo = Path(tempfile.mkdtemp(prefix="km-test-"))
    run_git(repo, "init", "-q", "-b", "main")
    run_git(repo, "config", "user.email", "test@example.com")
    run_git(repo, "config", "user.name", "Test")
    return repo


def commit(repo, files, msg):
    for path, text in files.items():
        dst = repo / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text)
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", msg)
    return run_git(repo, "rev-parse", "HEAD")


class TestAcceptedManuals(unittest.TestCase):
    def test_fresh_accepted_and_stale_accepted(self):
        actions = [
            {"action": "manual", "path": "a", "shadow": "sa", "semantic_delta": 0},
            {"action": "manual", "path": "b", "shadow": "sb",
             "semantic_delta": 5, "note": "diverged"},
            {"action": "manual", "path": "c", "shadow": "sc", "semantic_delta": 5},
        ]
        align_engine.mark_accepted_manuals(actions, {"a", "sb"})
        self.assertTrue(actions[0].get("accepted"))
        self.assertFalse(actions[0].get("accepted_stale"))
        self.assertFalse(actions[1].get("accepted"))
        self.assertTrue(actions[1].get("accepted_stale"))
        self.assertIn("stale", actions[1]["note"])
        self.assertFalse(actions[2].get("accepted"))
        self.assertFalse(actions[2].get("accepted_stale"))


class TestVerifyCarry(unittest.TestCase):
    def setUp(self):
        self.repo = init_repo()
        self.base = commit(self.repo, {"base.txt": "base\n"}, "base")
        self.up_path = f"target/linux/t1/patches-{OLD}/x.patch"
        self.sh_path = f"target/linux/t1/patches-{V}/x.patch"
        self.up_patch = (
            "--- a/f\n+++ b/f\n@@ -1,3 +1,4 @@ fn\n a\n+b\n c\n")
        self.same_patch = (
            "--- a/f\n+++ b/f\n@@ -10,3 +10,4 @@\n a\n+b\n c\n")
        self.changed_patch = (
            "--- a/f\n+++ b/f\n@@ -10,3 +10,5 @@\n a\n+b\n+z\n c\n")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_reanchored_copy_passes_and_changed_copy_fails(self):
        run_git(self.repo, "checkout", "-q", "-b", "t1", self.base)
        commit(self.repo, {self.sh_path: self.same_patch}, "t1 placeholder")
        run_git(self.repo, "checkout", "-q", "-b", "t2", self.base)
        commit(self.repo, {self.sh_path: self.changed_patch}, "t2 placeholder")
        up = commit(self.repo, {self.up_path: self.up_patch}, "upstream")
        plan = {
            "base": self.base, "upstream": up,
            "actions": [
                {"action": "copy", "target": "t1",
                 "path": self.up_path, "shadow": self.sh_path},
            ],
        }
        self.assertEqual(align_engine.verify_carry(self.repo, plan), [])
        plan["actions"] = [
            {"action": "copy", "target": "t2",
             "path": self.up_path, "shadow": self.sh_path},
        ]
        failures = align_engine.verify_carry(self.repo, plan)
        self.assertEqual(len(failures), 1)
        self.assertIn("shadow mismatch", failures[0])


class TestAuditEquivalence(unittest.TestCase):
    def _repo(self, base_patch):
        repo = init_repo()
        path6 = f"target/linux/t1/patches-{OLD}/x.patch"
        pathv = f"target/linux/t1/patches-{V}/x.patch"
        base = commit(repo, {path6: base_patch}, "base")
        run_git(repo, "branch", "generic", base)
        run_git(repo, "checkout", "-q", "-b", "t1", base)
        old_patch = "--- a/f\n+++ b/f\n@@ -1,3 +1,4 @@\n a\n+b\n c\n"
        c1 = commit(repo, {pathv: old_patch}, f"t1 {V} (1/4): copy")
        tip = commit(repo, {"readme.t1.md": "x\n"}, "t1 readme")
        return repo, pathv, [c1, tip]

    def tearDown(self):
        for name in ("repo",):
            repo = getattr(self, name, None)
            if repo:
                shutil.rmtree(repo, ignore_errors=True)

    def test_hunk_offset_only_patch_is_not_stale(self):
        same_changes = "--- a/f\n+++ b/f\n@@ -10,3 +10,4 @@ fn\n a\n+b\n c\n"
        repo, pathv, commits = self._repo(same_changes)
        try:
            issues = audit.equivalence_issues("t1", commits, "generic", V, OLD, repo)
            self.assertEqual(issues, [])
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_changed_patch_body_is_still_stale(self):
        changed = "--- a/f\n+++ b/f\n@@ -10,3 +10,5 @@\n a\n+b\n+z\n c\n"
        repo, pathv, commits = self._repo(changed)
        try:
            issues = audit.equivalence_issues("t1", commits, "generic", V, OLD, repo)
            self.assertEqual(issues, [["t1", "equivalence-stale-clean", pathv]])
        finally:
            shutil.rmtree(repo, ignore_errors=True)


class TestHistoryOwners(unittest.TestCase):
    def test_current_version_owner_regexes(self):
        self.assertEqual(history._owner_index(
            f"target/linux/lantiq/patches-{V}/x.patch", "lantiq", 5), 2)
        self.assertEqual(history._owner_index(
            f"target/linux/realtek/files-{V}/x.c", "realtek", 5), 2)
        self.assertEqual(history._owner_index(
            f"target/linux/lantiq/config-{V}", "lantiq", 5), 3)
        self.assertEqual(history._owner_index(
            f"target/linux/generic/pending-{V}/x.patch", "generic", 6), 2)
        self.assertEqual(history._owner_index(
            "target/linux/lantiq/dts/board.dts", "lantiq", 5), 0)

    def test_generic_config_filter_owned_by_configuration_commit(self):
        # AGENTS.md: generic 4/4 owns the build-system changes, which include
        # `config-filter`.  It lives under target/linux/generic/, so the
        # classifier must not assume a repo-root-relative bare name.
        self.assertEqual(history._owner_index(
            "target/linux/generic/config-filter", "generic", 6), 3)

    def test_generic_helpers_paths_not_owned_by_configuration_commit(self):
        for path in ("KERNEL-7.4.md", "AGENTS.md",
                     "scripts/kernel-migration/history.py"):
            self.assertEqual(history._owner_index(path, "generic", 6), 5,
                             f"{path} should be owned by the helpers commit")

    def test_target_config_filter_is_not_generic_build_system(self):
        # A target's own config-filter (if any) is not part of the generic
        # build-system payload and must not resolve to the target's 4/4.
        owner = history._owner_index(
            f"target/linux/lantiq/config-filter", "lantiq", 5)
        self.assertNotEqual(owner, 3)


class TestMigrationBranches(unittest.TestCase):
    def test_base_branches_filtered_by_target_directory(self):
        repo = init_repo()
        try:
            for d in ("generic", "foo"):
                (repo / "target/linux" / d).mkdir(parents=True)
            commit(repo, {"x": "x\n"}, "base")
            run_git(repo, "branch", "foo")
            run_git(repo, "branch", "legacy-base")
            got = common.migration_branches(repo, exclude=("generic",))
            self.assertEqual(got, ["foo"])
        finally:
            shutil.rmtree(repo, ignore_errors=True)


class TestFetchRetry(unittest.TestCase):
    def _run(self, responses, attempts=4, delay=0.01):
        calls = []
        def fake_run(*a, **k):
            calls.append(a)
            rc, out = responses[min(len(calls) - 1, len(responses) - 1)]
            return SimpleNamespace(returncode=rc, stdout=out)
        with mock.patch.object(common.subprocess, "run", fake_run), \
             mock.patch.object(common.time, "sleep") as slept, \
             redirect_stdout(StringIO()):
            from contextlib import redirect_stderr
            err = StringIO()
            with redirect_stderr(err):
                rc, out = common.fetch_with_retry(
                    Path("."), attempts=attempts, delay=delay)
        return rc, out, calls, slept.call_count, err.getvalue()

    def test_transient_failures_are_retried(self):
        rc, out, calls, sleeps, err = self._run([
            (1, "fatal: unable to access: Could not resolve host\n"),
            (1, "fatal: unable to access: Could not resolve host\n"),
            (0, "From https://example.invalid\n"),
        ])
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, 2)
        self.assertIn("attempt 1/4", err)
        self.assertIn("From https://example.invalid", out)

    def test_exhausted_retries_fail_closed(self):
        rc, out, calls, sleeps, err = self._run([
            (128, "fatal: unable to access: Could not resolve host\n"),
        ], attempts=3, delay=0.5)
        self.assertEqual(rc, 128)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, 2)


class TestCompileTestRecord(unittest.TestCase):
    full = f"{V}.99"

    def _record(self, text):
        repo = Path(tempfile.mkdtemp(prefix="km-test-"))
        try:
            (repo / "readme.foo.md").write_text(text)
            calls = []
            fake = SimpleNamespace(returncode=0, stdout="")
            with mock.patch.object(compile_test, "full_version",
                                   lambda version, r: self.full), \
                 mock.patch.object(compile_test.subprocess, "run",
                                   lambda *a, **k: calls.append(a) or fake), \
                 redirect_stdout(StringIO()):
                ok = compile_test.record_result(
                    repo, "foo", "rtl838x", "knowngood.config", V)
            return ok, (repo / "readme.foo.md").read_text(), len(calls)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_plain_74_style_row(self):
        ok, out, calls = self._record(
            "- `rtl838x` — `knowngood.config`.\n")
        self.assertTrue(ok)
        self.assertEqual(out, f"- `rtl838x` — `knowngood.config` (Linux {self.full}).\n")
        self.assertEqual(calls, 1)

    def test_versioned_row(self):
        ok, out, calls = self._record(
            f"- `rtl838x` — `knowngood.config` (Linux {V}.9).\n")
        self.assertEqual(out, f"- `rtl838x` — `knowngood.config` (Linux {self.full}).\n")
        self.assertEqual(calls, 1)

    def test_device_annotation(self):
        ok, out, calls = self._record(
            "- `rtl838x` — `knowngood.config` (linksys_mx8500).\n")
        self.assertEqual(
            out,
            f"- `rtl838x` — `knowngood.config` (Linux {self.full}; linksys_mx8500).\n")
        self.assertEqual(calls, 1)

    def test_rc_version(self):
        ok, out, calls = self._record(
            f"- `rtl838x` — `knowngood.config` (Linux {V}-rc5).\n")
        self.assertEqual(out, f"- `rtl838x` — `knowngood.config` (Linux {self.full}).\n")
        self.assertEqual(calls, 1)

    def test_already_current_does_not_fold(self):
        text = f"- `rtl838x` — `knowngood.config` (Linux {self.full}).\n"
        ok, out, calls = self._record(text)
        self.assertTrue(ok)
        self.assertEqual(out, text)
        self.assertEqual(calls, 0)


class TestReadmePrereqsBranchGuard(unittest.TestCase):
    def test_refuses_write_on_wrong_branch(self):
        import readme_prereqs
        repo = init_repo()
        try:
            (repo / "scripts" / "kernel-migration").mkdir(parents=True)
            commit(repo, {"x": "x\n"}, "base")
            run_git(repo, "branch", "generic")
            run_git(repo, "checkout", "-q", "-b", "mxs")
            with mock.patch.object(readme_prereqs, "root", lambda: repo), \
                 mock.patch.object(readme_prereqs, "rewrite",
                                   lambda *a, **k: "text\n"), \
                 mock.patch.object(readme_prereqs, "git",
                                   lambda *a, **k: "mxs\n"), \
                 mock.patch.object(sys, "argv",
                                   ["readme_prereqs.py", "realtek",
                                    "--version", V, "--write"]):
                with self.assertRaises(SystemExit):
                    readme_prereqs.main()
        finally:
            shutil.rmtree(repo, ignore_errors=True)


class TestGenericAudit(unittest.TestCase):
    def _generic(self):
        repo = init_repo()
        for tag in ("(1/4)", "(2/4)", "(3/4)", "(4/4)"):
            commit(repo, {f"target/linux/generic/{tag}": tag + "\n"},
                   f"generic {tag}")
        commit(repo, {"package/feed-fix": "f\n"}, "7.4 feed fixes: x")
        commit(repo, {"scripts/helper": "h\n"},
               "provide AGENTS.md, KERNEL-7.4.md, and helper scripts to assist LLMs")
        run_git(repo, "branch", "generic")
        return repo

    def test_clean_generic_has_no_issues(self):
        repo = self._generic()
        try:
            self.assertEqual(audit.generic_issues("generic", V, OLD, repo), [])
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_stacked_commit_is_flagged(self):
        repo = self._generic()
        try:
            run_git(repo, "checkout", "-q", "generic")
            commit(repo, {"target/linux/generic/extra": "e\n"},
                   "generic: 7.4: late cherry-pick")
            issues = audit.generic_issues("generic", V, OLD, repo)
            self.assertTrue(any(i[1] == "commit-count" for i in issues), issues)
        finally:
            shutil.rmtree(repo, ignore_errors=True)


class TestKconfigSweepHint(unittest.TestCase):
    def test_detects_new_prompts(self):
        d = Path(tempfile.mkdtemp(prefix="km-test-"))
        try:
            log = d / "compile.log"
            log.write_text("* Cache aware load balance (SCHED_CACHE) [Y/n/?] (NEW)\n"
                           "* Restart config...\n")
            hint = compile_test.kconfig_sweep_hint("realtek", "rtl839x", V, log)
            self.assertIn("kconfig_sweep.py realtek rtl839x", hint)
            self.assertIn("SCHED_CACHE", hint)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_no_prompt_no_hint(self):
        d = Path(tempfile.mkdtemp(prefix="km-test-"))
        try:
            log = d / "compile.log"
            log.write_text("  CC   foo.o\n  LD   vmlinux\n")
            self.assertEqual(
                compile_test.kconfig_sweep_hint("realtek", "rtl839x", V, log), "")
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestRelocateRow(unittest.TestCase):
    def test_row_moves_out_of_additional_block(self):
        text = (
            "**Compile-tested against Linux 7.4 with these seeds:**\n"
            "- `rtl838x` — `knowngood.config` (Linux 7.4).\n"
            "\n"
            "**Additional known-good device seeds (not compile-tested on 7.4):**\n"
            "- `rtl839x` — `knowngood2.config` (Linux 7.4).\n"
            "- `rtl930x` — `knowngood3.config` (Linux 7.4).\n")
        out = compile_test._relocate_to_compiled(
            text, "- `rtl839x` — `knowngood2.config` (Linux 7.4).")
        self.assertLess(out.index("rtl839x"), out.index("Additional known-good"))
        self.assertIn("- `rtl930x` — `knowngood3.config` (Linux 7.4).", out)

    def test_heading_dropped_when_empty(self):
        text = ("**Compile-tested:**\n"
                "- `rtl838x` — `knowngood.config` (Linux 7.4).\n"
                "\n"
                "**Additional known-good device seeds (not compile-tested):**\n"
                "- `rtl839x` — `knowngood2.config` (Linux 7.4).\n")
        out = compile_test._relocate_to_compiled(
            text, "- `rtl839x` — `knowngood2.config` (Linux 7.4).")
        self.assertNotIn("Additional known-good", out)

    def test_row_already_in_primary_block_unchanged(self):
        text = ("**Compile-tested:**\n"
                "- `rtl838x` — `knowngood.config` (Linux 7.4).\n")
        self.assertEqual(
            compile_test._relocate_to_compiled(
                text, "- `rtl838x` — `knowngood.config` (Linux 7.4)."), text)


class TestAlignUpstreamRetry(unittest.TestCase):
    """align_upstream must persist the compile plan before --execute so a
    manual-item stop (exit 8) can resume the compile tests on --retry."""

    def _repo(self):
        repo = Path(tempfile.mkdtemp(prefix="km-test-"))
        (repo / ".git").mkdir(parents=True)
        return repo

    def _fake_git(self, repo):
        def fake(*args, **kwargs):
            if args[:2] == ("branch", "--show-current"):
                return "generic\n"
            if args[:2] == ("status", "--porcelain"):
                return ""
            if args[:2] == ("rev-parse", "--absolute-git-dir"):
                return str(repo / ".git")
            return ""
        return fake

    def test_exit8_records_compile_plan(self):
        import align_upstream
        repo = self._repo()
        plan = {"behind": 1, "ahead": 6, "merge_base": "abc",
                "affected_targets": ["realtek"], "actions": [],
                "upstream": "deadbeef"}
        try:
            with mock.patch.object(align_upstream, "root", lambda: repo), \
                 mock.patch.object(align_upstream, "git", self._fake_git(repo)), \
                 mock.patch.object(align_upstream, "disk_guard", lambda: None), \
                 mock.patch.object(align_upstream.subprocess, "run",
                                   lambda cmd, *a, **k:
                                   SimpleNamespace(returncode=0,
                                                   stdout=json.dumps(plan),
                                                   stderr="")), \
                 mock.patch.object(align_upstream, "stream",
                                   lambda cmd, r: 8), \
                 mock.patch.object(sys, "argv",
                                   ["align_upstream.py", "--no-fetch",
                                    "--version", V]):
                rc = align_upstream.main()
            self.assertEqual(rc, 8)
            marker = json.loads((repo / ".git" /
                                 f"align-upstream-{V}.pending.json").read_text())
            self.assertEqual(marker["compile_plan"], [{"target": "realtek"}])
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_retry_runs_recorded_compile(self):
        import align_upstream
        repo = self._repo()
        (repo / ".git" / f"align-upstream-{V}.pending.json").write_text(
            json.dumps({"rc": 8, "upstream": "abc",
                        "compile_plan": [{"target": "realtek"}],
                        "message": "manual"}))
        plan = {"behind": 0, "ahead": 6, "merge_base": "abc",
                "affected_targets": [], "actions": [], "upstream": "deadbeef"}
        ran = []

        def fake_run(cmd, *a, **k):
            if any("align_engine.py" in str(c) for c in cmd):
                return SimpleNamespace(returncode=0,
                                       stdout=json.dumps(plan), stderr="")
            ran.append(cmd)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        try:
            with mock.patch.object(align_upstream, "root", lambda: repo), \
                 mock.patch.object(align_upstream, "git", self._fake_git(repo)), \
                 mock.patch.object(align_upstream, "disk_guard", lambda: None), \
                 mock.patch.object(align_upstream.subprocess, "run", fake_run), \
                 mock.patch.object(align_upstream, "stream",
                                   lambda cmd, r: ran.append(cmd) or 0), \
                 mock.patch.object(sys, "argv",
                                   ["align_upstream.py", "--retry",
                                    "--no-fetch", "--version", V]):
                rc = align_upstream.main()
            self.assertEqual(rc, 0)
            self.assertTrue(any("compile_test.py" in " ".join(c)
                                and "realtek" in " ".join(c)
                                for c in ran), ran)
            self.assertFalse((repo / ".git" /
                              f"align-upstream-{V}.pending.json").exists())
        finally:
            shutil.rmtree(repo, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
