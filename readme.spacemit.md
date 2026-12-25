# spacemit Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on spacemit, and the patches used to make them work.
**Not compile-tested on 7.4 yet; carried over from the 7.3 migration (tested on Linux 7.3.10):**
- `k1` — `knowngood.config` (Linux 7.3.10).

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for spacemit:

The generic and spacemit patch series are carried over from the 7.3
migration and have not been compile-tested on 7.4 yet.

- `target/linux/spacemit/Makefile`
  - `KERNEL_TESTING_PATCHVER:=7.4` added to enable 7.4 kernel builds.
- `target/linux/spacemit/patches-7.4`
  - 142 outdated backports removed (now upstream in 7.4 or versioned backports):
    `0001-riscv-dts-spacemit-add-UART-pinctrl-combinations.patch`,
    `0002-riscv-dts-spacemit-enable-the-i2c8-adapter.patch`,
    `0003-riscv-dts-spacemit-define-fixed-regulators.patch`,
    `0004-riscv-dts-spacemit-define-regulator-constraints.patch`,
    `0005-riscv-dts-spacemit-enable-the-i2c2-adapter-on-BPI-F3.patch`,
    `0006-riscv-dts-spacemit-add-24c02-eeprom-on-BPI-F3.patch`,
    `0007-riscv-dts-spacemit-add-i2c-aliases-on-BPI-F3.patch`,
    `0008-net-spacemit-Avoid-Wflex-array-member-not-at-end-war.patch`,
    `0009-riscv-dts-spacemit-add-Ethernet-and-PDMA-to-OrangePi.patch`,
    `0010-driver-reset-spacemit-p1-add-driver-for-poweroff-reb.patch`,
    `0011-dt-bindings-riscv-spacemit-add-MusePi-Pro-board.patch`,
    `0012-mfd-simple-mfd-i2c-Remove-select-I2C_K1-from-MFD_SPA.patch`,
    `0013-spi-dt-bindings-fsl-qspi-support-SpacemiT-K1.patch`,
    `0014-spi-dt-bindings-fsl-qspi-add-optional-resets.patch`,
    `0015-spi-fsl-qspi-add-a-clock-disable-quirk.patch`,
    `0016-spi-fsl-qspi-introduce-sfa_size-devtype-data.patch`,
    `0017-spi-fsl-qspi-support-the-SpacemiT-K1-SoC.patch`,
    `0018-riscv-dts-spacemit-enable-K1-SoC-QSPI-on-BPI-F3.patch`,
    `0019-dt-bindings-riscv-spacemit-Add-OrangePi-R2S-board.patch`,
    `0020-riscv-dts-spacemit-reorder-i2c2-node.patch`,
    `0021-riscv-dts-spacemit-define-all-missing-I2C-controller.patch`,
    `0022-riscv-defconfig-enable-SPI_FSL_QUADSPI-as-a-module.patch`,
    `0023-clk-spacemit-fix-comment-typo.patch`,
    `0024-dt-bindings-pci-spacemit-Introduce-PCIe-host-control.patch`,
    `0025-PCI-spacemit-Add-SpacemiT-PCIe-host-driver.patch`,
    `0026-rtc-spacemit-MFD_SPACEMIT_P1-as-dependencies.patch`,
    `0027-riscv-dts-spacemit-Enable-i2c8-adapter-for-Milk-V-Ju.patch`,
    `0028-riscv-dts-spacemit-Define-fixed-regulators-for-Milk-.patch`,
    `0029-riscv-dts-spacemit-Define-the-P1-PMIC-regulators-for.patch`,
    `0030-clk-spacemit-Hide-common-clock-driver-from-user-cont.patch`,
    `0031-dt-bindings-phy-spacemit-Add-SpacemiT-PCIe-combo-PHY.patch`,
    `0032-dt-bindings-phy-spacemit-Introduce-PCIe-PHY.patch`,
    `0033-phy-spacemit-Introduce-PCIe-combo-PHY.patch`,
    `0034-riscv-dts-spacemit-Add-a-PCIe-regulator.patch`,
    `0035-riscv-dts-spacemit-PCIe-and-PHY-related-updates.patch`,
    `0036-phy-Kconfig-spacemit-add-COMMON_CLK-dependency.patch`,
    `0037-dt-bindings-phy-spacemit-add-K1-USB2-PHY.patch`,
    `0038-phy-spacemit-support-K1-USB2.0-PHY-controller.patch`,
    `0039-gpio-spacemit-Add-GPIO-support-for-K3-SoC.patch`,
    `0040-net-spacemit-Remove-broken-flow-control-support.patch`,
    `0041-dt-bindings-pinctrl-spacemit-convert-drive-strength-.patch`,
    `0042-pinctrl-spacemit-k3-add-initial-pin-support.patch`,
    `0043-pinctrl-spacemit-k3-adjust-drive-strength-and-schmit.patch`,
    `0044-dt-bindings-i2c-spacemit-add-optional-resets.patch`,
    `0045-i2c-k1-add-reset-support.patch`,
    `0046-mfd-syscon-Return-EPROBE_DEFER-if-the-syscon-is-not-.patch`,
    `0047-dt-bindings-pinctrl-spacemit-add-syscon-property.patch`,
    `0048-pinctrl-spacemit-support-I-O-power-domain-configurat.patch`,
    `0049-riscv-dts-spacemit-add-reset-property.patch`,
    `0050-riscv-dts-spacemit-sdhci-add-reset-support.patch`,
    `0051-riscv-dts-spacemit-Add-USB2-PHY-node-for-K1.patch`,
    `0052-riscv-dts-spacemit-Add-DWC3-USB-3.0-controller-node-.patch`,
    `0053-riscv-dts-spacemit-Enable-USB3.0-on-BananaPi-F3.patch`,
    `0054-riscv-dts-spacemit-k1-Add-b-ISA-extension.patch`,
    `0055-riscv-dts-spacemit-pinctrl-update-register-and-IO-po.patch`,
    `0056-riscv-dts-spacemit-Disable-ETH-PHY-sleep-mode-for-Or.patch`,
    `0057-mfd-Kconfig-Default-MFD_SPACEMIT_P1-to-m-if-ARCH_SPA.patch`,
    `0058-gpio-spacemit-k1-Use-PDR-for-pin-direction-not-SDR-C.patch`,
    `0059-dt-bindings-pinctrl-spacemit-fix-drive-strength-chec.patch`,
    `0060-net-spacemit-display-phy-driver-information.patch`,
    `0061-dt-bindings-mfd-spacemit-p1-Add-individual-regulator.patch`,
    `0062-regulator-spacemit-p1-Update-supply-names.patch`,
    `0063-dt-bindings-mmc-spacemit-sdhci-add-reset-support.patch`,
    `0064-mmc-sdhci-of-k1-add-reset-support.patch`,
    `0065-riscv-dts-spacemit-pcie-fix-missing-power-regulator.patch`,
    `0066-riscv-dts-spacemit-Update-PMIC-supply-properties-for.patch`,
    `0067-phy-k1-usb-add-disconnect-function-support.patch`,
    `0068-riscv-dts-spacemit-adapt-regulator-node-name-to-pref.patch`,
    `0069-riscv-dts-spacemit-Add-linux-pci-domain-to-PCIe-node.patch`,
    `0070-riscv-dts-spacemit-reorder-phy-nodes-for-K1.patch`,
    `0071-pinctrl-spacemit-return-ENOTSUPP-for-unsupported-pin.patch`,
    `0072-gpio-spacemit-k1-Add-set_config-callback-support.patch`,
    `0073-riscv-dts-spacemit-drop-incorrect-pinctrl-for-combo-.patch`,
    `0074-riscv-dts-spacemit-add-LEDs-for-Milk-V-Jupiter-board.patch`,
    `0075-riscv-dts-spacemit-add-24c04-eeprom-on-Milk-V-Jupite.patch`,
    `0076-riscv-dts-spacemit-add-i2c-aliases-on-Milk-V-Jupiter.patch`,
    `0077-riscv-dts-spacemit-enable-QSPI-and-add-SPI-NOR-on-Mi.patch`,
    `0078-riscv-dts-spacemit-enable-USB-3-ports-on-Milk-V-Jupi.patch`,
    `0079-riscv-dts-spacemit-enable-PCIe-ports-on-Milk-V-Jupit.patch`,
    `0080-i2c-spacemit-move-i2c_xfer_msg.patch`,
    `0081-i2c-spacemit-introduce-pio-for-k1.patch`,
    `0082-riscv-dts-spacemit-Enable-i2c8-adapter-for-OrangePi-.patch`,
    `0083-riscv-dts-spacemit-Define-the-P1-PMIC-regulators-for.patch`,
    `0084-riscv-dts-spacemit-Enable-USB3.0-PCIe-on-OrangePi-RV.patch`,
    `0085-spi-dt-bindings-add-SpacemiT-K1-SPI-support.patch`,
    `0086-spi-spacemit-introduce-SpacemiT-K1-SPI-controller-dr.patch`,
    `0087-riscv-dts-spacemit-define-a-SPI-controller-node.patch`,
    `0088-dts-riscv-spacemit-correct-32k-clock-frequency.patch`,
    `0089-riscv-dts-spacemit-enable-eMMC-for-OrangePi-RV2.patch`,
    `0090-usb-dwc3-Add-software-managed-properties-for-flatten.patch`,
    `0091-usb-dwc3-dwc3-generic-plat-Add-layerscape-dwc3-suppo.patch`,
    `0092-usb-dwc3-eic7700-Add-EIC7700-USB-driver.patch`,
    `0093-usb-dwc3-dwc3-generic-plat-spacemit-add-support-for-.patch`,
    `0094-usb-dwc3-Add-optional-VBUS-regulator-support-to-Spac.patch`,
    `0095-dt-bindings-mmc-spacemit-sdhci-add-pinctrl-support-f.patch`,
    `0096-mmc-sdhci-of-k1-enable-essential-clock-infrastructur.patch`,
    `0097-mmc-sdhci-of-k1-add-regulator-and-pinctrl-voltage-sw.patch`,
    `0098-mmc-sdhci-of-k1-add-comprehensive-SDR-tuning-support.patch`,
    `0099-riscv-dts-spacemit-k1-add-SD-card-controller-and-pin.patch`,
    `0100-riscv-dts-spacemit-k1-orangepi-rv2-add-SD-card-suppo.patch`,
    `0101-riscv-dts-spacemit-k1-bananapi-f3-add-SD-card-suppor.patch`,
    `0102-riscv-dts-spacemit-k1-musepi-pro-add-PMIC-and-power-.patch`,
    `0103-riscv-dts-spacemit-k1-musepi-pro-add-24c02-eeprom.patch`,
    `0104-riscv-dts-spacemit-k1-musepi-pro-enable-QSPI-and-add.patch`,
    `0105-riscv-dts-spacemit-k1-musepi-pro-enable-USB-3-ports.patch`,
    `0106-riscv-dts-spacemit-k1-musepi-pro-enable-PCIe-ports.patch`,
    `0107-riscv-dts-spacemit-k1-musepi-pro-set-default-console.patch`,
    `0108-riscv-dts-spacemit-enable-QSPI-for-OrangePi-RV2.patch`,
    `0109-mfd-simple-mfd-i2c-Add-a-reboot-cell-for-the-Spacemi.patch`,
    `0110-riscv-dts-spacemit-enable-USB3-on-OrangePi-R2S.patch`,
    `0111-riscv-dts-spacemit-sort-aliases-on-Milk-V-Jupiter.patch`,
    `0112-riscv-dts-spacemit-enable-eMMC-on-Milk-V-Jupiter.patch`,
    `0113-riscv-dts-spacemit-enable-SD-card-support-on-Milk-V-.patch`,
    `0114-riscv-dts-spacemit-fix-uboot-partition-offset-on-Mil.patch`,
    `0115-dt-bindings-thermal-Add-SpacemiT-K1-thermal-sensor.patch`,
    `0116-thermal-drivers-spacemit-k1-Add-thermal-sensor-suppo.patch`,
    `0117-riscv-dts-spacemit-Add-thermal-sensor-for-K1-SoC.patch`,
    `0118-riscv-dts-spacemit-k1-musepi-pro-add-SD-card-support.patch`,
    `0119-riscv-dts-spacemit-enable-PMIC-on-OrangePi-R2S.patch`,
    `0120-cpufreq-dt-platdev-Add-SpacemiT-K1-SoC-to-the-allowl.patch`,
    `0121-riscv-dts-spacemit-Add-cpu-scaling-for-K1-SoC.patch`,
    `0122-dt-bindings-riscv-spacemit-Add-Banana-Pi-BPI-CM6-com.patch`,
    `0123-riscv-dts-spacemit-k1-Add-Banana-Pi-BPI-CM6-IO-board.patch`,
    `0124-riscv-dts-spacemit-enable-PCIe-on-OrangePi-R2S.patch`,
    `0125-riscv-dts-spacemit-k1-bananapi-f3-fix-maximum-CPU-co.patch`,
    `0126-riscv-dts-spacemit-k1-milkv-jupiter-fix-maximum-CPU-.patch`,
    `0127-riscv-dts-spacemit-k1-orangepi-rv2-fix-maximum-CPU-c.patch`,
    `0128-riscv-dts-spacemit-k1-musepi-pro-fix-maximum-CPU-cor.patch`,
    `0129-riscv-dts-spacemit-k1-orangepi-r2s-fix-maximum-CPU-c.patch`,
    `0130-riscv-dts-spacemit-k1-bananapi-cm6-fix-maximum-CPU-c.patch`,
    `0131-riscv-dts-spacemit-Add-cpu-scaling-for-Milk-V-Jupite.patch`,
    `0132-thermal-drivers-spacemit-k1-Add-shutdown-action-and-.patch`,
    `0133-thermal-drivers-spacemit-Validate-clamped-trip-thres.patch`,
    `0134-riscv-dts-spacemit-sort-nodes-on-OrangePi-RV2.patch`,
    `0135-riscv-dts-spacemit-enable-onboard-eeprom-for-OrangeP.patch`,
    `0136-riscv-dts-spacemit-k1-musepi-pro-add-cpu-scaling.patch`,
    `0137-riscv-dts-spacemit-orangepi-rv2-Add-cpu-scaling-for-.patch`,
    `0138-riscv-dts-spacemit-orangepi-r2s-Add-cpu-scaling-for-.patch`,
    `0140-phy-spacemit-fix-K1-USB-2.0-PHY-Kconfig-dependencies.patch`,
    `0141-phy-spacemit-enable-K1-USB-2.0-PHY-by-default-on-ARC.patch`,
    `0142-riscv-dts-spacemit-set-ETH-MAC-from-eeprom-for-Orang.patch`,
    `0143-riscv-dts-spacemit-k1-Add-Zic64b-ISA-extension.patch`.

