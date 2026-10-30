# Kernel 7.4 status

The active baseline is `generic`, based on upstream OpenWrt main
(`9c8efc6248`, rebased on 2026-12-31). The kernel is Linux 7.4;
`target/linux/generic/kernel-7.4` carries the version and hash. It's
independent of `kernel-7.3`: no shared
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

There is also a feed-fixes commit adding two `*-kernel-7.4.patch` meta-patches
for netatop and xtables-addons, followed by the helpers commit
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

- 2026-12-26: fixed the bcm27xx 950-0016 dts conflict; all five bcm27xx
  subtargets compile on final 7.4 now (bcm2709 32-bit, bcm2710/2711/2712
  64-bit; bcm2708 remains 7.3-only). What was wrong and what changed:
  - The `arch/arm64/boot/dts/overlays` symlink hunk (arm64 dts Makefile
    gets `subdir-y += overlays`) had been lost when the patch was
    regenerated: the refresh tool cannot diff a symlink, and both the 7.3
    and 7.4 copies carried a stray `diff: ...overlays/null` error line
    instead of the hunk. Restored the `diff --git` symlink hunk — it only
    survives when placed at the END of the patch body: GNU patch 2.8
    silently skips a git-mode section that follows the 1343-line rp1.dtsi
    creation hunk (the 6.18 copy got away with it after a deletion hunk).
  - `bcm2712-ds.dtsi` re-declared `iommu4`, `iommuc` and `usb`, which
    upstream 7.4's reworked `bcm2712.dtsi` now owns (with 64-bit unit
    addresses, and `brcm,iommu-cache` — the spelling the 7.4 driver
    requires; the downstream `cache` property is unused). Dropped the
    three downstream copies; the series' own dedup pass (`950-1028`) does
    not cover them. `bcm2712-rpi-5-b-base.dtsi` and `rp1-common.dtsi` are
    now orphans (the downstream tree replaces them).
  - Follow-on C fixes the 64-bit build then exposed:
    `950-0382` (MPOL_RANDOM) relied on upstream's removed
    `read_once_policy_nodemask()` — the patch now carries a local copy;
    `950-0671` printed an `int / sizeof()` through upstream's `%d`
    (`-Werror=format` on LP64) — now `%zu`, and selects `SGL_ALLOC` from
    `BLK_DEV_NVME` (nothing else selects it); `950-0273` used the removed
    `bp->hw_dma_cap`/`HW_DMA_CAP_64B` and the old `macb_is_gem(bp)`
    signature (`macb_dma64(&bp->info)`, `macb_rxq(queue)->ring_dma`,
    `macb_is_gem(&bp->info)` now); `950-0922`/`950-0923` used the removed
    `queue->tx_ring_dma` (`macb_txq(queue)->ring_dma` now);
    `950-0051` (bcm2835-smi) used the removed `dma_request_slave_channel()`;
    `950-0276` (mfd rp1) used the removed `irq_domain_add_linear()` /
    `of_node_to_fwnode()` (`irq_domain_create_linear(of_fwnode_handle())`).
  - Tool fix (helpers commit): `snapshot_tree()`/`restore_tree()`/
    `diff_entry()` in `common.py` make `regen_patch.py` and `refresh.py`
    symlink-aware — a symlink hunk is emitted as a git mode-120000 hunk,
    pre-existing links are preserved across re-anchors, and a regen of
    950-0016 is now byte-identical instead of dropping the symlink again.
    `compile_test.py` runs the kernel build without `V=s`, so failure
    detail still needs a manual verbose rerun.
