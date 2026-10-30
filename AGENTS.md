# Agent working notes — OpenWrt kernel migration

This is a reusable playbook for moving OpenWrt targets from an old LTS kernel
(`<old>`) to a newer one (`<new>`). The current 7.4 migration lives on `generic` in this tree;
use the completed 7.3 migration in `~/openwrt73` as a reference
implementation, not as a fixed set of SHAs.

Local `generic` is the authoritative baseline. `x86` is the base target and must
carry x86-specific changes; generic must not carry base-target-only files.
Plan, status, and known-broken packages live in `KERNEL-<new>.md`; the current
example is `KERNEL-7.4.md`.

Local overrides: this file wins over the agent's generic defaults on conflict.

## Working method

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
- Scratch work goes in `/tmp/opencode` (pre-approved). `/tmp` is a 7.9G tmpfs
  and a full kernel tree is ~1.8G: check `df -h / /tmp` before each heavy step,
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
- Do not start compile builds unless explicitly asked. Non-compiling audits
  and `make kernel_oldconfig` are allowed when needed for verification.

## Reusable workflow: generic first, then targets

For a future kernel or newer upstream:

1. Update `generic` first: copy generic patches/config, classify and delete
   obsolete backports, refresh/regenerate remaining patches, then update
   kernel version, build system, and generic config.
2. Rebase/rebuild each target from the updated `generic`, using its existing
   branch as advisory content where the `<old>` patch is unchanged upstream.
3. Re-run audits (patch placement, readmes, seeds) after each history rewrite.
4. Compile only when requested.

`generic` may be edited incrementally (patches, config, scripts, docs) without
touching targets. But the moment target work resumes, reparent all targets onto
the current `generic` tip first; otherwise they keep the old base and miss
those fixes.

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

Pristine Linux 7.4 defines DSA tag values 0–36. OpenWrt-added tags must use a
reserved high range to survive future 6.18 backports: generic 60–62
(`MXL862_8021Q`, `YT922X`, `YT922X_4B`) and target-only patches 63+
(`RTL_OTTO`, `OOB`, `QCA_ETYPE`, later imports). Imported 6.18 patches use their
own lower numbering; renumber their `*_VALUE` defines on import rather than
copying numbers verbatim. Duplicate enum values are legal C but cause DSA
protocol collisions and duplicate `case` labels.

The values are kernel-internal and config symbols do not change. Numeric-only
renumbering needs a clean replay plus targeted compiles, not a full oldconfig
sweep. Regenerate every affected patch from its exact preceding-patch base in
series order: later patches carry earlier values as context.

### Obsolete-patch detection

Do not rely on version prefixes alone. A patch is obsolete only if its unique
change is present in pristine `<new>`. Useful signals:

- reverse-application (`patch -R --dry-run`) succeeds on pristine `<new>`;
- all added code lines are already present in the affected source file;
- version-prefixed backports `< v<new>` whose subject/sha landed upstream.

A failed hunk is not proof of obsolescence: the new kernel may have moved the
surrounding nodes/helpers. Rebase unless the unique change exists upstream.

## Rebuilding generic

Use the current `generic` branch and `KERNEL-<new>.md` as advisory, but
re-derive content from pristine `<new>` and the actual upstream diff.

The four commits should be:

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
pristine `<new>`. `bcm53xx` is the primary reference for branch shape, not an
immutable commit; if unusual, inspect other migrated branches. A finished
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
`git for-each-ref --format='%(refname:short)' refs/heads/`; every non-`generic`
target except the base target needs a branch.

## Re-deriving a target from upstream drift

An existing target branch is a frozen snapshot of `patches-<old>` /
`files-<old>` / `config-<old>` from migration time. Two kinds of drift
accumulate:

- kernel-side drift: `<new>` point releases shift patch context. Fix with
  `refresh.py` / `regen_patch.py` (routine).
- upstream-side drift: upstream rewrites, adds, or deletes `<old>` patches or
  refactors `files-<old>`. The frozen `<new>` copy never sees this; measure it
  with `upstream_diff.py` (upstream changes) and `drift_scan.py` (stale 1/4
  versioned copy vs the current `<old>` tree).

