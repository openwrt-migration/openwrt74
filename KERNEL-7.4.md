# Kernel 7.4 status

The active baseline is `generic`, based on upstream OpenWrt main
(`b1a5dd519a`, rebased on 2026-12-25). The kernel is Linux 7.4; `target/linux/generic/kernel-7.4`
carries the version and hash. It's independent of `kernel-7.3`: no shared
history and no 7.3 files. Nobody knows yet whether 7.3 or 7.4 will be the
2027 LTS, so either branch has to be able to go upstream on its own. Fixes
needed on both get ported to each branch separately.

Don't push until the user has tested it.

Same workflow and sandbox notes as `AGENTS.md`. Before building:
`make defconfig` (`.config` is a diffconfig), then check that
`grep CONFIG_LINUX_7_4=y .config` matches.

## Generic branch

The migration commits are:

1. `generic 7.4 (1/4): copy patches and config from 6.18`
2. `generic 7.4 (2/4): delete outdated backports`
3. `generic 7.4 (3/4): update patches`
4. `generic 7.4 (4/4): fix configuration`

There is also a feed-fixes commit, followed by the helpers commit
(`AGENTS.md`, `KERNEL-7.4.md`, and `scripts/kernel-migration/`). The toolset
was synced from `~/openwrt73` (kernel-7.3) on 2026-12-24 and adapted to 7.4
(script version defaults, owner regexes, `CONFIG_LINUX_7_4`, DSA pristine
range 0–36).

## Target branches

There are 47 target branches (every `target/linux/` target except `generic`),
each with the four migration commits plus the implementation-readme commit;
`qualcommbe` adds one non-migration commit for an ath12k mac80211 patch
(`package/kernel/mac80211/patches/ath12k/`). All 47 are based on the current
`generic` tip and were re-derived on 2026-12-25 from the kernel-7.3 branches
(`refs/remotes/l73/*`, the reference) with `rederive_from_ref.py`:

- `(1/4)` = the 7.3 `(1/4)` payload verbatim with the versioned directories
  renamed (`patches-7.3`→`patches-7.4`, `files-7.3`→`files-7.4`,
  `config-7.3`→`config-7.4`); the reference branch is upstream-aligned, so
  its unversioned tree already carries upstream's current target content.
- `(2/4)` = deletions only: the 7.4 deletion set (a superset of 7.3's — the
  extra patches are obsolete in 7.4 but still needed by 7.3).
- `(3/4)` = modifications only: the reviewed 7.4 re-anchors and modifications.
- `(4/4)` = `config-7.4`, the target `Makefile` (`KERNEL_TESTING_PATCHVER:=7.4`)
  and any other 4/4 file the branch carries.

Two payload defects carried over from the 6.18 snapshots were repaired:
starfive/sunxi `brcmfmac43430a0-sdio.txt` was a regular file instead of a
symlink, and realtek's `(1/4)` carried a stale `files-6.18` subtree.

## Steps

1. `kernel: add define for kernel 7.4` (-rc1 tarball from git.kernel.org/torvalds/t).
2. `scripts/kernel_bump.sh -p generic -s v6.18 -t v7.4`, then the same with `-p x86`.
   `-p` is required: without it, the script takes the platform from the cwd name.
3. `x86: enable testing kernel for x86` (`KERNEL_TESTING_PATCHVER:=7.4`).
4. generic backport/pending/hack: remove what's obsolete, manually rebuild, refresh.
5. Kernel symbols (generic, then x86), kmod packaging, build fallout.
6. Each new RC: bump the version and hash, then refresh.

## Porting from kernel-7.3

- `LINUX_7_3` Kconfig conditions become `LINUX_7_4`. `LINUX_x_y` only exists for
  kernel versions a target uses, and it matches one exact version.
- `@ge7.3` / `@lt7.3` file filters stay as they are. They mark the kernel version
  that changed, and they're still true on 7.4.
- main dropped 6.12, so the 7.3 commits that rekeyed 6.12/6.18 conditions are moot,
  and so is the Module.symvers fallback commit.

## Status log