- 2026-12-26: compile-tested the ten hardest targets (ranked by patch
  volume, re-anchor churn and arch spread): bcm27xx, rockchip, mediatek,
  qualcommax, realtek, starfive, ath79, airoha, ramips, qualcommbe (plus
  sunxi as the next-hardest, since airoha was already tested). All of them
  build now, 17 device-seeded compiles in total. Fixes this found:
  - generic: 7.4 made `phy_register_fixup_for_{id,uid}()` `__init` and
    unexported them, so the modular swconfig switch PHY drivers
    (adm6996, psb6970, rtl8306, b53) failed at modpost. New
    `hack-7.4/701-net-phy-allow-phy-fixup-registration-from-modules.patch`
    restores the 6.18 behaviour (mutex-protected, writable fixup list,
    exported helpers).
  - bcm27xx: `950-0048` (bcm2835-mmc) used the removed `mmc_alloc_host()`
    / `mmc_free_host()` and `dma_request_slave_channel()`;
    `950-0066` (of/configfs) used the pre-const `configfs_bin_attribute`
    array. Both re-anchored; the 32-bit `bcm2709` builds.
  - rockchip: `180-01` (rkisp2) and `184-05` (ispp) missed the new
    `v4l2_subdev_client_info *ci` argument of the 7.4 subdev `set_fmt`,
    `get_selection` and `set_selection` ops.
  - realtek: the downstream `rtl_otto` L3 driver used the removed global
    `arp_tbl`/`nd_tbl`; converted to the 7.4 per-netns
    `arp_table(net)`/`nd_table(net)` in `files-7.4`.
  - per-target config sweeps added the 7.4 symbols that were missing from
    the subtarget configs (`ARM64_USE_LSE_ATOMICS`, `MTD_SPLIT_EROFS_ROOT`,
    `MTD_OF_VIRT_CONCAT`, `NET_DSA_YT92XX` and others) for mediatek,
    rockchip, qualcommax, qualcommbe, realtek, ramips, starfive, ath79
    and sunxi. Note: a kconfig sweep needs the target's own toolchain in
    PATH and the matching CROSS_COMPILE prefix, or the toolchain-probed
    symbols stay invisible and the sweep reports fewer prompts than the
    build.
  - bcm27xx `bcm2711`/`bcm2712` (64-bit) still fail to build: the
    downstream `950-0016` adds `bcm2712-ds.dtsi`, which re-declares 20
    labels (iommu4, iommuc, usb, ...) that upstream 7.4's reworked
    `bcm2712.dtsi` now owns with 64-bit addresses, so dtc reports
    duplicate labels. Reconciling that dts split is still open.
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

## 2026-12-26: kconfig_sweep fidelity fix

`kconfig_sweep.py` under-reported the `(NEW)` prompts it was supposed to find.
Three defects, all now fixed:

- The merged configuration was built from a subset of OpenWrt's config list
  and missed the `CONFIG_KERNEL_*` copy-out of the top-level `.config`, the
  forced `KALLSYMS` lines and `env/kernel-config`, so the sweep ran against a
  configuration the build would never use.  The sweep now mirrors
  `Kernel/Configure/Default` (include/kernel-defaults.mk) step by step.
- The sweep ran `oldconfig` with the *host* compiler.  The kernel probes the
  compiler for `CC_HAS_*`, `GCC_VERSION`, `LD_VERSION` and friends, so on
  e.g. mips the host `gcc` was invoked with mips-only flags and every probe
  failed.  The sweep now puts the target toolchain in `PATH` and sets
  `CROSS_COMPILE`, and provides `STAGING_DIR` and the host `rustc` that the
  kernel also probes.
- The `(NEW)` marker is printed in several shapes by kconfig (`(NEW)` before
  the prompt, after the prompt, and on choice members); all of them are now
  recognised, and a symbol resolved to "not set" is recorded as such.

Measured against the kernel `.config` the real build produces, the fixed
sweep now reproduces it exactly (0 missing, 0 extra, 0 wrong values) for
ramips/mt7621; the old sweep was 181 symbols short with 9 wrong values on
the same target (including `GCC_VERSION` and `CC_VERSION_TEXT` resolved
against the host gcc).

## 2026-12-26: full re-sweep of all targets

With the corrected `kconfig_sweep.py`, every target branch was swept again
(device-selected seed, `make target/linux/prepare`, in-place `oldconfig`).
34 of the 46 device targets had never been swept and were missing symbols
that the build would have hit as `(NEW)` prompts:

- `MTD_OF_VIRT_CONCAT` and `MTD_SPLIT_EROFS_ROOT` (34 targets each),
- `NET_DSA_YT92XX` (13), `ARM64_USE_LSE_ATOMICS` (4),
- `CMDLINE_LOG_WRAP_IDEAL_LEN`, `DRIVER_DEFERRED_PROBE_TIMEOUT`,
  `LEDS_TRIGGERS_HW_CHANGED`, `NET_VENDOR_ALIBABA`, `NET_VENDOR_MUCSE`,
  `NET_VENDOR_NEBULA_MATRIX`, `NET_VENDOR_ZTE`, `WLAN_VENDOR_MORSEMICRO`,
  `WLAN_VENDOR_NXP`, `SCHED_CACHE` (5 each),
