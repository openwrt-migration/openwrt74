# mpc85xx Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on mpc85xx, and the patches used to make them work.
**Compile-tested against Linux 7.4-rc5 with these seeds:**
- `p1010` — `knowngood.config`.

**Additional known-good device seeds (not compile-tested on 7.4):**
- `p1020` — `knowngood2.config`.
- `p2020` — `knowngood3.config`.

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for mpc85xx:

- `target/linux/mpc85xx/Makefile`
  - `KERNEL_TESTING_PATCHVER:=7.4` added to enable 7.4 kernel builds.
- `target/linux/mpc85xx/patches-7.4`
  - 6 outdated backports removed (now upstream in 7.4 or versioned backports):
    `120-dt-bindings-leds-add-cznic-turris1x-leds-binding.patch`,
    `121-leds-add-support-for-turris-1x-leds.patch`,
    `122-powerpc-dts-turris1x-rename-nand-partition.patch`,
    `123-powerpc-dts-turris1x-describe-switch-phys-on-mdio-bus.patch`,
    `151-powerpc-code-patching-flush-the-patch-area-TLB-entry-locally.patch`,
    `220-usb-fsl-mph-dr-of-add-regulator-support.patch`.
  - 4 patches refreshed to apply cleanly on 7.4 against the generic backport/pending/hack set:
    `099-mpc85xx-p1010-change-wrapper-address-of-simple-image-devices.patch`,
    `102-powerpc-add-cmdline-override.patch`,
    `106-powerpc-85xx-ws-ap3710i-support.patch`,
    `107-powerpc-85xx-add-ws-ap3825i-support.patch`.

- `target/linux/mpc85xx/config-7.4`
  - 64 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

## Feed packages that need patches

The following feed packages require patches to build against Linux 7.4 on mpc85xx:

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

