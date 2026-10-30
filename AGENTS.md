# Agent working notes — OpenWrt kernel migration

This is a reusable playbook for moving OpenWrt targets from an old LTS kernel
(`<old>`) to a newer one (`<new>`). The current 7.4 migration lives on `generic` in this tree;
use prior migration work as a reference implementation, not as a fixed set of
SHAs.

Local `generic` is the authoritative baseline. `x86` is the base target and must
carry x86-specific changes; generic must not carry base-target-only files.
Plan, status, and known-broken packages live in `KERNEL-<new>.md`; the current
example is `KERNEL-7.4.md`.

Local overrides: this file wins over the agent's generic defaults on conflict.

## Quick start

- Routine upstream alignment: `python3 scripts/kernel-migration/align_upstream.py`
  (fetch, plan, rebase/reparent/carry, regen/readmes, audit, compile-test
  affected targets). Use `--dry-run --no-fetch` to inspect first; see Upstream
  alignment and Recovering from an align_upstream.py stop when it fails.
- After any helper change: `python3 scripts/kernel-migration/selftest.py`.
- State/verification check: `python3 scripts/kernel-migration/audit.py --base
  generic --version <new> --old-version <old> --exceptions qualcommbe=6`;
  `audit.py` exits 0 even with issues, so treat `issues > 0` as blocking.
- Repair worktree changes/history with `history.py fold-patches`; move targets
  after generic changes with `history.py reparent`; never hand-roll chain
  rebuilds.

## Working method

### Tooling correctness is a migration blocker

- A bug in a helper script is never deferred, downgraded to "minor", or worked
  around in a target branch, scratch copy, or uncommitted working-tree file.
  Fix it immediately in the same session, in the generic helpers commit, and
  re-run the affected stage from the committed refs.  Patch bugs are caught by
  the next compile; tooling bugs are reused on every target and every round,
  so they silently multiply if left.
- Every fixed tooling bug gets a regression test in
  `scripts/kernel-migration/tests/test_tooling.py` (temp git repositories and
  fixtures, no kernel trees).  Reproduce the failure before fixing it, test
  both the fixed path and the still-failing path, and test error/exit paths —
  not only the happy path.
- After any helper change run `python3 scripts/kernel-migration/selftest.py`
  from the repo root.  It runs the unittest suite and `check_tooling.py`,
  which rejects hard-coded wrong-series tokens and unintended helper drift
  (editor backups `.orig`/`.rej`/`.bak` are ignored).
- Cite `file:line`; never cite your own summary. Re-read the source before
  asserting what a patch or register does.
- Attribute before confessing: check pristine upstream / `git show` before
  blaming a patch — offsets and patch-size deltas lie.
- When build output contradicts the sources on disk, suspect stale
  `build_dir/` first: clean the affected package and rebuild before theorizing.
- Before writing a patch, enumerate 2-3 candidate mechanisms and pick the
  smallest diff that carries the design.
- `build_dir/` is not a stable reference. Copy files out before analysing and
  re-check mtime/diff before quoting a line number read minutes earlier.
- NEVER build scratch kernel trees with `cp -al` / hardlinks: a single in-place
  write silently corrupts the shared "pristine" source and invalidates every
  later patch/verify result. Use `cp -a`. Re-extract from `dl/linux-*.tar.xz`
  and `diff -rq` against a fresh extraction if a base tree is ever suspect.
- Never silently replace a user artifact: back it up, say where, say why.
- Enumerate small sets completely; sampling is for large sets only, then state
  the basis.
- Scratch work goes in `/tmp/opencode` (pre-approved). `/tmp` is a small (~8G)
  tmpfs and a full kernel tree is ~1.8G: check `df -h / /tmp` before each heavy step,
  clean stale `regen-*` / `replay` / copied kernel trees immediately after use,
  and remove `build_dir/toolchain-*` (~4G each) after `staging_dir/toolchain-*`
  is installed, or parallel targets will exhaust disk/inodes. Clean the whole
  per-subtarget build directory (`build_dir/target-*/linux-<target>_<subtarget>`),
  not just the inner `linux-<new>.*` tree. Keep at least 5G free on `/` and 3G
  free on `/tmp`; stop and clean before the next step if either guard fails.
- Destructive git operations are branch-aware accidents waiting to happen:
  print `git branch --show-current` before any `reset --hard`/checkout of
  another branch, and confirm with `git log --oneline -1` afterwards that the
  intended ref moved.
- Before any history rewrite, run `scripts/kernel-migration/history.py save
  <file>` (see History rewrites and rebases); tip-only head lists cannot reveal
  a lost interior commit.
- Do not start ad-hoc or full-image builds unless explicitly asked.
  Non-compiling audits and `make kernel_oldconfig` are allowed when needed for
  verification.  Bounded `compile_test.py` runs are authorized when running
  `align_upstream.py` or when asked to compile-test a target.

## Commit shape and placement

