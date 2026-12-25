# ipq40xx Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on ipq40xx, and the patches used to make them work.
**Compile-tested against Linux 7.4-rc5 with these seeds:**
- `generic` — `knowngood.config`.

**Additional known-good device seeds (not compile-tested on 7.4):**
- `chromium` — `knowngood2.config`.
- `mikrotik` — `knowngood3.config`.

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for ipq40xx:

- `target/linux/ipq40xx/Makefile`
  - `KERNEL_TESTING_PATCHVER:=7.4` added to enable 7.4 kernel builds.
- `target/linux/ipq40xx/patches-7.4`
  - 2 outdated backports removed (now upstream in 7.4 or versioned backports):
    `850-soc-add-qualcomm-syscon.patch`,
    `999-atm-mpoa-intel-dsl-phy-support.patch`.
  - 10 patches refreshed to apply cleanly on 7.4 against the generic backport/pending/hack set:
    `400-mmc-sdhci-sdhci-msm-use-sdhci_set_clock-instead-of-s.patch`,
    `401-mmc-sdhci-msm-comment-unused-sdhci_msm_set_clock.patch`,
    `422-firmware-qcom-scm-fix-SCM-cold-boot-address.patch`,
    `444-mtd-nand-rawnand-add-support-for-Toshiba-TC58NVG0S3H.patch`,
    `700-net-ipqess-introduce-the-Qualcomm-IPQESS-driver.patch`,
    `701-net-dsa-add-out-of-band-tagging-protocol.patch`,
    `706-net-dsa-qca8k-add-IPQ4019-built-in-switch-support.patch`,
    `900-PCI-qcom-add-hack-compatible-for-ipq4019-Lantiq-DSL.patch`,
    `910-Revert-firmware-qcom_scm-Clear-download-bit-during-r.patch`,
    `911-Revert-firmware-qcom_scm-Disable-SDI.patch`.

- `target/linux/ipq40xx/config-7.4`
  - 83 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

## Feed packages that need patches

The following feed packages require patches to build against Linux 7.4 on ipq40xx:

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
per-CPU fold in `jstat_query()` using the existing inline `snmp_get_cpu_field`.

### libpfring / PF_RING

Linux 7.4 uses `struct sockaddr_unsized *` for the socket `bind` callback.
The patch keeps the old prototype for older kernels and uses the new one on 7.4.

### netatop

Linux 7.4 removed the legacy string helpers used by the module. The patch
includes `<linux/string.h>` and replaces `strncpy` with `memcpy_and_pad()`.

### xtables-addons

Two separate API changes are handled:

- `700-kernel-7.3-string-api.patch` replaces removed `strncpy` usage.
- `701-rtsp-kernel-helper-api.patch` adapts to the new `nf_conntrack_helper`
  layout (`nfproto` / `l4proto` instead of `tuple`) and the new
  `nf_conntrack_helper_register(helper, &ptr)` signature.

## Materialising the feed patches

The `target/linux/generic/hack-7.4/*-kernel-7.4.patch` files are meta-patches.
They create the actual feed patch files listed above and must be applied once
to the OpenWrt tree:

```sh
for p in \
    target/linux/generic/hack-7.4/jool-kernel-7.4.patch \
    target/linux/generic/hack-7.4/libpfring-kernel-7.4.patch \
    target/linux/generic/hack-7.4/netatop-kernel-7.4.patch \
    target/linux/generic/hack-7.4/xtables-addons-kernel-7.4.patch; do
    patch -p1 -N < "$p" || true
done
```