- `SERIAL_8250_MOXA_PCIE` (2), and one each for `AMD_SBTSI`,
  `ARM_CHECK_WX`, `SENSORS_LAN969X_FAN`, `EROFS_FS_PAGE_CACHE_SHARE`,
  `POWER_SEQUENCING_QCOM_WCN`, `RISCV_ISA_SV48`, `RISCV_ISA_SV57`,
  `SWIOTLB_DEFAULT_SIZE_MB`, `BALLOON_MIGRATION`, `RDC321X_WDT` and
  `SYSCALL_USER_DISPATCH`.

The resolved values were appended to the owning `config-7.4` (in the branch's
4/4 commit) and the readme config counts regenerated.  A re-sweep afterwards
reports 0 prompts for every target.

Note that a missed symbol does not fail the build loudly: the kernel runs
`syncconfig`, which on end-of-input prints "Error in reading or end of file"
and continues with the *default* of every missing symbol.  A config that is
missing `OF` or `COMMON_CLK` therefore builds a kernel with whole driver
trees switched off instead of failing.

## 2026-12-27: delete-then-add shape repair

`audit.py` now flags a path deleted in `(2/4)` and then re-added in `(3/4)`
(the old placement check only looked for additions in 2/4 and deletions in
3/4).  Eleven targets had such paths (308 in total; `bcm27xx` 264 of its 390
2/4 deletions were re-added in 3/4, 130 byte-identical to 1/4 and 134
updated).  Restored the 1/4 blobs into 2/4 so those patches persist from 1/4
and 3/4 carries only the modification; readmes regenerated (bcm27xx: 390 ->
126 outdated backports removed, the 264 "new patches added" list disappeared,
554 patches refreshed).

## 2026-12-27: upstream alignment (68 commits from openwrt/main)

Generic rebased onto `30e256f721` (68 commits, no conflicts; no generic
patch/config commits, no Kconfig sweep).  Seven affected targets carried:
airoha, ipq806x, lantiq, mediatek, mvebu, qualcommax, realtek.  Lantiq `004`
and mvebu `318` were re-anchored (`318` added in 3/4); readme prerequisites
regenerated.

Manual items resolved using the completed 7.3 port as reference:

- qualcommax CPRv5 series: old shadows removed in 2/4 and the new upstream
  names added/modified in 3/4 (`0121-for-IPQ8074`, `0122-attach`,
  `0126-cooling`, `0175-NPU`, `0176-drop`); `0176` keeps the 7.4
  `devm_thermal_of_cooling_device_register(drv->dev, 0, ...)` adaptation.
- realtek `otto_l3.c`: 3-way merge carrying direct IPv4 /32 and CPU
  next-hop/route-offload while retaining the 7.4 `arp_table`/`nd_table`
  per-net neighbour-table adaptation, helper and `sockaddr_unsized`.
- realtek PSE `044-02`/`044-03`: obsolete in pristine 7.4; 1/4 copy and
  2/4 delete, old `816-02`/`816-03` remain deleted.

Also fixed in the shared tooling: `history.py` target-path owner regexes were
hard-coded to `7.3` (patches folded into 1/4 on 7.4); `audit.py` equivalence
now tolerates hunk-offset/context-only kept patches; `verify_carry` passes
`repo` to `blob_text`; pending manual items return 8 instead of 4;
`align_upstream.py` records failures and supports `--retry`.

Verification: replay 0/0/0 for realtek, qualcommax, lantiq, mvebu; audit
47 branches / 0 issues.  (`verify-carry` against the pre-alignment base
reports the obsolete realtek PSE `044-02`/`044-03` paths as restore
mismatches; they are intentionally 1/4 copy + 2/4 delete because pristine
7.4 already carries the driver.)  Compile tests (Linux 7.4, device-seeded):
realtek rtl838x (29 modules), realtek rtl930x (30), qualcommax ipq807x
(119), qualcommax ipq60xx (106).  lantiq/mvebu were not compile-tested in
this pass.

## 2026-12-28: upstream alignment (27 commits from openwrt/main)

Generic rebased onto `00b7606518` (27 commits, no conflicts; no generic
patch/config commits, no Kconfig sweep).  Affected targets: ath79,
mvebu, qualcommax, realtek.  Mechanical carries included the earlier
ath79 QCA956x DTS reset fix, qualcommax QCA EDMA/PPE updates, kernel
PSE-PD backports, mvebu cortexa53 firmware fix, and the realtek L3
routing split into `otto_l3pie.c`/`otto_l3tbl.c` plus FDB/VLAN/isolation
notification moves and `rtl838x_eth` TX-queue reclaim.