Default to incremental refresh. Copy-correcting a stale 1/4 in place
(fold-patches into the existing copy commits) only works while the upstream
changes are disjoint from the target's series; when upstream has reworked the
series itself (renumbered, split, rewritten), incremental correction fails
replay no matter how it is sliced -- the bcm27xx RPi rebase (433/859/408
changes, zero same-name overlap with the stale copy) proved that. Re-derive
instead: new chain, 1/4 verbatim from the current `<old>` tree. It is a
reviewed merge, not a scripted rebuild; do not automate the judgment classes
below.

When re-derivation is warranted:

1. Preserve the old branch (`<target>.old` or a backup ref). Do not delete it
   until the new branch passes the full verification ladder.
2. Build a new `<target>` chain on the current `generic` tip. 1/4 copies
   today's `patches-<old>` -> `patches-<new>`, `config-<old>` -> `config-<new>`,
   `files-<old>` -> `files-<new>`. Copy, never rename/move; preserve file modes.
   The `<old>` trees are base content: they must mirror the current base
   exactly (inherited, never edited or frozen at a stale snapshot) — the
   branch's only payload is the `<new>` dirs.
3. Carry prior work before re-classifying. The old branch's 2/4 deletions and
   3/4 modifications are reviewed work. For each old 2/4 deletion whose 6.18
   patch content is unchanged since the old 1/4, delete the same name in the
   new 2/4; for each old 3/4 modification whose old 1/4 content equals the
   current 6.18 content, adopt the old 3/4 patch content into the new 3/4.
   Only patches that are new upstream or whose 6.18 content changed upstream
   (old 1/4 != current 6.18) need a replay classify + re-anchor pass
   (`replay.py --classify --snapshots`). bcm27xx had zero same-name overlap
   and needed full classification; small-drift targets (apm821xx, ath79,
   gemini, ipq40xx, siflower, bcm53xx, lantiq, mediatek, microchipsw,
   mpc85xx) carried most prior work this way.
   Then dry-run the classification matrix against `<target>.old`'s final
   series before constructing commits (mechanical classes may be scripted;
   judgment entries become a bounded review list):
   - in old and new, identical -> inherited;
   - in both, different -> 3/4 modification: adopt the authoritative (newer)
     text and re-anchor on the exact `<new>` base with `regen_patch.py`. Keep
     compile-tested forward-ports and `<new>` API adaptations unless upstream
     has superseded their unique change (see Obsolete-patch detection);
   - old-only: check provenance in old 1/4 (copied) vs 3/4 (ours). A copied
     patch upstream has since deleted is a 2/4 deletion; one added in 3/4 is
     our patch - keep it and re-verify;
   - new-only: upstream addition -> evaluate and adopt in 3/4.
   Do not blanket-delete forward-port patches merely because pristine `<new>`
   lacks their base, and do not overwrite newer `<old>` `files-<new>` with
   older backup copies: apply only the `<new>` API adaptations the 3/4 patch
   actually needs.
4. 4/4: copy the old branch's Makefile change (`KERNEL_TESTING_PATCHVER:=<new>`)
   and run a fresh device-seeded Kconfig sweep against the final 3/4 patch set,
   merging from the 1/4 baseline configs (not configs already edited by 4/4).
   Do not carry old config files wholesale or reuse sweep results from an
   earlier patch set: Kconfig visibility can change when target patches change
   (e.g. realtek 300-01 moves `SYS_SUPPORTS_MULTITHREADING` per platform).
5. Readme/seed commit: restore the old readme and ALL knowngood seeds, checking
   the inventory against backup refs if the old branch is incomplete (do not
   assume it still has them). Update tested rows with point versions;
   regenerate the prereq bullets from final diffs; keep numbering contiguous.
6. Verification ladder - all blocking before declaring done or deleting the old
   branch: strict replay (`-F0`, zero offset/fuzz/failed) on the committed
   chain; `make target/linux/prepare` per subtarget with the final branch;
   Kconfig sweep on final 3/4 + baseline configs; device-seeded compile tests
   (see Verification for coverage); `audit.py --base generic`; readme/seed
   checks. Never commit a chain while the real fix lives in uncommitted
   working-tree files; amend the owning commit and re-verify from the refs.
