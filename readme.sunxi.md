# sunxi Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on sunxi, and the patches used to make them work.
**Compile-tested against Linux 7.4-rc5 with these seeds:**
- `arm926ejs` — `knowngood.config`.
- `cortexa53` — `knowngood4.config`.

**Additional known-good device seeds (not compile-tested on 7.4):**
- `cortexa8` — `knowngood2.config`.
- `cortexa7` — `knowngood3.config`.

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for sunxi:

- `target/linux/sunxi/Makefile`
  - `KERNEL_TESTING_PATCHVER:=7.4` added to enable 7.4 kernel builds.
- `target/linux/sunxi/patches-7.4`
  - 39 outdated backports removed (now upstream in 7.4 or versioned backports):
    `001-arm64-dts-allwinner-a523-Add-GMAC200-ethernet-contro.patch`,
    `002-arm64-dts-allwinner-a527-cubie-a5e-Enable-second-Eth.patch`,
    `003-arm64-dts-allwinner-t527-avaota-a1-enable-second-Eth.patch`,
    `004-arm64-dts-allwinner-t527-orangepi-4a-Enable-Ethernet.patch`,
    `005-dt-bindings-dma-allwinner-sun50i-a64-dma-Add-compati.patch`,
    `006-ASoC-dt-bindings-allwinner-sun4i-a10-i2s-Add-compati.patch`,
    `007-ASoC-dt-bindings-allwinner-sun4i-a10-spdif-Add-compa.patch`,
    `008-ASoC-sun4i-spdif-Support-SPDIF-output-on-A523-family.patch`,
    `009-arm64-dts-allwinner-a523-Add-DMA-controller-device-n.patch`,
    `010-arm64-dts-allwinner-a523-Add-device-node-for-SPDIF-b.patch`,
    `011-arm64-dts-allwinner-a523-Add-device-nodes-for-I2S-co.patch`,
    `012-arm64-dts-allwinner-a523-Add-I2S2-pins-on-PI-pin-gro.patch`,
    `013-arm64-dts-allwinner-a523-Add-SPDIF-TX-pin-on-PB-and-.patch`,
    `019-01-v6.19-spi-dt-bindings-sun6i-Add-compatibles-for-A523-s-SPI.patch`,
    `019-02-v6.19-spi-sun6i-Support-A523-s-SPI-controllers.patch`,
    `019-03-v7.0-arm64-dts-allwinner-sun55i-Add-SPI-controllers.patch`,
    `019-04-v7.0-arm64-dts-allwinner-t527-orangepi-4a-Enable-SPI-NOR-.patch`,
    `029-01-v7.1-dt-bindings-leds-sun50i-a100-Add-compatible-for-Allw.patch`,
    `029-02-v7.1-arm64-dts-allwinner-sun55i-a523-Add-LED-controller.patch`,
    `029-03-v7.1-arm64-dts-allwinner-sun55i-t527-avaota-a1-Enable-LED.patch`,
    `030-02-v7.1-arm64-dts-allwinner-sun55i-a523-Add-pinmux-for-spi0-.patch`,
    `030-03-v7.1-arm64-dts-allwinner-sun55i-t527-avaota-a1-Add-SPI-NA.patch`,
    `060-01-v7.4-net-stmmac-sun8i-reset-the-MAC-after-PHY-initializat.patch`,
    `060-net-stmmac-sun8i-reset-the-MAC-after-PHY-initializat.patch`,
    `061-v7.0-dts-allwinner-d1-add-led-controller-node.patch`,
    `107-arm64-dts-allwinner-sun55i-a523-Add-LED-controller.patch`,
    `108-arm64-dts-allwinner-sun55i-t527-avaota-a1-Enable-LED.patch`,
    `109-dt-bindings-leds-sun50i-a100-Add-compatible-for-Allw.patch`,
    `311-dts-allwinner-d1-add-led-controller-node.patch`,
    `402-spi-dt-bindings-sun6i-Add-compatibles-for-A523-s-SPI.patch`,
    `403-spi-sun6i-Support-A523-s-SPI-controllers.patch`,
    `404-arm64-dts-allwinner-sun55i-Add-SPI-controllers.patch`,
    `405-arm64-dts-allwinner-t527-orangepi-4a-Enable-SPI-NOR-.patch`,
    `406-arm64-dts-allwinner-sun55i-a523-Add-pinmux-for-spi0-.patch`,
    `407-arm64-dts-allwinner-sun55i-t527-avaota-a1-Add-SPI-NA.patch`,
    `803-riscv-dts-allwinner-d1-Add-thermal-sensor.patch`,
    `808-iommu-sunxi-add-sun55i-A523-IOMMU-driver.patch`,
    `811-mfd-Add-support-for-X-Powers-AC200.patch`,
    `813-drivers-sun55i-iommu-silence-errors.patch`.
  - 2 new patches added:
    `808-iommu-sunxi-add-sun55i-A523-IOMMU-driver.patch`,
    `813-drivers-sun55i-iommu-silence-errors.patch`.
  - 18 patches refreshed to apply cleanly on 7.4 against the generic backport/pending/hack set:
    `101-sunxi-add-bananapi-p2-zero.patch`,
    `103-thermal-drivers-sun8i-replace-devm_reset_control_get.patch`,
    `104-thermal-drivers-sun8i-get-calibration-data-from-two-.patch`,
    `105-thermal-drivers-sun8i-Add-support-for-A523-THS0-1-co.patch`,
    `106-Allwinner-A523-add-support-for-A523-THS0-1-controlle.patch`,
    `303-ARM-dts-riscv-add-uart0_pins-on-Port-E-pins.patch`,
    `304-ARM-dts-sunxi-add-support-for-MangoPI-MQDual-T113-va.patch`,
    `305-ARM-dts-add-support-for-MYIR-MYD-YT113X-boards.patch`,
    `306-ARM-dts-add-support-for-Rongpin-RP-T113-board.patch`,
    `307-ARM-dts-sunxi-add-support-for-LctechPi-PC-T113.patch`,
    `308-dts-support-uart4-on-pd.patch`,
    `309-dts-add-olimex-t113-olinuxino.patch`,
    `401-riscv-dts-allwinner-d1-Add-QSPI-pins-node-for-pinmux.patch`,
    `801-f1c100s-sram-driver.patch`,
    `802-f1c100s-watchdog-compat.patch`,
    `805-arm64-dts-allwinner-sun55i-a523-add-iommu-and-PCIe-U.patch`,
    `809-pci-sunxi-add-sun55i-PCIe-RC-and-DMA-support.patch`,
    `900-orangepi_pc2_usb_otg_to_host_key_power.patch`.

- `target/linux/sunxi/config-7.4`
  - 200 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

## Feed packages that need patches

The following feed packages require patches to build against Linux 7.4 on sunxi:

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