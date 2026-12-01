# ipq806x Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on ipq806x, and the patches used to make them work.
**Compile-tested against Linux 7.4-rc5 with these seeds:**
- `generic` — `knowngood.config`.

**Additional known-good device seeds (not compile-tested on 7.4):**
- `chromium` — `knowngood2.config`.

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for ipq806x:

- `target/linux/ipq806x/Makefile`
  - `KERNEL_TESTING_PATCHVER:=7.4` added to enable 7.4 kernel builds.
- `target/linux/ipq806x/patches-7.4`
  - 7 outdated backports removed (now upstream in 7.4 or versioned backports):
    `001-01-v6.19-err.h-add-INIT_ERR_PTR-macro.patch`,
    `001-02-v6.19-soc-qcom-smem-better-track-SMEM-uninitialized-state.patch`,
    `002-v6.19-cpufreq-qcom-nvmem-add-compatible-fallback-for-ipq80.patch`,
    `300-net-stmmac-honour-Rx-checksum-errors-in-the-AF_XDP-z.patch`,
    `301-net-stmmac-dwmac1000-don-t-discard-frames-with-only-.patch`,
    `302-net-stmmac-dwmac1000-stop-hardware-from-dropping-che.patch`,
    `903-net-stmmac-force-name-from-dt-alias.patch`.
  - 10 patches refreshed to apply cleanly on 7.4 against the generic backport/pending/hack set:
    `102-mtd-rootfs-conflicts-with-OpenWrt-auto-mounting.patch`,
    `107-10-ARM-dts-qcom-add-saw-for-l2-cache-and-kraitcc-for.patch`,
    `107-13-ARM-dts-qcom-add-opp-table-for-cpu-and-l2-for-ipq.patch`,
    `107-15-ARM-dts-qcom-add-multiple-missing-binding-for-cpu.patch`,
    `114-01-devfreq-qcom-Add-L2-Krait-Cache-devfreq-scaling-driv.patch`,
    `115-01-devfreq-add-ipq806x-fabric-scaling-driver.patch`,
    `850-soc-add-qualcomm-syscon.patch`,
    `900-arm-add-cmdline-override.patch`,
    `901-02-ARM-decompressor-add-option-to-ignore-MEM-ATAGs.patch`,
    `902-ARM-decompressor-support-for-ATAGs-rootblock-parsing.patch`.

- `target/linux/ipq806x/config-7.4`
  - 209 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

- `package/kernel/linux/modules/crypto.mk`
  - `kmod-crypto-ghash` `FILES`/`AUTOLOAD` updated for the Linux 7.3
    module removal:
    `crypto/ghash-generic.ko@lt7.3`, so nothing is packaged on 7.3
    (the module fold into the crypto core).

## Feed packages that need patches

The following packages require patches to build against Linux 7.4 on ipq806x:

- **`jool` / `kmod-jool-netfilter`**
  - Failure without patch: `jool_common.ko: symbol 'snmp_fold_field' undefined`
  - Patch: `101-fix-unexported-snmp-fold-field.patch`
  - Location: `feeds/packages/net/jool/patches/`

- **`libpfring` / `kmod-pf-ring`**
  - Failure without patch: `ring_bind` has old `struct sockaddr *` prototype instead of `struct sockaddr_unsized *`
  - Patch: `902-fix-bind-callback-linux-6.19.patch`
  - Location: `feeds/packages/libs/libpfring/patches/`

- **`netatop` / `kmod-netatop`**
  - Failure without patch: implicit declaration of `strncpy`; missing `<linux/string.h>`
  - Patch: `200-kernel-7.3-string-api.patch`
  - Location: `feeds/packages/admin/netatop/patches/`

- **`xtables-addons` / `kmod-nf-nathelper-rtsp`**
  - Failure without patch: removed `strncpy`; `nf_conntrack_helper.tuple` removed; new `nf_conntrack_helper_register()` signature
  - Patch: `700-kernel-7.3-string-api.patch`, `701-rtsp-kernel-helper-api.patch`
  - Location: `feeds/packages/net/xtables-addons/patches/`

### jool

`snmp_fold_field()` is no longer exported. The patch reimplements the
per-CPU fold in `jstat_query()` using the existing inline
`snmp_get_cpu_field`.

### libpfring / PF_RING

Linux 7.3 uses `struct sockaddr_unsized *` for the socket `bind`
callback. The patch keeps the old prototype for older kernels and uses
the new one on 7.3.

### netatop

Linux 7.3 removed the legacy string helpers used by the module. The patch
includes `<linux/string.h>` and replaces `strncpy` with
`memcpy_and_pad()`.

### xtables-addons

Two separate API changes are handled:

- `700-kernel-7.3-string-api.patch` replaces removed `strncpy` usage.
- `701-rtsp-kernel-helper-api.patch` adapts to the new
  `nf_conntrack_helper` layout (`nfproto` / `l4proto` instead of `tuple`,
  `expect_policy[]` instead of `expect_policy`) and the new
  `nf_conntrack_helper_register(helper, &ptr)` signature.

## Materialising the feed patches

The `target/linux/generic/hack-7.4/*-kernel-7.4.patch` files are
meta-patches. They create the actual feed patch files listed above and
must be applied once to the OpenWrt tree:

```sh
for p in \
    target/linux/generic/hack-7.4/jool-kernel-7.4.patch \
    target/linux/generic/hack-7.4/libpfring-kernel-7.4.patch \
    target/linux/generic/hack-7.4/netatop-kernel-7.4.patch \
    target/linux/generic/hack-7.4/xtables-addons-kernel-7.4.patch; do
    patch -p1 -N < "$p" || true
done
```