7. Converge: rerun `upstream_diff.py`; the target's versioned-patch divergence
   should shrink toward zero.

Any tool bug found during a run is fixed in the helpers commit on `generic`,
not worked around silently in the working tree.

## Commit shape is fixed

Never append a commit for follow-up work. The shape is part of the contract:
generic is the four migration commits, then the feed-fix commit if present,
then one helpers commit (`provide AGENTS.md, KERNEL-<new>.md, and helper
scripts to assist LLMs`); a target is its four migration commits plus the
implementation-readme commit (plus `qualcommbe`'s one non-migration commit,
which carries a mac80211 ath12k patch under
`package/kernel/mac80211/patches/ath12k/` — the one documented
extra-payload allowance, listed in `audit.py EXTRA_PAYLOAD_PREFIXES`).

Amend the commit that owns the change: a patch fix into 3/4 (a late deletion
into 2/4), a config fix into 4/4, a readme/seed edit into the
implementation-readme commit, and a helper-script, `AGENTS.md`, or
`KERNEL-<new>.md` edit into the helpers commit. Squash, never stack; the
commit count and subjects must be unchanged after the edit.

## Kconfig sweep

NEVER discover new symbols by compiling: non-interactive `syncconfig` stops at
the first `(NEW)` prompt. Use one non-compiling `make kernel_oldconfig` pass
per target/subtarget with a device-selected seed.

- Treat the sweep as candidate discovery, not final authority: after any generic
  or target patch change, a compile can still reveal a `(NEW)` prompt missed by
  the merged-config pass. Add that symbol to the owning config in 4/4 and
  regenerate the readme.
- Sweep after ANY 1/4 content change, not just full re-derivations: a target
  whose 1/4 was copy-corrected or drift-fixed (ramips, mvebu, qualcommbe,
  starfive, realtek, octeon, ipq806x, imx, exynos) needs its own sweep too —
  ipq806x compiled without one and stopped on a missed `NFS_V4_0` prompt.
- Sweep the final 3/4 patch set against the 1/4 baseline configs (not configs
  already edited by 4/4), and never reuse sweep results from an earlier patch
  set: target patches can change symbol visibility (e.g. realtek 300-01 moves
  `SYS_SUPPORTS_MULTITHREADING` per platform, making the rtl838x SMP prompts
  disappear). Check a prompted symbol against the final Kconfig dependencies
  before accepting it.
- Persist sweep results after each target and immediately apply them into the
  owning `config-<new>` / 4/4 commit. Do not leave new symbols only in `/tmp`
  scratch results; rerun or patch the owning branch before moving on.
- Do not copy a full prepared build tree into `/tmp`; run oldconfig in place
  with a separate `KCONFIG_CONFIG`, then clean the whole per-subtarget build
  directory. Guard both `/` and `/tmp` before each subtarget.
- Merge the same inputs OpenWrt uses with `scripts/kconfig.pl`, including the
  filtered `.config` from `make defconfig` when symbols are only visible under
  `CONFIG_TESTING_KERNEL` or the selected target.
- Get ARCH from target/subtarget Makefiles; map OpenWrt names to kernel ARCH
  names (e.g. aarch64→arm64, mipsel→mips, riscv64→riscv, x86_64→x86).
- In a scratch kernel tree made with `cp -a`, run:
  `yes '' | make -s -C <scratch> ARCH=<arch> KCONFIG_CONFIG=<merged> oldconfig`.
- Add only symbols that appeared as `(NEW)` and survived
  `target/linux/generic/config-filter`. Include digit-prefixed symbols and
  choice prompts (`[0-9A-Z]`). Do not add every symbol resolved in a full
  generated kernel config; that creates huge, unnecessary config deltas.
- If a choice resolves silently in oldconfig but syncconfig still prompts,
  take the resolved value from the build tree `.config`.
- Helpers sweeping multiple subtargets must read already-edited working-tree
  configs, not only `git show <branch>:path`.
- De-duplicate `config-<new>`: exactly one line per `CONFIG_<symbol>`.
- When adding a family of defaults, never overwrite a symbol already set.
- Finish the sweep before creating the readme; regenerate readme counts from
  final diffs if config changes later.