- 2026-12-25: verified every target's 7.4 patch series by strict replay
  against pristine 7.4 + the generic series. All 47 targets now replay
  clean: 2143 target patches, 0 failed/fuzz/offset (generic 392, 0/0/0).
  Fixes: spacemit's 8 remaining patches (0134-0138, 0141-0143, all Aug-Sep
  2026 upstream merges) were already in 7.4, so they were deleted in 2/4
  (the stale 3/4 edits of 0141/0143 went with them); realtek
  `744-net-phylink-pass-media-to-PCS-configuration.patch` was re-anchored
  against the restored 737 series (`struct phylink __rcu *phylink`, the
  `pcs_list`/`sfp_module_interfaces` context) with identical content; 183
  off-by-N patches across 28 targets were re-anchored with `refresh.py`
  (content verified identical) and the 13 readmes whose 3/4 patch list
  changed were regenerated. Spacemit's readme now records 142 deletions.
- 2026-12-25: compile-tested airoha (all four subtargets OK: an7583 41
  modules, an7581 54, en7523 36, an7589 36). This surfaced and fixed three
  generic 7.4 patch defects: `backport-7.4/835-05` had a stray second hunk
  putting the interval bounds check in `netdev_trig_notify()` (`value`
  undeclared); `pending-7.4/642` and `pending-7.4/708` read the bridge FDB
  `dst` as a pointer, but 7.4 wraps it in `struct net_bridge_dst` — now use
  `br_fdb_dst_port()`. The generic series was also missing the phylink v22
  internal-PCS patches 737-01..05 and 737-08/09 (all 737-* were deleted in
  2/4 and 3/4 restored only 06/07/10..14); restored them from the 7.3
  series and re-anchored 737-01..14 on 7.4 (737-06/07 had been adapted to a
  base without 01..05). Generic replay: 392 patches, 0 failed/offset/fuzz.
  `compile_test.py` now finds the unsuffixed `linux-7.4` build dir (the glob
  only matched `linux-7.4.*`). airoha config: added `ARM64_LSUI` to the
  three aarch64 subtargets and `MFD_AIROHA_GPIO_SYSCTL`,
  `MTD_OF_VIRT_CONCAT`, `MTD_SPLIT_EROFS_ROOT` to en7523.
- 2026-12-25: aligned with upstream OpenWrt main (`b1a5dd519a`, 25 new
  commits): rebased the six `generic` commits onto it (clean; the only
  overlapping path, `package/devel/perf/Makefile`, was already the same
  change), then re-derived all 47 target branches on the new generic tip
  with `scripts/kernel-migration/rederive_from_ref.py` from the kernel-7.3
  reference branches (`l73/*`). `(1/4)` is the 7.3 `(1/4)` payload verbatim
  with `-7.3`→`-7.4` dirs; upstream's new target content (ath79 dts +
  pcie-ath79.c, ipq40xx WSQ50 board files, realtek dts/base-files/image)
  is inherited from the reference. Upstream's 5 changed `realtek/files-6.18`
  otto blobs were carried into `files-7.4` (3/4). Added the missing
  `exynos` and `spacemit` branches (now 47 targets, matching 7.3). Repaired
  the two payload defects: starfive/sunxi `brcmfmac43430a0-sdio.txt` is a
  symlink again and realtek's `(1/4)` no longer carries the stale
  `files-6.18` subtree. Regenerated the readme prerequisite sections; stale
  `*-tmp` scratch branches moved to `refs/backup/tmp-branches/`. Audit:
  47 branches, 0 issues. Targets are not compile-tested on 7.4 yet.
- 2026-12-24: regenerated generic 1/4–4/4 from the kernel-7.3 reference on
  upstream main (`204b548ec5`): 385 patches replay clean (0 failed/fuzz/
  offset). Additional 2/4 deletions for backports already upstream in 7.4.
  The YT922x switch series (967-27, 967-40..56, hack 967-39) is ported to
  the final-7.4 `motorcomm/` layout (chip/mib split, `u64_stats` MIB model,
  thermal-child API where applicable); Quad PHY 967-36/37 kept. Fixed
  `kernel-7.4` hash to the official `linux-7.4.tar.xz`, feed meta-patches to
  `hack-7.4/`, and the `full_version` empty-suffix regex in the toolset.
  Motorcomm objects compile with `CONFIG_NET_DSA_YT92XX=m`.
- 2026-12-24: synced `AGENTS.md` and the full `scripts/kernel-migration/`
  toolset from kernel-7.3 (`~/openwrt73`), adapted to 7.4, folded into the
  helpers commit. (Targets remain on their previous base; aligning them to
  this generic is separate work.)
- 2026-12-09: bumped 7.4-rc5 to 7.4-rc6; the recorded hash matches the
  `dl/linux-7.4-rc6.tar.gz` tarball.