Manual item: realtek `otto_l3.c` was 3-way merged onto the split upstream
core, keeping 7.4's `arp_table(&init_net)`/`nd_table(&init_net)` and
`sockaddr_unsized` adaptations and dropping the now-upstream ingress
helper.  Readme prerequisites regenerated and compile tests recorded.

Verification: realtek replay 0/0/0; audit 47 branches / 0 issues.  Compile
tests (Linux 7.4, device-seeded): ath79 generic (62 modules), mvebu
cortexa53 (72), qualcommax ipq807x (119), qualcommax ipq60xx (106),
realtek rtl838x (29), realtek rtl930x (30).

## 2026-12-28: tooling, payload cleanup, and compile coverage

- Shared tooling and `AGENTS.md` updates synced with the 73 tree:
  `align_engine.py`/`align_upstream.py`, fetch retries, pending-state handling,
  regression tests, cross-repo/docs checks, and the three-pass AGENTS rewrite;
  legacy-base-branch references removed from tracked scripts/docs.
- Removed the erroneous 74 `EXTRA_PAYLOAD_PREFIXES` allowances for `bcm4908`,
  `malta`, and `lantiq` (stale copies of the `420-kernel-7.4` mac80211 patch
  and `package/kernel/lantiq` files) and restored those paths from generic;
  only qualcommbe's ath12k patch remains a documented extra payload.
- Compile coverage on final Linux 7.4: 14 targets have final-7.4 compile tests
  (`airoha`, `ath79`, `bcm27xx`, `exynos`, `mediatek`, `mvebu`, `qualcommax`,
  `qualcommbe`, `ramips`, `realtek`, `rockchip`, `spacemit`, `starfive`,
  `sunxi`); the remaining 33 targets have only 7.4-rc5/rc6 tests. Latest
  additions: exynos cortexa9 (42 modules) and spacemit k1 (45 modules).

## 2026-12-28: upstream alignment (15 commits from openwrt/main)

Generic rebased onto `1a0bec5ae6` (15 commits, no conflicts; no generic
patch/config commits, no Kconfig sweep). Affected target: realtek. Mechanical
copies carried the PIE/TC flower-rule rework, FDB/L3 gateway L2 wait changes,
RTL93xx RMA flood portmask and RTL839x EEE fix; package updates (linux-atm,
uqmi) arrived with the rebase.  `otto_l3.c` was ported by 3-way merge
(upstream 72-line delta), preserving the 7.4 `arp_table(&init_net)`/
`nd_table(&init_net)` and `sockaddr_unsized` adaptations.  Realtek replay is
clean and readme prerequisites were refreshed.

Verification: replay 0/0/0 for realtek; audit 47 branches / 0 issues.
Compile tests (Linux 7.4, device-seeded): realtek rtl838x (29 modules),
realtek rtl930x (30).

## 2026-12-29: upstream alignment (19 commits from openwrt/main)

Generic rebased onto `1b64222f86` (19 commits).  The 6.18.69-71 bumps refreshed
many target 6.18 backports; 7.4 payload changes carried: ath79 Archer-C/LED and
TL-WDR4900 DTS, apm821xx EMAC phylink patches, mediatek ZBT-Z8102AX V2 eMMC
board/image files, realtek L3/PCS/LAG updates (including trapping IPv4
broadcasts and forwarding unknown unicast to bridge ports of other drivers),
siflower sf21 PCIe/xgmac/DTS fixes, and generic DWC Root Port MSI backports.
The rebase conflict in `package/kernel/linux/modules/lib.mk` was resolved by
combining upstream's wildcard xor-neon staging with the 7.4 version-filtered
xor/raid6 paths.

Manual review:
- bcm27xx `950-0371` adopted the `GPIO_DEV_MAX - 1` ida range cap; `950-0048`,
  `950-0330`, `950-0484`, `950-0657` kept their 7.4-adapted context.
- realtek `otto_l3.c` merged with the two new upstream changes, preserving
  `arp_table(&init_net)`/`nd_table(&init_net)` and `sockaddr_unsized`.