## History rewrites and rebases

- Run `history.py save <file>` immediately before any history rewrite. It
  snapshots the base and every branch's tip plus its full commit-subject list;
  bare tip SHAs cannot reveal a lost interior commit (a lost readme commit once
  survived a tip-only snapshot because the branch count looked plausible).
- After the rewrite, run
  `history.py verify --base <ref> --saved <file> [--exceptions name=count]`.
  `lost-subjects`/`branch-deleted` means a commit or branch disappeared; resolve
  it before proceeding. Caveat: replacing the snapshot's base commit (squashing
  or amending `generic`) makes the old and new base commits show up as
  lost/new subjects even when no target commit was dropped. Re-save after the
  base change, or compare the target's own commit subjects, before treating it
  as a loss.
- Derive a branch's old base from its 1/4 commit parent; do not assume a SHA
  from earlier in the session. Wrong-base rebases can silently replay unrelated
  upstream commits and conflict in target files.
- When `generic` moves, every target branch must eventually inherit the new
  generic tree; never keep the targets' old trees across a content change.
  Batch this: while working on `generic` (tooling, docs, generic patches),
  amend the owning generic commit and keep going — do not reparent targets
  after every edit. Branches will be temporarily stale relative to generic
  (audit tree-purity flags scripts/AGENTS.md changes) until the batch.
  Before resuming target work, reparent all targets once onto the current
  generic tip with `history.py reparent --onto <new-generic>`. It rebuilds
  each commit as <new-generic> tree + the branch's `target/linux/<t>/`
  subtree, carries readme/seed files at the readme commit and above, and
  preserves author metadata while refreshing committer dates (rebase
  semantics) so branch commits sort above the base tip in date-ordered
  listings; `--preserve-dates` opts out. Its purity gate refuses branches
  carrying ANY change outside their payload (readme/seed roots and
  `audit.py EXTRA_PAYLOAD_PREFIXES` allowances excepted) — an earlier
  version ignored "paths the new base also dropped", which is how
  qualcommbe's ath12k mac80211 patch was silently lost for weeks; every
  out-of-payload branch change now blocks the rebuild.
