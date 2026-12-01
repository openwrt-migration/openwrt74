# ath79 Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on ath79, and the patches used to make them work.
**Compile-tested against Linux 7.4-rc5 with these seeds:**
- `generic` — `knowngood.config`.

**Additional known-good device seeds (not compile-tested on 7.4):**
- `mikrotik` — `knowngood2.config`.
- `nand` — `knowngood3.config`.
- `tiny` — `knowngood4.config`.

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for ath79:

- `target/linux/ath79/Makefile`
  - `KERNEL_TESTING_PATCHVER:=7.4` added to enable 7.4 kernel builds.

- `target/linux/ath79/patches-7.4`
  - 8 outdated backports removed (now upstream in 7.4 or versioned backports):
    `010-MIPS-ath79-remove-dead-symbols.patch`,
    `020-pci.patch`,
    `340-register_gpio_driver_earlier.patch`,
    `361-MIPS-ath79-apply-the-QCA956x-timer-workaround-in-setup.patch`,
    `362-MIPS-ath79-move-the-bootstrap-reference-clock-to-setup.patch`,
    `363-dt-bindings-clock-ath79-add-the-UART1-and-PCIe-PLL-clocks.patch`,
    `364-clk-add-a-driver-for-the-ath79-PLL-controller.patch`,
    `365-MIPS-ath79-remove-the-old-clock-code.patch`.
  - 9 new patches added:
    `311-MIPS-pci-ar71xx-convert-to-OF.patch`,
    `313-MIPS-pci-ar724x-convert-to-OF.patch`,
    `314-MIPS-ath79-remove-irq-code-from-pci.patch`,
    `315-MIPS-pci-ar724x-add-QCA9550-reset-sequence.patch`,
    `317-MIPS-pci-ar724x-clear-power-down-of-pll-on-AR934x.patch`,
    `318-MIPS-pci-ar724x-deassert-the-reset-of-PCIe-endpoint.patch`,
    `360-MIPS-ath79-export-UART1-reference-clock.patch`,
    `810-ath79-ignore-the-abused-interrupt-map-on-pcie-node.patch`,
    `999-mips-decompress-stringop-overread.patch`.
  - 16 patches refreshed to apply cleanly on 7.4 against the generic backport/pending/hack set:
    `100-reset-ath79-read-back-reset-register.patch`,
    `101-reset-ath79-reset-ETH-switch-for-AR9344.patch`,
    `316-MIPS-ath79-swizzle-pci-address-for-ar71xx.patch`,
    `330-missing-registers.patch`,
    `331-MIPS-ath79-add-missing-QCA955x-GMAC-registers.patch`,
    `332-ath79-sgmii-config.patch`,
    `341-wifi-ath9k-always-register-system-gpios.patch`,
    `370-MIPS-ath79-sanitize-symbols.patch`,
    `400-mtd-nor-support-mtd-name-from-device-tree.patch`,
    `450-mtd-spi-nor-macronix-locking-support-for-mx25l64-ser.patch`,
    `700-phy-add-ath79-usb-phys.patch`,
    `701-usb-add-more-OF-quirk-properties.patch`,
    `800-leds-add-reset-controller-based-driver.patch`,
    `900-unaligned_access_hacks.patch`,
    `910-mikrotik-rb4xx.patch`,
    `911-mikrotik-rb91x.patch`.

- `target/linux/ath79/config-7.4`
  - 87 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

## Feed packages that need patches

The following feed packages require patches to build against Linux 7.4 on ath79:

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

Linux 7.4 uses `struct sockaddr_unsized *` for the socket `bind`
callback. The patch keeps the old prototype for older kernels and uses
the new one on 7.4.

### netatop

Linux 7.4 removed the legacy string helpers used by the module. The patch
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