Never append a commit for follow-up work. The shape is part of the contract:
generic is the four migration commits, then the feed-fix commit if present,
then one helpers commit (`provide AGENTS.md, KERNEL-<new>.md, and helper
scripts to assist LLMs`); a target is its four migration commits plus the
implementation-readme commit (plus `qualcommbe`'s one non-migration commit,
which carries a mac80211 ath12k patch under
`package/kernel/mac80211/patches/ath12k/` — the one documented
extra-payload allowance, listed in `audit.py EXTRA_PAYLOAD_PREFIXES`).
Any other branch difference outside the standard payload is a defect to
remove, never a whitelist candidate.

Amend the commit that owns the change: a patch fix into 3/4 (a late deletion
into 2/4), a config fix into 4/4, a readme/seed edit into the
implementation-readme commit, and a helper-script, `AGENTS.md`, or
`KERNEL-<new>.md` edit into the helpers commit. Squash, never stack; the
commit count and subjects must be unchanged after the edit.

Placement invariant: `(2/4)` is deletions only and a path deleted there must
never be re-added in `(3/4)`.  If a patch deleted in 2/4 is still needed, keep
the 1/4 blob through 2/4 and modify it in 3/4; repair delete-then-add by
folding the 1/4 content with `--owner 1` then the 3/4 content with `--owner 2`
(`audit.py` flags `delete-then-add`).

## Migration sequence

For a future kernel or newer upstream:

1. Update `generic` first: copy generic patches/config, classify and delete
   obsolete backports, refresh/regenerate remaining patches, then update
   kernel version, build system, and generic config.
2. Rebase/rebuild each target from the updated `generic`, using its existing
   branch as advisory content where the `<old>` patch is unchanged upstream.
3. Re-run audits (patch placement, readmes, seeds) after each history rewrite.
4. Compile only under the authorization rules in Working method.

`generic` may be edited incrementally (patches, config, scripts, docs) without
touching targets. But the moment target work resumes, reparent all targets onto
the current `generic` tip first; otherwise they keep the old base and miss
those fixes.

## Patch handling

Never hand-write or hand-edit patch hunks. Edit the code (or a scratch copy),
then generate hunks with canonical `diff -u` / `git diff`.