- Never hand-roll chain-rebuild scripts (inline Python, `commit-tree` loops).
  A tree-preserving reparent across a content-changing base silently reverts
  the base change in every branch while all shape checks still pass, and
  newest-first iteration silently reverses the chain (both happened during the
  netfilter 707 port and had to be unwound by hand). Use the supported tools:
  `history.py fold-patches` to amend worktree files into their owning commit,
  `history.py reparent` to move branches onto a new base. `fold-patches` must
  be run on the branch it modifies (it syncs the worktree with `reset
  --mixed`); `reparent` must be run on `--onto` (it rewrites the other
  branches' refs). Both refuse to run from the wrong checkout, and
  `fold-patches` verifies chain shape BEFORE moving the ref, so a failed
  check leaves the branch untouched.
- Verify after the batch reparent with `audit.py --base generic`, whose
  tree-purity check requires each branch to differ from the generic tip ONLY
  in `target/linux/<t>/`, `readme.<t>.md` and its `knowngood*` seeds; confirm
  every branch's 1/4 parent is the current generic tip and that old-to-new
  tip diffs are exactly the intended generic changes.
- If a wrong-base rewrite happened, restore from saved heads and redo.
- Verify after every rewrite: `git log`, `git status`, commit count and
  subjects, that each branch's first commit parents the generic tip, that
  `git diff --name-only generic..<branch> -- scripts AGENTS.md KERNEL-*.md` is
  empty, the readme/seed file list, and placement (2/4 deletions, 3/4
  additions/modifications).

## Upstream alignment (rebase + carry)

Repeating this by hand is error-prone: a plain reparent *discards* upstream
target changes because it overwrites each branch's `target/linux/<t>/`
subtree with the old payload. Use `upstream_align.py` to plan first, then
execute the mechanical stages:

1. Plan: `upstream_align.py --fetch` (or `--ref <sha> --base <old-generic>`
   to replay a past delta). Check behind/ahead counts, path overlap with our
   generic commits, new targets, and the per-path classification. Use
   `upstream_diff.py` alongside it for the generic-series/config risk view.
2. Save: `history.py save` snapshot + a `refs/backup/generic-pre-upstream-*`
   ref. Never rebase from an assumed SHA: derive the merge-base with
   `git merge-base generic <upstream>`.
3. Rebase `generic` onto the upstream tip (stop on any conflict), then
   `history.py reparent --onto generic`. Confirm every 1/4 parent and run
   `audit.py --base generic`.
4. Carry per target, by classification:
   - `inherit`: package/* and `target/linux/generic/*` arrive with the
     rebase (generic 6.18 series/config does not apply to a 7.4 build).
   - `mirror`: sync unversioned and `*-6.18` content from the new base into
     the branch's (1/4) (`fold-patches --owner 0`).
   - `copy`: the 7.4 shadow's pre-image equals the old 6.18 blob, so copying
     the new 6.18 content to `patches-7.4/`/`files-7.4/` (3/4) is safe.
   - `candidate`: new upstream patch/file with no 7.4 counterpart — copy it,
     then replay/regen to zero fuzz before trusting it.
   - `manual`: divergent shadows, `files-7.4` overrides of unversioned
     files, config shadows, upstream deletions. Port by hand; the script
     prints these and never invents the port. Examples that needed manual
     work: realtek `realtek_multiport.c` (7.4 SFP helpers are static, so the
     6.18 custom ops do not carry verbatim), microchipsw fan driver (7.4
     thermal child API, `index.rst`/`Makefile`/`Kconfig` re-anchoring),
     siflower clk (`round_rate` -> `determine_rate`) and the missing
     `CONFIG_RISCV_USER_CFI` (a `(NEW)`-prompt sweep gap).
5. Config: any `config-6.18`/`config-7.4` carry needs a kconfig sweep; add
   only symbols that appeared as `(NEW)` and survive `config-filter`, then
   update the readme config count.
6. Compile only affected branches, with seeds whose configs actually build
   the changed files (not blindly `--stalest`). Skip DTS-only targets
   (e.g. qualcommax) unless a DTB/image build is requested. On failure,
   stop and fix via `regen_patch.py --edit` / sweep — never hand-edit hunks,
   and dedupe any lines a fuzzed apply inserted twice.
7. Update readme tested rows/patch lists/config counts and fold into the
   readme commit. Verify tip-tree equivalence: mirrors must match the new
   base blob-for-blob and copies/candidates must match upstream on the 7.4
   shadow (`upstream_align.py --verify-carry --base <old-generic> --ref
   <upstream>`, or `git diff generic:<path> <branch>:<path>` by hand);
   `manual` items are expected to differ until ported, after which they
   should reclassify as `aligned`. Then audit, 1/4 parents, save a fresh
   snapshot. A matching tip tree plus correct fold ownership (mirrors in
   1/4, 7.4 payload in 3/4/4/4, readme in the readme commit) is the
   incremental equivalent of a re-derive; hashes/intermediate trees will
   still differ, which is fine.

`upstream_align.py --execute` performs stages 2–4 for `mirror`/`copy`/
`candidate` items and prints `MANUAL` items for stage 4; compile tests run
only for explicit `--compile "target subtarget seed"` specs. It refuses a
dirty worktree and stops at the first rebase/fold/audit/compile failure.

## readme.<target>.md

Create/update per-target build notes once the migration commits are in place
(including any amendments). Use `readme.ramips.md` as the template.

- Modify only **Kernel and target prerequisites** to reflect actual changes:
  `KERNEL_TESTING_PATCHVER`, backports removed, patches refreshed/added,
  new config defaults, target-specific `Kernel/Prepare` tweaks.
- At the top list every compile-tested subtarget with the exact seed:
  `knowngood.config`, `knowngood2.config`, etc. Save that seed in the branch
  and link it from the readme.
- Whenever a compile test passes, record it at once in the readme: update
  that subtarget's row to the tested point version (e.g. `(Linux 7.4)`),
  drop any `iteration` qualifier on that row, and adjust the re-test note to
  name the re-tested subtarget/seed. Fold the edit into the
  implementation-readme commit before moving on; a pass reported only in
  chat or the `/tmp` manifest gets repeated needlessly. The readme row is
  the persistent record.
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
  `CONFIG_TESTING_KERNEL=y`, `CONFIG_LINUX_7_4=y`. Verify with
  `make defconfig` that the DEVICE line and all four options survive.
- Regenerate prerequisite bullets from final commit diffs after any late
  patch/config change.
- Keep **Feed packages that need patches** and **Materialising the feed
  patches** essentially unchanged, but verify the target name actually matches;
  copied templates have retained another target's name.
- Audit readmes structurally as well as via `audit.py`: every readme ends with
  a newline, the tested-subtarget list is labelled with the kernel version it
  was tested against, and stale template text is corrected.

## Kernel migration toolkit

Reusable helpers live in `scripts/kernel-migration/`. Run them from the repo
root; they derive the root from `git rev-parse --show-toplevel` and keep scratch
state under `/tmp/opencode/kernel-migration/` by default.

- `history.py save <file> [--base <ref>]`: snapshot base, tips, and every
  branch's full commit-subject list before rewriting. `save` defaults to
  `--base openwrt618`; `verify` defaults to `--base generic`. Use the same
  `--base` for both and re-save after the base commit changes.
  `history.py verify --base <ref> [--saved <file>] [--exceptions name=count]`:
  after a rewrite, check each target's shape (commit count, `(1/4)`–`(4/4)`,
  implementation-readme commit) and, with `--saved`, diff subjects against the
  snapshot. `lost-subjects` usually means a commit was dropped, but a replaced
  base commit also appears as lost/new (see History rewrites and rebases).
- `history.py reparent --onto <ref>`: batch-rebuild every target branch as
  `<ref>` tree + its payload subtree, carrying readme/seeds and preserving
  author metadata; committer dates are refreshed (rebase semantics) so
  branch commits sort above the base tip in date-ordered listings
  (`--preserve-dates` opts out). Run once after generic work is done; verify
  1/4 parents and tree purity afterwards. Must be checked out on `<ref>`.
- `history.py fold-patches <branch> <file>...`: rebuild the branch chain with
  worktree files folded into their owning commit (3/4: patches-7.4,
  files-7.4; 4/4: config-7.4, target Makefile, generic include//config-filter
  /package `.mk`; 1/4: other non-versioned `target/linux/<t>/` files; readme
  commit: readme+seeds; generic helpers: everything else). Must be checked
  out on `<branch>`. A path present in the branch tree but absent from the
  worktree folds as a deletion; missing from both is refused as a typo.
  Verifies chain shape before moving the ref (a failed check leaves the
  branch untouched), and prints how many commit trees changed (0 = no-op).
  Folding `history.py` itself is fine — blobs are hashed from the worktree
  before the chain is rebuilt.
- `replay.py --version <ver> --generic-only`: replay the generic patch series on
  a fresh extracted kernel tree. Add `--targets <target> ...` to replay target
  series too. Reports fuzz/FAILED/offsets; no compile.
  `replay.py --targets <target> --classify [--snapshots <dir>]`: skip-and-
  continue pass for a large re-derivation — a patch failing the zero-fuzz
  dry-run gate is recorded and skipped whole (no partial hunks) so one pass
  yields every failure instead of stopping at the first; `--snapshots` writes
  each failure's positional pre-patch files (`<dir>/<target>/<patch>/` with
  dryrun.log and MISSING.txt) for re-anchoring. Do not hand-roll skip loops
  with `patch -f` — it applies partial hunks and contaminates the reference
  tree.
- `refresh.py [--generic] [--targets <target> ...] --version <ver>`: re-anchor
  a series on the current pristine base and stage refreshed patches; run it
  after generic/patch changes before replay.
- `rederive.py <target> [--carry]`: rebuild a target branch from the current
  6.18 tree (backup ref `refs/backup/<target>.old`, new chain on `generic`,
  1/4 verbatim copy of patches/config/files, empty 2/4 and 3/4 placeholders,
  4/4 Makefile, readme+seeds). `--carry` carries prior reviewed work: old 2/4
  deletions and old 3/4 re-anchors whose 6.18 content is unchanged since the
  old 1/4 (content-identity check); anything new or changed upstream is left
  for `replay.py --classify`.
- `carryover.py <target> [--dry-run]`: carry prior reviewed work from
  `refs/backup/<target>.old` onto a re-derived branch — old 2/4 deletions and
  old 3/4 re-anchors whose 6.18 content is unchanged since the old 1/4
  (content-identity check), folded into the owning commits; changed-upstream
  patches are reported for `replay.py --classify`. `rederive.py --carry`
  delegates to this.
- `rederive_from_ref.py [--targets <t> ...] [--apply]`: rebuild every target
  chain on the current generic tip from the previous kernel version's
  reference branches (`refs/remotes/<ref>/*`, default `l73` for 7.3):
  `(1/4)` = the reference `(1/4)` payload verbatim with the versioned dirs
  renamed (the reference branch is upstream-aligned, so its unversioned tree
  already carries upstream's current target content); `(2/4)` =
  the new-kernel deletion set; `(3/4)` = the existing reviewed new-kernel
  modifications, preserved; `(4/4)` = `config-<new>` + Makefile; plus
  readme+seeds. Targets without a branch are derived entirely from the
  reference. Repairs the starfive/sunxi symlink and the stale realtek
  `files-6.18` subtree. Backs up old tips to
  `refs/backup/<target>.pre-rederive74`; re-runs are idempotent. Does not
  re-derive patch content or pick up upstream target changes — those are
  carried separately (see `upstream_align.py` / `fold-patches`).
- `drift_scan.py [--targets <t> ...] [--apply] [--verbose]`: scan each target
  branch's (1/4) copy against the current generic 6.18 tree and classify
  versioned-copy drift (`stale-clean`/`stale-aligned`/`stale-modified`/
  `stale-new`/`stale-deleted`). `--apply` syncs the mechanical cases into
  (1/4) via `fold-patches --owner 1`; `stale-modified` is left for review and
  config drift prints a kconfig-sweep warning.
- `compile_test.py <target> <subtarget> [seed]` / `--stalest <target> ...`:
  device-seeded compile test; writes the seed, runs `make defconfig`, asserts
  the DEVICE line and selection set, builds a stub toolchain if needed, then
  runs prepare+compile with bounded timeouts. `--stalest` picks the subtarget
  with the lowest tested version from the readme. Results append to
  `--manifest` (skipped on `--dry-run`); the per-subtarget build dir is cleaned
  after each target and the starting branch restored. It switches branches
  internally, so do not run it with uncommitted worktree edits.
- `upstream_diff.py [--ref <upstream>] [--base generic] --version <ver>`:
  assess upstream-side drift and rebase risk (unversioned `files/` churn,
  generic-series/config changes, patch-name collisions, new targets).
- `upstream_align.py [--fetch] [--ref <upstream>] [--base <ref>]
  [--old 6.18] [--new 7.4] [--json] [--verify-carry]`: plan an upstream
  alignment (behind/ahead, overlap, per-path
  inherit/mirror/copy/candidate/manual/aligned classification, readme seeds
  for affected targets). `--execute` snapshots, rebases `generic`,
  reparents, applies mirror/copy/candidate carries via `fold-patches`,
  verifies tip-tree equivalence for the mechanical classes, runs audit, and
  optionally compile-tests explicit `--compile "target subtarget seed"`
  specs. `--verify-carry` re-checks a past alignment's tip-tree equivalence
  (combine with `--base <old-generic> --ref <upstream>`) without rewriting
  anything. Plan-only by default; manual ports and compile fixes are never
  invented.
- `kconfig_sweep.py <target> <subtarget> --version <ver>`: after `make defconfig`
  and `make target/linux/prepare`, collect `(NEW)` prompts via oldconfig,
  apply `config-filter`, and write resolved values to the owning config.
  Use `--dry-run` to inspect without writing.
- `readme_prereqs.py <target> ... --version <ver> --write`: regenerate the
  prereq bullets from final commit diffs without changing other sections.
- `audit.py --base <ref> [--version <ver>] [--old-version <old>]
  [--exceptions name=count] [--json]`: audit branch shape (4 migration
  commits + implementation readme), patch placement, readme/seed file
  placement, readme patch/config counts, seed coverage, and upstream-alignment
  equivalence drift. The equivalence check flags only the unambiguous classes
  (`equivalence-stale-clean`/`-stale-new`/`-stale-deleted` — the branch tip
  still holds the frozen 1/4 blob, lacks a new upstream file, or still holds
  an upstream-deleted file); intentional 7.4 adaptations show up as
  `stale-modified` in `drift_scan.py` and are not audit failures. After any
  generic rebase/reparent, a non-zero equivalence count means a carry was
  missed or botched and must be investigated before compiling.
- `regen_patch.py <patch-name> --version <ver> [--target <target>] [--edit script]`:
  regenerate one generic or target patch from the exact preceding-patch base.
  Use `--target` for `target/linux/<target>/patches-<ver>/`; the base then also
  includes that target's `files/` and `files-<ver>/`. Edit source in a scratch
  tree via `--edit`; never hand-edit hunks. When changing shared numeric
  constants, regenerate dependent patches in series order so their context
  follows the new values.
- `seed.py <branch> <seed> --write [--device ...]`: compact a seed with
  `scripts/diffconfig.sh` and assert a DEVICE line. Does not commit.

## Verification

- Ladder: dry-run < real apply < config sweep < compiles < runs once <
  re-entry/error paths. Never present a lower rung as a higher one.
- A zero-offset replay is NOT a compile. Compiles and runtime tests require
  explicit user instruction.
- For an established baseline, one device-selected compile per target proves
  the kernel tree and patch series build for that seed - it does NOT build
  drivers disabled in that config. Add another device seed where subtargets
  compile disjoint driver groups (e.g. realtek rtl960x leaves the rtl83xx/93xx
  mdio/PCS/otto-DSA drivers unbuilt) or span 32/64-bit. Do not compile all
  subtargets unless new subtarget-specific changes or an explicit request
  warrant it; state which driver groups the seed actually compiled.
- A chain is not done while the real fixes live only in uncommitted
  working-tree files: amend the owning commit and re-run replay/prepare/sweep
  from the committed refs before calling it verified.
- Numeric-only internal changes such as DSA tag renumbering need replay plus
  targeted compiles of affected/enabling targets, not a new oldconfig sweep
  when config symbols are unchanged.
- Replay each patch series sequentially; compare final patch files after all
  refreshes, because refreshing predecessors can break later patches.
- Audit branch shape, placement (including readme/seed placement), readme
  counts/lists, seed coverage, and that every target is based on the generic
  tip after history rewrites.
- Label handover confidence: proven (named test), inferred (named evidence),
  untested. An untested item never reads as done.
- Trust facts already established in `KERNEL-<new>.md` before re-deriving them.

## Environment facts

- Single git repo: OpenWrt tree at `~/openwrt73`.
- Full image builds are the user's job; do not start one unless asked.
- When compilation testing IS requested, `make -j8 target/linux/compile` with
  a minimal device-selected `defconfig` and `CONFIG_TESTING_KERNEL=y` is the
  rung that catches Kconfig, DTS, and kernel API breakage. Clean
  `build_dir/target-*/linux-<target>_*/linux-<new>.*` after each target.
  Use `compile_test.py` (below), not ad-hoc bash: the traps it prevents are a
  `$?` read after an `echo` (always 0, so a failed compile is recorded OK), a
  missing `.config` making toplevel launch interactive menuconfig until the
  timeout kills it, and a "staged" toolchain directory that is only a
  prepare-time stub with an empty `bin/` (ipq806x needed `toolchain/compile`
  for that reason). Pick the stalest subtarget from the readme tested rows
  (`compile_test.py --stalest <target>`) when a single compile per target is
  wanted.
- Single-TU compile is the cheapest rung for interface/Kconfig breakage: get
  the command line from `make -n <object>`, then swap in your file and a
  different `-o`. Hand-rolled `-fsyntax-only` is unreliable.
- Toolchains do not predefine `__GLIBC__`; guard aarch64-only code with
  `__aarch64__`.
- `bin/`, `build_dir/`, `staging_dir/` can be stale; clean before concluding
  anything about the code.
