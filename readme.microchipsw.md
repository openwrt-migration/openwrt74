# microchipsw Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on microchipsw, and the patches used to make them work.
**Compile-tested against Linux 7.4-rc5 with these seeds:**
- `lan969x` — `knowngood.config` (Linux 7.4).

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for microchipsw:

- `target/linux/microchipsw/Makefile`
  - `KERNEL_TESTING_PATCHVER:=7.4` added to enable 7.4 kernel builds.
- `target/linux/microchipsw/patches-7.4`
  - 19 outdated backports removed (now upstream in 7.4 or versioned backports):
    `0001-v7.2-net-phy-micrel-use-dev_err_probe.patch`,
    `0002-v7.0-phy-sparx5-serdes-make-it-selectable-for-ARCH_LAN969.patch`,
    `0003-v6.19-reset-sparx5-add-LAN969x-support.patch`,
    `0004-v7.0-dmaengine-at_xdmac-get-the-number-of-DMA-channels-fr.patch`,
    `0005-v6.19-net-sparx5-lan969x-populate-netdev-of_node.patch`,
    `0006-01-v7.1-arm64-dts-microchip-add-LAN969x-clock-header-file.patch`,
    `0007-02-v7.1-arm64-dts-microchip-add-LAN969x-support.patch`,
    `0008-03-v7.1-arm64-dts-microchip-add-EV23X71A-board.patch`,
    `0010-v7.1-hwmon-sparx5-Make-it-selectable-for-ARCH_LAN969X.patch`,
    `0011-v7.2-nvmem-lan9662-otp-add-support-for-LAN969x.patch`,
    `0012-v7.2-arm64-dts-microchip-lan969x-add-OTP-node.patch`,
    `0013-v7.3-net-sparx5-configure-TAS-port-link-speed.patch`,
    `0016-v7.3-spi-atmel-quadspi-add-LAN969x-QSPI-support.patch`,
    `0017-v7.3-arm64-dts-microchip-lan969x-add-QSPI-nodes.patch`,
    `0018-v7.4-net-sparx5-Add-registers-used-by-TAS.patch`,
    `0019-v7.4-net-sparx5-Move-TAS-link-speed-configuration-to-spar.patch`,
    `0020-v7.4-net-sparx5-Add-TAS-offload-support.patch`,
    `100-mmc-sdhci-of-at91-disable-selectively-clocks-on-pm-r.patch`,
    `104-arm64-dts-microchip-ev23x71a-enable-QSPI.patch`.
  - 6 new patches added:
    `0030-v7.5-dt-bindings-hwmon-fan-common-reject-zero-pulses-per-.patch`,
    `0031-v7.5-dt-bindings-hwmon-add-Microchip-LAN969x-fan-controll.patch`,
    `0032-v7.5-hwmon-Add-Microchip-LAN969x-fan-controller-driver.patch`,
    `0033-v7.4-arm64-dts-microchip-ev23x71a-enable-QSPI.patch`,
    `0034-v7.5-arm64-dts-microchip-lan969x-add-fan-controller.patch`,
    `106-net-sparx5-trap-STP-BPDUs-and-LLDP-frames-to-the-CPU.patch`.
  - 13 patches refreshed to apply cleanly on 7.4 against the generic backport/pending/hack set:
    `0021-net-sparx5-lan969x-stop-the-FDMA-channels-properly.patch`,
    `0022-net-sparx5-lan969x-free-the-FDMA-buffers-on-init-err.patch`,
    `0023-net-sparx5-lan969x-add-a-helper-for-setting-the-MAC-.patch`,
    `0024-net-sparx5-lan969x-pass-the-FDMA-rings-to-the-init-a.patch`,
    `0025-net-sparx5-lan969x-size-the-FDMA-buffers-from-the-po.patch`,
    `0026-net-sparx5-lan969x-add-support-for-resizing-the-FDMA.patch`,
    `0027-net-sparx5-lan969x-scale-the-queue-watermarks-with-t.patch`,
    `0028-net-sparx5-lan969x-scale-the-TAS-guard-band-with-the.patch`,
    `0029-net-sparx5-lan969x-add-support-for-changing-the-MTU.patch`,
    `101-dt-bindings-mmc-atmel-sama5d2-sdhci-add-LAN969x-comp.patch`,
    `102-mmc-sdhci-of-at91-add-LAN969x-support.patch`,
    `103-arm64-dts-microchip-lan969x-add-SDMMC-nodes.patch`,
    `105-arm64-dts-microchip-ev23x71a-enable-eMMC.patch`.

- `target/linux/microchipsw/lan969x/config-7.4`
  - 97 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

## Feed packages that need patches

The following feed packages require patches to build against Linux 7.3 on microchipsw:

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

Linux 7.3 uses `struct sockaddr_unsized *` for the socket `bind` callback.
The patch keeps the old prototype for older kernels and uses the new one on 7.3.

### netatop

Linux 7.3 removed the legacy string helpers used by the module. The patch
includes `<linux/string.h>` and replaces `strncpy` with `memcpy_and_pad()`.

### xtables-addons

Two separate API changes are handled:

- `700-kernel-7.3-string-api.patch` replaces removed `strncpy` usage.
- `701-rtsp-kernel-helper-api.patch` adapts to the new `nf_conntrack_helper`
  layout (`nfproto` / `l4proto` instead of `tuple`) and the new
  `nf_conntrack_helper_register(helper, &ptr)` signature.

## Materialising the feed patches

The `target/linux/generic/hack-7.3/*-kernel-7.3.patch` files are meta-patches.
They create the actual feed patch files listed above and must be applied once
to the OpenWrt tree:

```sh
for p in \
    target/linux/generic/hack-7.3/jool-kernel-7.3.patch \
    target/linux/generic/hack-7.3/libpfring-kernel-7.3.patch \
    target/linux/generic/hack-7.3/netatop-kernel-7.3.patch \
    target/linux/generic/hack-7.3/xtables-addons-kernel-7.3.patch; do
    patch -p1 -N < "$p" || true
done
```