- Fourteen obsolete 7.4 backports whose 6.18 counterparts were refreshed stayed
  deleted in 2/4 (1/4 copy + 2/4 delete) rather than restored: bcm27xx (8),
  ipq806x, mediatek, rockchip (2), spacemit and sunxi.
- apm821xx `713` was re-generated against 7.4's `devm_kzalloc_obj` base (727
  then applied); siflower `sf21/config-7.4` gained
  `MTD_SPLIT_EROFS_ROOT`/`MTD_OF_VIRT_CONCAT` and `sfxgmac.c` uses
  `ndo_eth_ioctl` (7.4 removed `ndo_do_ioctl`). Re-anchored offsets for
  apm821xx, octeon, rockchip and sunxi.

Verification: replay 0/0/0 for all 20 affected targets; audit 47 branches /
0 issues.  Compile tests (Linux 7.4, device-seeded) for targets with changed
7.4 payload: apm821xx nand (50 modules), ath79 generic (62), bcm27xx bcm2711
(51), mediatek filogic (49), realtek rtl838x (29), realtek rtl930x (30),
siflower sf21 (50), siflower sf19a2890 (37).  Targets with only 6.18 mirror,
obsolete-deletion or re-anchor changes were not re-compiled in this pass.

## 2026-12-29: upstream alignment (4 commits from openwrt/main)

Generic rebased onto `1eb91644f3` (4 commits; mediatek Gen3 PCIe PERST#
backports, lantiq Vigor 2860 USB LED/VBUS DTS, vrx320_tc RX-buffer fix).
Affected targets airoha, lantiq and mediatek were carried and compile-tested;
no manual items remained.  Readme tested rows were later returned to final 7.4
by the recorded seeds.

Verification: replay clean; audit 47 branches / 0 issues.  Compile tests
(Linux 7.4, device-seeded): airoha an7583 (41 modules), lantiq ase (37),
mediatek filogic (49).

## 2026-12-29: upstream alignment (1 commit from openwrt/main)

Generic rebased onto `365a1c4be6` (firewall4 package update; no target or
generic kernel changes, no compile tests needed).

## 2026-12-29: upstream alignment (16 commits from openwrt/main)

Generic rebased onto `218fac3ebf` (16 commits; no generic kernel patch/config
carry).  Qualcommax carried ipq50xx board/DTS/image updates (TP-Link
EAP650-Wall v1, I-O DATA WN-DAX5400QR, AX6000/MR7500 fixes), the
pcs-qca-uniphy XPCS mask fix, and the WAX610 UBI volume fix.  The manual
qualcommax patch `0911-arm64-cmdline-replacement.patch` adopted the upstream
exact-match fix (`strcmp(cmdline, p) == 0`).  Readme prerequisites regenerated;
replay is clean.

Verification: replay 0/0/0 for qualcommax; audit 47 branches / 0 issues.
Compile tests (Linux 7.4, device-seeded): qualcommax ipq50xx (109 modules),
qualcommax ipq807x (119).

Correction: the earlier 1292-module ipq807x figure came from a polluted
`qualcommax/knowngood.config` seeded with 1175 `CONFIG_PACKAGE_kmod-*`
buildbot selections; the seed was reduced to the device-only selection and
`linksys_mx8500` recompiled (119 modules).

## 2026-12-30: upstream alignment (26 commits from openwrt/main)

Generic rebased onto `fee431c05b` (26 commits, no conflicts; no generic
patch/config changes).  Affected target: realtek.  Mechanical carries brought
the PIE template/rule and QoS initialization rework, RTL931x L2 cache
enablement, board setup patch consolidation, RTL839x L3/flow fixes, and the
Hasivo watchdog 2-second ping update.  The diverged `otto_l3.c` was ported by
conflict-free 3-way merge (upstream semantic delta 37 lines across 4 commits),
preserving the 7.4 `arp_table(&init_net)`/`nd_table(&init_net)` and
`sockaddr_unsized` adaptations.  `810-add-hasivo-mcu-wdt.patch` was refreshed
to its 7.4 base (zero offset).

Compile tests on the previously untested/swept realtek subtargets exposed
missing 7.4 `(NEW)` symbols; the Kconfig sweep added 13/14 symbols to
`rtl839x`, `rtl930x_nand`, `rtl931x`, and `rtl931x_nand` `config-7.4`
(including `CONFIG_SCHED_CACHE` and `CONFIG_SWIOTLB_DEFAULT_SIZE_MB`).
Readme prerequisites regenerated and tested rows updated.