After regenerating a patch, verify every hunk against the upstream original by
intent, not just by zero-fuzz replay: a hunk that applied with fuzz or at a
shifted offset can compile yet land in the wrong place (a table entry at the
wrong index, a call in the wrong branch). For array, register-map or enum
edits, assert the invariant explicitly after the edit (e.g. "bank 1 must still
resolve to `RST_CTRL1`"). Never accept `-F3` placement as the post-state;
re-anchor deliberately or treat the hunk as failed.

A patch's base is "the tree produced by all preceding patches". Reconstruct
that in `/tmp`; never generate against a tree you did not produce, never
against the live `build_dir/`. The base is pristine `<new>` + generic files +
generic backport/pending/hack-<new> patches + the target's `files/` and
`files-<new>/` (OpenWrt copies files before patches — see `include/quilt.mk`).
A scan that omits them reports false pass/fail.

Prefer zero offsets; an offset means the base is stale. Refresh to a fixed
point and replay the whole series until no patch shows offset/fuzz. If an
explicit override tolerates offsets in untouched patches, record it; fuzz and
FAILED remain unacceptable. A clean replay is necessary but NOT sufficient:
alignment-based rebases can apply cleanly yet insert code in the wrong
function or outside it. Only a compile catches that class of error.

After any patch edit, verify hunk counts from the bodies, run `patch --dry-run`,
compute the diffstat, and compare the patch with the `<old>` counterpart.
A diffstat/body mismatch is a strong signal that a hunk was dropped.
Run `scripts/checkpatch.pl --no-tree` on new/changed hunks; clear ERRORs
(OpenWrt SOB/header noise excepted), and compare ERROR counts against the
old-kernel counterpart to separate inherited noise from new errors.
Patch files end with a newline. Satisfy both `patch` and `git apply`.

Patch placement: extend the patch that owns adjacent logic; stand alone when
touching pristine upstream code. Never duplicate upstream content or graft
unrelated behaviour onto someone else's patch. One invariant, one
implementation. Prefer an existing carrier over new plumbing; list callers
before changing a signature.

### DSA tag IDs

Pristine Linux `<new>` defines a contiguous range of DSA tag IDs; OpenWrt-added
tags must use a reserved high range above it so lower-numbered `<old>` backports
can be imported later without collisions. On import, renumber the patch's
`*_VALUE` defines instead of copying the old numbering; duplicate enum values
compile but cause protocol collisions and duplicate `case` labels.

The values are kernel-internal and config symbols do not change. Numeric-only
renumbering needs a clean replay plus targeted compiles, not a full oldconfig
sweep. Regenerate every affected patch from its exact preceding-patch base in
series order, since later patches carry earlier values as context.

### Obsolete-patch detection

Do not rely on version prefixes alone. A patch is obsolete only if its unique
change is present in pristine `<new>`. Useful signals:

- reverse-application (`patch -R --dry-run`) succeeds on pristine `<new>`;
- all added code lines are already present in the affected source file;
- version-prefixed backports whose subject/sha landed upstream.

A failed hunk is not proof of obsolescence: the new kernel may have moved the
surrounding nodes/helpers. Rebase unless the unique change exists upstream.
`align_engine.py`'s `candidate_obsolete` heuristic is intentionally
conservative (added-code lines must appear in the pristine tarball). If a
backport is superseded only after an API migration, verify the pristine `<new>`
source manually and use the `1/4` copy + `2/4` delete placement.

## Rebuilding generic

Use the current `generic` branch and `KERNEL-<new>.md` as advisory, but
re-derive content from pristine `<new>` and the actual upstream diff.

The four migration commits are:

1. `<generic> <new> (1/4): copy patches and config from <old>`
   - Copy generic `backport-<old>`, `pending-<old>`, `hack-<old>` to `<new>`.
   - Copy `target/linux/generic/config-<old>` to `config-<new>`.
   - Do not copy target-specific configs or base-target files here.
2. `<generic> <new> (2/4): delete outdated backports`
   - Delete only patches confirmed upstream in `<new>`.
3. `<generic> <new> (3/4): update patches`
   - Reuse the advisory branch's `<new>` patch content only when the `<old>`
     source is unchanged. If upstream changed the `<old>` patch, regenerate
     from the exact `<new>` base instead of copying the old forward-port.
   - Keep generic API signatures consistent with package call sites.
4. `<generic> <new> (4/4): fix configuration`
   - Add `target/linux/generic/kernel-<new>` (version and hash).
   - Apply generic build-system changes (`include/kernel.mk`,
     `include/image.mk`, `config-filter`, package kernel module `.mk` files).
   - Add `KERNEL_TESTING_PATCHVER` for the base target in the base target
     branch, not in generic.

Feed fixes belong in generic as `target/linux/generic/hack-<new>/*-kernel-<new>.patch`
meta-patches that materialise feed patches. `feeds/` is git-ignored and lost on
feeds update; feed breakage itself is fixed upstream in the feeds.

## Rebuilding a target

The kernel move is four commits per target, in this order. Use the existing
target branch as advisory content, but re-derive from current generic and
pristine `<new>`; inspect migrated branches for reference shape. A finished
target branch carries the 4 migration commits plus an implementation-readme
commit (5 total); the only current exception is `qualcommbe`, which adds one
non-migration commit on top (6 total).

This section is for a first migration. To carry an existing target onto a newer
`generic` or point release, do not rebuild: reparent it (see History rewrites and
rebases) and amend the owning commits in place.

1. `<target> <new> (1/4): copy patches and config from <old>`
   - Baseline is local `generic`, never a remote-tracking ref.
   - Copy `target/linux/<target>/patches-<old>` to `patches-<new>`.
   - Copy each subtarget `config-<old>` to `config-<new>` (or root config for
     single-config targets). Check renamed symbols between versions.
   - If `files-<old>/` exists, copy to `files-<new>/`. Unversioned `files/` is
     copied for every kernel version; do not duplicate it.
2. `<target> <new> (2/4): delete outdated backports`
   - Deletions only. Move late-discovered deletions into this commit, not 3/4.
3. `<target> <new> (3/4): update patches`
   - Additions and modifications only. Regenerate changed/new patches from
     the correct base; reuse advisory `<new>` versions when `<old>` unchanged.
4. `<target> <new> (4/4): fix configuration`
   - Set `KERNEL_TESTING_PATCHVER:=<new>` alongside unchanged
     `KERNEL_PATCHVER:=<old>`.
   - Edit `config-<new>` files; do not add them wholesale here if 1/4 already
     copied them. Config edits belong in 4/4, not 1/4.
   - If the build reports `Missing kernel version/hash file for .`, check that
     `KERNEL_TESTING_PATCHVER` is set, not `kernel-<new>`.

Empty 2/4 or 3/4 commits are valid. Coverage check: compare the directories in
`target/linux/` (minus `generic`) with
`git for-each-ref --format='%(refname:short)' refs/heads/`; every
non-`generic` target has a branch (including the `x86` base target).

## Re-deriving a target from upstream drift

An existing target branch is a frozen snapshot of `patches-<old>` /
`files-<old>` / `config-<old>` from migration time. Two kinds of drift
accumulate:

- kernel-side drift: `<new>` point releases shift patch context; fix with
  `refresh.py` / `regen_patch.py`.
- upstream-side drift: upstream rewrites, adds or deletes `<old>` patches, or
  refactors `files-<old>`; measure it with `upstream_diff.py` and
  `drift_scan.py`.

Default to incremental refresh. Copy-correcting a stale 1/4 in place works only
while upstream changes are disjoint from the target series; when upstream has
renumbered, split or rewritten the series, re-derive a new chain with 1/4
verbatim from the current `<old>` tree. Re-derivation is a reviewed merge, not a
scripted rebuild; do not automate the judgment classes.

When re-derivation is warranted:

1. Preserve the old branch (`<target>.old` or a backup ref). Do not delete it
   until the new branch passes the full verification ladder.
2. Build a new `<target>` chain on the current `generic` tip: 1/4 copies today's
   `patches-<old>` -> `patches-<new>`, `config-<old>` -> `config-<new>`,
   `files-<old>` -> `files-<new>`. Copy, never move or rename; preserve file
   modes. The `<old>` trees must mirror the current base exactly; the branch's
   only payload is the `<new>` dirs.
3. Carry prior reviewed work before re-classifying: old 2/4 deletions and old
   3/4 modifications whose `<old>` content is unchanged since the old 1/4 carry
   directly. Patches that are new upstream or whose `<old>` content changed need
   a `replay.py --classify` + re-anchor pass. Dry-run the classification against
   `<target>.old`'s final series before constructing commits:
   - identical in old and new -> inherited;
   - different in both -> 3/4 modification: adopt the newer text, re-anchor on
     the exact `<new>` base, and keep adaptations unless upstream superseded
     their unique change;
   - old-only -> 2/4 deletion if copied in 1/4, or keep and re-verify if added
     by us in 3/4;
   - new-only -> evaluate and adopt in 3/4.
   Do not blanket-delete forward-ports merely because pristine `<new>` lacks
   their base, and do not overwrite newer `<old>` `files-<new>` with older
   backups: apply only the `<new>` adaptations the patch actually needs.
4. 4/4: copy the old branch's `KERNEL_TESTING_PATCHVER:=<new>` change and run a
   fresh device-seeded Kconfig sweep against the final 3/4 patch set using the
   1/4 baseline configs (not configs already edited by 4/4). Do not reuse sweep
   results from an earlier patch set; target patches can change symbol
   visibility.
5. Readme/seed commit: restore the old readme and all knowngood seeds, checking
   the inventory against backup refs; update tested rows and prerequisite
   bullets; keep seed numbering contiguous.
6. Run the full Verification ladder on the committed chain before declaring
   done or deleting the old branch; never leave the real fix only in worktree.
7. Converge: rerun `upstream_diff.py`; versioned-patch divergence should shrink
   toward zero.

## Kconfig sweep

NEVER discover new symbols by compiling: non-interactive `syncconfig` with stdin
at EOF prints `Error in reading or end of file.` and exits 0, silently taking
defaults for missing symbols (whole driver trees can be disabled without a build
failure). Use one non-compiling `make kernel_oldconfig` pass per
target/subtarget with a device-selected seed.

- Sweep after any 1/4 content change, against the final 3/4 patch set, using the
  1/4 baseline configs (not configs already edited by 4/4). Never reuse sweep
  results from an earlier patch set: target patches can change symbol
  visibility. Check any prompted symbol against the final Kconfig dependencies
  before accepting it.
- Merge the same inputs OpenWrt uses with `scripts/kconfig.pl`, including the
  filtered `.config` from `make defconfig` when symbols are only visible under
  `CONFIG_TESTING_KERNEL` or the selected target.
- Get ARCH from target/subtarget Makefiles; map OpenWrt names to kernel ARCH
  names (aarch64->arm64, mipsel->mips, riscv64->riscv, x86_64->x86; `uml` maps
  to `um` in `include/kernel.mk`).
- In a scratch kernel tree made with `cp -a`, run
  `yes '' | make -s -C <scratch> ARCH=<arch> KCONFIG_CONFIG=<merged> oldconfig`.
  Do not copy a prepared build tree into `/tmp`; run oldconfig in place with a
  separate `KCONFIG_CONFIG`, then clean the whole per-subtarget build directory.
- Treat sweep results as candidate discovery, not final authority: a compile can
  still reveal a missed `(NEW)` prompt; add that symbol to the owning config in
  4/4 and regenerate the readme.
- Add only symbols that appeared as `(NEW)` and survived
  `target/linux/generic/config-filter`; include digit-prefixed symbols and
  choice prompts (`[0-9A-Z]`). Do not add every resolved generated symbol. If a
  choice resolves silently in oldconfig but syncconfig still prompts, take the
  resolved value from the build tree `.config`.
- Persist results immediately into the owning `config-<new>` / 4/4 commit,
  de-duplicate to one line per `CONFIG_<symbol>`, never overwrite an existing
  setting, and finish before creating or updating readme counts.
- Helpers sweeping multiple subtargets must read already-edited working-tree
  configs, not only `git show <branch>:path`.

## History rewrites and rebases

- Run `history.py save <file>` immediately before any history rewrite. It
  snapshots the base, every branch tip, and full commit-subject lists; bare tip
  SHAs cannot reveal a lost interior commit.
- After the rewrite run
  `history.py verify --base <ref> --saved <file> [--exceptions name=count]`.
  `lost-subjects`/`branch-deleted` means a commit or branch disappeared; resolve
  before proceeding. Caveat: replacing the snapshot's base commit makes old/new
  base subjects appear lost/new even when no target commit was dropped; re-save
  after the base change or compare each target's own subjects.
- Derive a branch's old base from its 1/4 commit parent; never assume a SHA from
  earlier in the session. Wrong-base rebases can replay unrelated upstream
  commits and conflict in target files.
- When `generic` moves, every target branch must eventually inherit the new
  generic tree. Batch generic work (tooling/docs/generic patches) by amending the
  owning generic commit; branches may be temporarily stale until reparent.
  Before resuming target work, run `history.py reparent --onto <new-generic>` on
  the generic checkout. It rebuilds each commit as `<new-generic>` tree + the
  branch's `target/linux/<t>/` subtree, carries readme/seed files at the readme
  commit and above, refreshes committer dates (rebase semantics) unless
  `--preserve-dates`, and refuses branches with ANY out-of-payload difference
  (other than readmes/seeds and documented allowances) instead of silently
  dropping it.
- Never hand-roll chain-rebuild scripts (inline Python, `commit-tree` loops):
  tree-preserving reparents across content-changing bases silently revert base
  changes, and wrong iteration order reverses the chain. Use `history.py
  fold-patches` to amend worktree files into their owning commit and
  `history.py reparent` to move branches onto a new base. `fold-patches` runs on
  the branch it modifies and verifies shape before moving the ref; `reparent`
  runs on `--onto` and rewrites the other branches' refs.
- After a batch reparent, verify `audit.py --base generic` tree purity, every
  branch's 1/4 parent equals the generic tip, and old-to-new tip diffs contain
  only intended changes. If a wrong-base rewrite happened, restore saved heads
  and redo.
- Every rewrite check: `git log`, `git status`, commit count/subjects, 1/4
  parents, no `scripts`/`AGENTS.md`/`KERNEL-*.md` diff against generic on target
  branches, readme/seed file list, and placement (2/4 deletions only; 3/4 adds
  or modifies; no delete-then-add).

## Upstream alignment (rebase + carry)

A plain reparent *discards* upstream target changes because it overwrites each
branch's `target/linux/<t>/` subtree with the old payload. Use `align_engine.py`
to plan and carry changes, or `align_upstream.py` for the full routine.

1. Plan: `align_engine.py --fetch` (or `--ref <sha> --base <old-generic>` for
   a past delta). Review behind/ahead, path overlap with our generic commits,
   new targets, and per-path classifications; use `upstream_diff.py` for
   generic-series/config risk.
2. Save `history.py save` snapshot and a `refs/backup/generic-pre-upstream-*`
   ref. Derive the merge-base with `git merge-base generic <upstream>`; never
   rebase from an assumed SHA.
3. Rebase `generic` onto the upstream tip (stop on conflict), then
   `history.py reparent --onto generic`; confirm 1/4 parents and audit.
4. Carry per target by classification:
   - `inherit`: package/* and `target/linux/generic/*` arrive with the rebase.
   - `mirror`/`mirror-delete`: sync unversioned and `*-<old>` tree content from
     the new base into 1/4 (or delete a renamed source).
   - `copy`/`candidate`: the shadow pre-image equals the old `<old>` blob (or
     has no shadow yet): copy the new `<old>` content into 3/4, then
     replay/regen and compile. `obsolete` means a candidate already present in
     pristine `<new>`: 1/4 copy + 2/4 delete.
   - `delete`: upstream dropped the `<old>` patch: remove its shadow in 2/4.
   - `restore`: shadow exists in 1/4 but was deleted in 2/4 locally: restore
     1/4 content in 2/4, then apply upstream content in 3/4.
   - `keep`/`aligned`: preserve the shadow (hunk-offset-only upstream delta) or
     accept already-equal content.
   - `manual`: divergent shadows, versioned overrides of unversioned files,
     config shadows, or upstream deletions. Port by hand; the script prints
     them and never invents the port. Such cases are driver/API changes or
     configuration shadows; verify against the `<new>` source before porting.
5. Config: any `config-<old>`/`config-<new>` carry needs a Kconfig sweep; add
   only `(NEW)` symbols that survive `config-filter` and update readme counts.
6. Compile affected branches with seeds whose configs build the changed drivers;
   `--stalest` is only a baseline. DTS-only changes need no kernel compile
   unless DTB/image builds are requested, though `align_upstream.py` runs its
   default compile tests unless given `--no-compile`. On failure fix via
   `regen_patch.py --edit` or a sweep; never hand-edit hunks and dedupe any
   lines a fuzzed apply inserted twice.
7. Update readme tested rows/patch lists/config counts, fold into the readme
   commit, and verify tip-tree equivalence (mirrors match new base blob-for-blob;
   copies/candidates match upstream shadow; manual items should reclassify as
   aligned after porting). Run audit, confirm 1/4 parents, save a fresh snapshot.

`align_engine.py --execute` automates stages 2–4 for mechanical classes and then
runs the replay/regen loop, readme regeneration, verify-carry and audit; it stops
at the first failure and refuses a dirty worktree. `MANUAL` items remain for
stage 4. Shadows are matched by exact name, normalised name, or an upstream
rename's old name (old name deleted in 2/4, new added in 3/4). Explicit
`--compile "target subtarget seed"` specs run compile tests; `--no-regen` /
`--no-readme` skip those stages.

## Recovering from an align_upstream.py stop

`align_upstream.py` records execution failures (a non-zero result from
`align_engine.py --execute`) and compile-test failures in
`.git/align-upstream-<new>.pending.json`; later runs return that code instead of
success until `--retry`. Precondition failures (wrong branch, dirty worktree,
disk/lock) and fetch/plan failures exit 9 without changing state or writing a
marker. `align_engine.py --execute` rebases `generic` and applies mechanical
carries before returning 8 (manual items) or another failure, so the tree is
left advanced, not rolled back. Do not delete the marker by hand; resolve the
issue and clear it with `align_upstream.py --retry --no-fetch` only after the
fix is committed and verified.

### Exit 9: precondition, lock or fetch/plan failure

No repository state is changed and no pending marker is written. Fix the
reported precondition (branch, worktree, disk, lock) and rerun; transient
DNS/network fetch failures are retried automatically (`--fetch-retries`,
`--fetch-delay`), so rerun later if all retries failed.

### Exit 8: manual items

1. Get the manual list from the failed run (or `align_upstream.py --dry-run
   --no-fetch`; the marker reports the pending failure). A stale accepted-manual
   entry remains listed in `KERNEL-<new>.md` until you update or remove it.
2. For each manual shadow run `align_engine.py --ref openwrt/main --base
   refs/backup/generic-pre-upstream-align --merge-shadow <path>`. It writes a
   3-way merge to `/tmp/opencode/merge-<name>` (base = old `<old>`, ours =
   current `<new>` shadow, theirs = new `<old>`) and reports conflicts. Resolve by intent
   against the `<new>` kernel APIs, keeping useful adaptations and adopting
   superseded upstream features. Prior migration work is a useful reference
   for the same port, but never copy across series without re-anchoring and
   compile-testing.
3. Respect the placement invariant (no delete-then-add; repair with the
   two-fold `--owner 1` then `--owner 2` idiom in Commit shape).
4. Fold edits into the owning commit with `history.py fold-patches <target>
   <files>` (3/4 patches/files, 2/4 deletions, readme commit readmes). Run
   replay/regen until zero fuzz/offset/failed: `replay.py --version <new>
   --targets <target> --classify` and `regen_patch.py <patch> --version <new>
   --target <target>` (never hand-edit hunks; use `--edit` for source fixes).
5. Regenerate target prerequisites with `readme_prereqs.py <target> --version
   <new> --write` and fold the readme. Update `KERNEL-<new>.md` accepted-manual
   rationale/status log; accepted entries are one-line backticked path bullets
   under `## Upstream alignment: accepted manual items` (`- \`<path>\``). If
   generic docs/helpers changed, fold them into the generic helpers commit and
   reparent targets.
6. Verify: replay 0/0/0, `audit.py --base generic --version <new> --old-version
   <old> --exceptions qualcommbe=6`, and `selftest.py` after any helper change.
7. Compile-test affected targets with seeds that build the changed drivers; do
   not rely on one `--stalest` seed when subtargets compile disjoint driver
   groups. Use `compile_test.py --version <new> --record "target subtarget
   seed"`; update readme rows/headings as passes record. On failure see below.
8. Clear the pending marker with `align_upstream.py --retry --no-fetch`. If
   `behind` is 0 and the marker had no compile plan it reports already aligned;
   confirm with `align_upstream.py --no-fetch` exit 0 and append compile results
   to `KERNEL-<new>.md`.

### Exit 3/4/5/6/7: compile or verification failure

- Inspect `/tmp/opencode/ct-logs/<target>_<subtarget>-compile.log` (and
  `-prepare.log`); if it shows only the OpenWrt top-level failure, reproduce
  with `make -j8 V=s target/linux/compile` after generating the seed's
  `.config`, or inspect the build tree before it is cleaned.
- Fix patch/config/source in the owning commit: source edits plus
  `regen_patch.py --edit` for patches (never hand-edit hunks), config fixes in
  4/4; then replay 0/0/0 and audit.
- Re-run the failed stage with `align_upstream.py --retry --no-fetch` (retries
  recorded compile specs); for exits 4/5/6/7 re-run the verifier and clear the
  marker only after the fix is committed and verified.

## readme.<target>.md

Create/update per-target build notes once the migration commits are in place
(including any amendments). Use an existing migrated readme as the template.

- Modify only **Kernel and target prerequisites** to reflect actual changes:
  `KERNEL_TESTING_PATCHVER`, backports removed, patches refreshed/added,
  new config defaults, target-specific `Kernel/Prepare` tweaks.
- At the top list every compile-tested subtarget with the exact seed:
  `knowngood.config`, `knowngood2.config`, etc. Save that seed in the branch
  and link it from the readme.
- Whenever a compile test passes, record it at once in the readme:
  `compile_test.py --record` updates per-row `(Linux x.y.z)`/device
  annotations and plain rows, drops `iteration`, and folds the readme commit.
  If the row was under a `Not compile-tested on <new> yet` heading or note,
  change that heading/note to compile-tested wording. A pass reported only in
  chat or the `/tmp` manifest gets repeated needlessly; the readme is the
  persistent record.
- A seed must select an actual device: `CONFIG_TARGET_<board>=y`,
  `CONFIG_TARGET_<board>_<subtarget>=y`, and
  `CONFIG_TARGET_<board>_<subtarget>_DEVICE_<device>=y`. After
  `scripts/diffconfig.sh`, assert the DEVICE line is present. Targets with no
  devices (e.g. UML) are the exception.
- Never drop existing seeds while rewriting a branch's readme. Restore the
  full seed inventory from the old branch or backup refs if the working branch
  is missing some, keep numbering contiguous (no skipped `knowngood5.config`),
  and list every seed once with its tested point version.
- Every seed carries the full selection set: `CONFIG_TARGET_<board>=y`,
  subtarget/device lines, then `CONFIG_DEVEL=y`, `CONFIG_CCACHE=y`,
  `CONFIG_TESTING_KERNEL=y`, and `CONFIG_LINUX_<new_major>_<new_minor>=y`.
  Verify with `make defconfig` that the DEVICE line and all four options survive.
- Regenerate prerequisite bullets from final commit diffs after any late
  patch/config change.
- Keep **Feed packages that need patches** and **Materialising the feed
  patches** essentially unchanged, but verify the target name actually matches;
  copied templates have retained another target's name.
- Audit readmes structurally as well as via `audit.py`: every readme ends with
  a newline, the tested-subtarget list is labelled with the kernel version it
  was tested against, and stale template text is corrected.

## Verification

- Ladder: dry-run < real apply < config sweep < compiles < runs once <
  re-entry/error paths. Never present a lower rung as a higher one.
- Zero-offset replay is not a compile; full image builds are the user's job.
  Bounded `compile_test.py` runs are authorized via `align_upstream.py` or an
  explicit compile-test request.
- A device-selected compile proves only the drivers enabled by that seed.
  `--stalest` is a baseline convenience, not coverage proof: add seeds for
  disjoint subtarget/driver groups or 32/64-bit differences, and state which
  groups were built. Do not compile all subtargets unless changes or request
  warrant it.
- A chain is not done while fixes live only in the worktree: amend the owning
  commit and re-run replay/prepare/sweep from committed refs.
- Numeric-only internal changes (e.g. DSA tag renumbering) need replay plus
  targeted compiles of affected/enabling targets, not a new oldconfig sweep.
- Replay series sequentially and compare final patches after all refreshes;
  refreshing predecessors can break later patches.
- Audit shape, placement, readme/counts/lists, seed coverage, and equivalence
  drift; `audit.py` prints `issues N` and exits 0, so treat `issues > 0` as
  blocking. Verify 1/4 parents separately (`<branch>~4^` equals the generic tip;
  `qualcommbe~5^`).
- Label handover confidence: proven (named test), inferred (named evidence),
  untested; an untested item never reads as done. Trust facts already in
  `KERNEL-<new>.md` before re-deriving them.

## Kernel migration toolkit

Helpers live in `scripts/kernel-migration/`; run from the repo root. Scratch
state defaults to `/tmp/opencode/kernel-migration/`. Use `--help` on any tool
for the full option list.

- `history.py save <file> [--base <ref>]` snapshots base, tips, and full
  commit-subject lists; `verify --base <ref> --saved <file> [--exceptions
  name=count]` checks shape and subjects (replaced base commits appear as
  lost/new; see History rewrites).
- `history.py reparent --onto <ref>` rebuilds every target as `<ref>` tree +
  payload subtree, preserving author metadata (committer dates refreshed unless
  `--preserve-dates`). Run on `<ref>`; verifies 1/4 parents and purity.
- `history.py fold-patches <branch> <file>...` folds worktree files into their
  owning commit (3/4 patches and `files*/`, including unversioned `files/`; 4/4
  config/Makefile/generic build files; 1/4 other target tree state such as
  DTS/image/base-files; readme commit readme/seeds; generic helpers otherwise).
  Must be run on `<branch>`. Absent-from-worktree paths fold as deletions
  (natural owner, or `--owner` override); shape is verified before the ref
  moves. Repair delete-then-add with `--owner 1` then `--owner 2`.
- `replay.py --version <ver> [--generic-only] [--targets <t> ...] [--classify
  [--snapshots <dir>]]`: replay a series on a fresh extracted tree; reports
  offset/fuzz/FAILED. `--classify` skips and records whole failing patches and
  can snapshot pre-patch files for re-anchoring. Do not hand-roll skip loops
  with `patch -f`.
- `refresh.py [--generic] [--targets <t> ...] --version <ver>`: re-anchor a
  series on the current pristine base and stage refreshed patches.
- `rederive.py <target> [--carry]` rebuilds a target chain on `generic` from
  the current `<old>` tree (backup `refs/backup/<target>.old`); `--carry`
  delegates to `carryover.py`, which carries unchanged old 2/4 deletions and
  3/4 re-anchors and reports changed-upstream patches for classification.
- `rederive_from_ref.py [--targets <t> ...] [--apply]` rebuilds all target
  chains from the previous-series reference branches with versioned dirs
  renamed; backups old tips, is idempotent, and does not re-derive patch content
  or pick up upstream target changes.
- `drift_scan.py [--targets <t> ...] [--apply] [--verbose]` classifies 1/4
  versioned-copy drift; `--apply` syncs mechanical cases into 1/4, leaving
  `stale-modified` for review.
- `compile_test.py <target> <subtarget> [seed]` / `--stalest <target> ...`:
  device-seeded defconfig/prepare/compile with DEVICE/selection assertions,
  stub-toolchain build and cleanup, bounded timeouts, per-subtarget build
  cleanup, and branch restore. `--record` updates the readme row (both formats)
  and folds the readme commit; `--version` selects the series. Non-zero exit on
  any failure; logs in `/tmp/opencode/ct-logs/`, manifest in
  `/tmp/opencode/compile-results-<version>.txt`. Do not run with uncommitted
  worktree edits.
- `upstream_diff.py [--ref <upstream>] [--base generic] --version <ver>`:
  assess upstream drift and rebase risk (generic-series/config churn, target
  payload churn, patch-name collisions, new targets).
- `align_engine.py [--fetch] [--fetch-retries N] [--fetch-delay SEC]
  [--ref <upstream>] [--base <ref>] [--old <old>] [--new <new>] [--json]
  [--execute] [--verify-carry] [--snapshot <file>] [--compile "target subtarget
  seed"]... [--no-regen] [--no-readme] [--merge-shadow <path>]`: plans and
  carries upstream alignment (see Upstream alignment for classifications).
  `--execute` snapshots, rebases, reparents, mechanically carries,
  regens/readmes, verifies carry equivalence, audits, and optionally runs
  explicit compile specs; returns 8 on manual items. `--merge-shadow` writes a
  3-way merge to `/tmp/opencode/merge-<name>`; `--verify-carry` rechecks
  tip-tree equivalence without changes.
- `align_upstream.py [--ref <upstream>] [--base <ref>] [--no-fetch]
  [--fetch-retries N] [--fetch-delay SEC] [--dry-run]
  [--compile-mode {stalest,none}] [--no-compile]
  [--compile "target subtarget seed"]... [--version <ver>]
  [--snapshot <file>] [--retry]`: one-command alignment. Requires a clean
  worktree on `generic` and takes a per-repo lock; fetches with retry, runs
  `align_engine.py --execute`, then compile-tests affected targets with
  `compile_test.py --stalest --record` (override with `--compile` or
  `--no-compile`). Execution/compile failures persist in
  `.git/align-upstream-<version>.pending.json` until `--retry`; precondition/
  fetch/plan failures exit 9 without a marker. Never invents manual ports.
- `selftest.py` runs `tests/test_tooling.py` (temp-git-repo regression tests:
  accepted-manual staleness, verify-carry, audit equivalence, history owner
  regexes, compile-test recording, fetch retry) plus `check_tooling.py`, which
  rejects wrong-series literals and unintended helper drift (dual-series
  `rederive_from_ref.py` is exempt; editor backups are ignored).
- `kconfig_sweep.py <target> <subtarget> --version <ver>`: non-compiling
  `(NEW)` prompt sweep writing resolved symbols to the owning config; `--dry-run`
  inspects, `--keep` retains scratch, ARCH mirrors `include/kernel.mk`. See
  Kconfig sweep for rules.
- `readme_prereqs.py <target> ... --version <ver> --write` regenerates
  prerequisite bullets from final commit diffs.
- `audit.py --base <ref> [--version <ver>] [--old-version <old] [--exceptions
  name=count] [--json]` checks branch shape, patch placement (including
  delete-then-add), readme/seed placement, readme structure/counts, seed
  coverage, and upstream equivalence drift. It prints `issues N` and exits 0
  even with issues; treat `issues > 0` as failure.
- `regen_patch.py <patch-name> --version <ver> [--target <target>] [--edit
  script]` regenerates one patch from its exact preceding-patch base (including
  target files/ files); edit source in scratch via `--edit`, never hand-edit
  hunks, and regenerate dependent patches in series order when constants change.
- `seed.py <branch> <seed> --write [--device ...]` compacts a seed with
  `scripts/diffconfig.sh` and asserts a DEVICE line; does not commit.

## Environment facts

- Single-TU compile is the cheapest rung for interface/Kconfig breakage: get the
  command line from `make -n <object>`, then swap in your file and a different
  `-o`. Hand-rolled `-fsyntax-only` is unreliable.
- Toolchains do not predefine `__GLIBC__`; guard aarch64-only code with
  `__aarch64__`.
- `bin/`, `build_dir/`, `staging_dir/` can be stale; clean before concluding
  anything about the code.
- Helpers that create ~1.8G scratch trees (`replay.py`, `refresh.py`,
  `regen_patch.py`, `kconfig_sweep.py`) call `common.disk_guard()` and remove
  their workdir on exit unless `--keep` is given.