- `target/linux/spacemit/config-7.4`
  - 18 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

## Feed packages that need patches

The following feed packages require patches to build against Linux 7.4 on spacemit:

- **`netatop` / `kmod-netatop`**
  - Failure without patch: implicit declaration of `strncpy`; missing `<linux/string.h>`
  - Patch: `200-kernel-7.4-string-api.patch`
  - Location: `feeds/packages/admin/netatop/patches/`
- **`xtables-addons` / `kmod-nf-nathelper-rtsp`**
  - Failure without patch: removed `strncpy`; `nf_conntrack_helper.tuple` removed; new `nf_conntrack_helper_register()` signature
  - Patch: `700-kernel-7.4-string-api.patch`, `701-rtsp-kernel-helper-api.patch`
  - Location: `feeds/packages/net/xtables-addons/patches/`

### netatop

Linux 7.4 removed the legacy string helpers used by the module. The patch
includes `<linux/string.h>` and replaces `strncpy` with
`memcpy_and_pad()`.

### xtables-addons

Two separate API changes are handled:

- `700-kernel-7.4-string-api.patch` replaces removed `strncpy` usage.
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
    target/linux/generic/hack-7.4/netatop-kernel-7.4.patch \
    target/linux/generic/hack-7.4/xtables-addons-kernel-7.4.patch; do
    patch -p1 -N < "$p" || true
done
```