Verification: replay 0/0/0 for realtek; audit 47 branches / 0 issues.
Compile tests (Linux 7.4, device-seeded): realtek rtl838x (29 modules),
rtl839x (29), rtl930x (30), rtl930x_nand (29), rtl931x (33),
rtl931x_nand (30).

## 2026-12-30: upstream alignment (6 commits from openwrt/main)

Generic rebased onto `396cb9911d` (6 commits, no conflicts).  Affected targets:
mxs and realtek.  Upstream added the mxs built-in audio codec patches/config
and the DSA ageing-time backports.

Manual ports:
- mxs: carried the new `101`/`800`/`801` audio patches into `patches-7.4`,
  re-anchored `801` to the 7.4 sound Kconfig/Makefile context (zero fuzz), and
  added `# CONFIG_SND_SOC_MXS_SGTL5000 is not set` to `config-7.4`; readme
  config count updated (86 new defaults).
- realtek: 3-way merged the upstream IPv4-over-IPv6-gateway trap fix (14-line
  delta) into `otto_l3.c`, preserving `arp_table(&init_net)`/
  `nd_table(&init_net)` and `sockaddr_unsized`.

Verification: replay 0/0/0 for mxs and realtek; audit 47 branches / 0 issues.
Compile tests (Linux 7.4, device-seeded): mxs generic (1 module), realtek
rtl838x (29), rtl839x (29), rtl930x (30), rtl930x_nand (29), rtl931x (33),
rtl931x_nand (30).

## 2026-12-31: upstream alignment (13 commits from openwrt/main)

Generic rebased onto `9c8efc6248` (13 commits, no conflicts).  Generic
inherited the mwifiex fixes; affected target: realtek.  Mechanical carries
brought the realtek DSA VLAN/PIE/storm-control and L3 IP-options changes.  The
diverged `realtek_multiport.c` was ported by conflict-free 3-way merge; the
7.4 ethtool-tunable implementation was preserved and the upstream RTL8214FC
change only removes the 100BASE-TX-to-fibre advertising swap for fibre mode.

Verification: replay 0/0/0 for realtek; audit 47 branches / 0 issues.
Compile tests (Linux 7.4, device-seeded): realtek rtl838x (29 modules),
rtl839x (29), rtl930x (30), rtl930x_nand (29), rtl931x (33), rtl931x_nand (30).

## 2026-12-31: graysky config parity

For parity with the 7.3 branch (and with `graysky/kernel-7.3`, whose 7.3
config answers the same symbols), `config-7.4` now also answers
`BOOTPARAM_WQ_STALL_PANIC`, `SECURITY_SELINUX_AVC_HASH_BITS` and
`TRACE_SYSCALL_BUF_SIZE_DEFAULT`.  `config-filter` already filtered the
compiler-probed `CC_MS_EXTENSIONS`, `CC_OPT_INLINE_MEMSET` and
`RUSTC_LLVM_MAJOR_VERSION` symbols.  The three config symbols are unreachable
in our configs (their dependencies `WQ_WATCHDOG`, `SECURITY_SELINUX` and
`FTRACE_SYSCALLS` are not enabled), so this is parity only, not a functional
change.

Verification: audit 47 branches / 0 issues.  Compile test (Linux 7.4,
device-seeded): realtek rtl839x (29 modules).

## 2026-12-31: upstream alignment (26 commits to dc90bac4ce)

Generic rebased onto `dc90bac4ce` (26 commits, no conflicts; no generic
patch/config commits).  Affected targets: ath79, bmips, microchipsw and
qualcommax.

- microchipsw: upstream `59aa0ff553` renamed the 6.18 patches
  `104-...enable-QSPI.patch` -> `0033-v7.4-arm64-dts-microchip-ev23x71a-enable-QSPI.patch`
  and `106-...add-fan-controller.patch` ->
  `0034-v7.5-arm64-dts-microchip-lan969x-add-fan-controller.patch`
  (marking them upstreamed; new upstream headers).  The 7.4 shadows were
  renamed the same way and re-anchored (`104-...` deleted in 2/4,
  `106-arm64-...` deleted in 3/4, both new names added in 3/4).
  `0034`, `105-...eMMC` and `106-net-sparx5-trap-STP-BPDUs...` were
  regenerated via `regen_patch.py` (hunk headers only).
