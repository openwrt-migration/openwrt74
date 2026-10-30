# Kernel 7.4 status

The active baseline is `generic`, based on upstream OpenWrt main
(`204b548ec5`). The kernel is Linux 7.4; `target/linux/generic/kernel-7.4`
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