- 2026-12-09: rebuilt generic on the latest main (`3d292e894e`): 2/4 deletes
  217 outdated backports, 3/4 refreshes 224 patches and brings over the 6
  package/hack patches from the older 3/4 (mac80211 wext/mac_pton/hw_addr
  backports, libbpf and iptables u128 fixes, the linux-atm uapi restore and the
  crypto-eip93 oneshot-irq hack), 4/4 carries the config changes.
- 2026-12-09: final generic replay on rc6: 370 patches, 0 failed, 0 fuzz,
  82 offsets, 0 skipped. Of the 38 patches that failed right after the first
  rc6 replay, 22 were already upstream in rc6 and are now deleted in 2/4; the
  rest were re-anchored. Tag values 61/62 stayed reserved for YT922x/4B and
  MXL862_8021Q sits at 60.
- 2026-11-29: bumped 7.4-rc4 to 7.4-rc5; dropped pending 791 (tg3 DMA
  allocations) as upstream commit 686b8dbced superseded it. No other patch
  refresh needed.
- 2026-11-29: forward-ported the 16-patch generic YT922x series from 7.3 to the
  7.4 motorcomm layout using net-next v12 as the base. Generic replay is clean;
  target-side enablement is deferred with the target branches.

- 2026-11-03: 7.4-rc1 (released 2026-11-01).
  - Backports: all 228 removed. They're all named v6.19..v7.4, and each one is
    checked against upstream by sha or subject, or by content where the shallow
    history hid the commit.
  - Pending removed as upstream: 707, 711-05, 796, 880 (35cbd34a6a05), 895-00.
    Dropped with reasons: pending 812, hack 250, 260, 970 (same reasons as 7.3).
    707 still applied forward with fuzz even though it's upstream. Don't trust
    "applies" for obsolete detection.
  - Took the 7.3 rebuild for 20 patches whose 6.18 version is unchanged on main.
    Rebuilt the rest on 7.4:
    - 151 and 710 (bridge port flags are bitops now)
    - 203 (kallsyms writes a binary blob through .incbin now)
    - 708 (from upstream nf-next v8 instead of the 6.18 downport)
    - 760-09 (DSA tag value 37; uses the upstream teardown)
    - 835-03/05 (leds-netdev)
    - 904 (new dma-buf layout)
    - 201 (gen_init_cpio moved to scripts/)
    - 967-36
    - context-only: 111, 140, 485, 487, 737-02/03, 742, 795-03, hack 710, 721, 902
  - Checked all 36 hunks that needed fuzz during the refresh; all landed in the
    right place.

  - Configs: removed 362 dead symbols (generic 277, x86 85). A symbol only counts
    as dead if no Kconfig in the patched tree, generic/files or any target patch
    defines it. Added 98 new ones with kconfig defaults: arch-independent disabled
    ones go in generic, the rest in x86/64. Then 9 more exposed by the kmods.
    BOOTPARAM_HUNG_TASK_PANIC and BOOTPARAM_SOFTLOCKUP_PANIC are integers now (=0).
    A second kernel_oldconfig run asks nothing new and changes nothing; FRAME_WARN
    always prompts because config-filter strips it.
  - Build fixes:
    - 642 reads the fdb dst through br_fdb_dst_port()
    - r8169 needs kmod-phylink
    - realtek needs kmod-phy-package, amd-xgbe needs kmod-net-selftests
  - Ported from 7.3: the rc kmod version fixes, 7 package build fixes and the kmod
    packaging changes. The krb5 modules stay in main's kmod-crypto-krb5 (camellia
    added there); they don't go into rpcsec the way 7.3 did it.
  - Full x86/64 build OK with the user's config (glibc, gcc 15.3, LTO): ext4 and
    squashfs, BIOS and EFI images, kernel 7.4-rc1. Not boot tested.
  - After pulling new kmod deps: `make defconfig` (it added kmod-phy-package,
    kmod-net-selftests, kmod-phylink).

## MUST-FIX before another target uses 7.4

- YT922x generic series (pending 967-27, 967-40..55, hack 967-39) is ported to
  the 7.4 motorcomm layout and kept at DSA tags 61/62. Target-side enablement
  (mediatek/filogic GL-BE14000 patches and configs) is still deferred until that
  target is migrated. 967-36 (the YT8824 PHY driver) is kept.
- 7.4 removed ATM CLIP/LANE/MPOA and the PCI ATM drivers; only the core, BR2684 and
  PPPoATM are left. Check the ATM kmods.
- From KERNEL-7.3.md, still open on 7.4: pending 497 vs upstream MTD_VIRT_CONCAT,
  739-03 !pcs check, 720-04 NULL priv.