- qualcommax: upstream `f83bbf1d9b` moved `CONFIG_IPQ_CMN_PLL` to the common
  config; the root `config-7.4` now sets it and the redundant per-subtarget
  settings were dropped.  `QCOM_APM`/`REGULATOR_CPR3` do not exist in 7.4
  (CPRv4), so they were removed from the root config.

The `dwmac-ipq5018.c` build break was a repeat of the 7.3 fix that the
mechanical `mirror` had clobbered: upstream `c52dfb983b` changed the
unversioned `target/linux/qualcommax/files/.../dwmac-ipq5018.c`, and the
engine copies unversioned files verbatim from upstream.  The durable fix keeps
that unversioned file byte-identical to `openwrt/main` (6.18 3-argument
`fix_mac_speed`) and carries the 7.4 adaptation as a versioned
`files-7.4/.../dwmac-ipq5018.c` override -- the same pattern as
`files-7.4/.../qca_ppe_scheduler.c`.  The override takes upstream's per-device
managed-clock change (`devm_clk_bulk_get_all_enabled()`) and
`.remove = stmmac_pltfr_remove`, and restores the 7.3/7.4 4-argument
`fix_mac_speed(void *priv, phy_interface_t interface, int speed, unsigned int
mode)`.

Verification: replay 0/0/0 for microchipsw and qualcommax; audit 47 branches /
0 issues.  Compile tests (Linux 7.4, device-seeded): ath79 generic (62
modules), bmips bcm6318 (59), microchipsw lan969x (57), qualcommax ipq807x
(119).

## 2027-01-01: upstream alignment (9 commits to 80e89d38d9)

Generic rebased onto `80e89d38d9` (9 commits, no conflicts).  Affected target:
qualcommbe.

- qualcommbe: upstream added
  `0373-net-pcs-qcom-ipq9574-set-SGMII-MAC-mode-for-2500BASE-X.patch`, carried
  into `patches-7.4` in 3/4 (identical to upstream); the `ipq95xx` readme row
  gained the `(Linux 7.4)` annotation and the patch list.
- generic-config delta: upstream dropped the explicit
  `CONFIG_ETHTOOL_NETLINK=y` from `target/linux/generic/config-6.18`; it is now
  driven by the new top-level `KERNEL_ETHTOOL_NETLINK` option (default y unless
  SMALL_FLASH).  Our `config-7.4` retains the explicit line, but the appended
  `CONFIG_KERNEL_ETHTOOL_NETLINK` setting in `.config.target` overrides it
  (checked for both `y` and `n`).  Also inherited: `KERNEL_ETHTOOL_NETLINK`
  packaging guards, dimlib/pse-pd/ethtool-full changes, mac80211 DEBUGFS
  default, dnsmasq init fix, tools/7z update.

Verification: audit 47 branches / 0 issues; verify-carry OK.  Compile test
(Linux 7.4, device-seeded): qualcommbe ipq95xx (89 modules).

## Upstream alignment: accepted manual items

These paths were manually ported (7.4 API adaptations rather than plain
upstream copies) and are accepted as reviewed by `align_engine.py`:

- `target/linux/qualcommax/patches-6.18/0176-pmdomain-qcom-cpr4-drop-the-open-loop-cold-margin-when-warm.patch`
  (`devm_thermal_of_cooling_device_register()` takes `u32 cdev_id` in 7.4)
- `target/linux/realtek/files-6.18/drivers/net/dsa/rtl_otto/otto_l3.c`
  (7.4 per-net neigh tables `arp_table(&init_net)`/`nd_table(&init_net)` and
  `sockaddr_unsized`; upstream split moved PIE/table routing to
  `otto_l3pie.c`/`otto_l3tbl.c` and the ingress helper to `otto_iso.c`;
  latest re-port carries the RTL839x switch-MAC wait path, route counter, and
  IPv4-over-IPv6-gateway trap fix)
- `target/linux/realtek/files-6.18/drivers/net/phy/realtek/realtek_multiport.c`
  (7.4 ethtool tunable implementation: EDPD and downshift handled in
  `rtl8214fc_*_tunable` rather than separate `rtl821x_*_tunable` helpers)
- `target/linux/qualcommax/files-7.4/drivers/net/ethernet/stmicro/stmmac/dwmac-ipq5018.c`
  (7.4 override of the unversioned upstream driver; carries upstream's
  managed-clock change plus `.remove = stmmac_pltfr_remove`, and the 7.3/7.4
  4-argument `fix_mac_speed` prototype)
