# qualcommax Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on qualcommax, and the patches used to make them work.
**Compile-tested against Linux 7.4-rc5 with these seeds:**
- `ipq807x` — `knowngood.config` (linksys_mx8500).
- `ipq60xx` — `knowngood2.config` (8devices_mango-dvk).

**Additional 7.4 oldconfig seeds (`CONFIG_TESTING_KERNEL=y`, device-selecting; not compile-tested on 7.4):**
- `ipq50xx` — `knowngood3.config` (avm_fritzbox-4050).

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for qualcommax:

- `target/linux/qualcommax/Makefile`
  - `KERNEL_TESTING_PATCHVER:=7.4` added to enable 7.4 kernel builds.

- `target/linux/qualcommax/patches-7.4`
  - 67 outdated backports removed (now upstream in 7.4 or versioned backports):
    `0073-v7.0-arm64-dts-qcom-ipq5018-Remove-tsens-v1-fallback-compatible.patch`,
    `0075-v7.0-arm64-dts-qcom-ipq5018-Correct-USB-DWC3-wrapper-interrupts.patch`,
    `0076-v7.2-dt-bindings-pwm-add-IPQ6018-binding.patch`,
    `0077-v7.2-pwm-Driver-for-qualcomm-ipq6018-pwm-block.patch`,
    `0078-v7.3-arm64-dts-qcom-ipq6018-add-pwm-node.patch`,
    `0079-v7.3-arm64-dts-qcom-ipq5018-add-pwm-node.patch`,
    `0080-v7.1-dt-bindings-clock-qcom-Add-CMN-PLL-support-for-IPQ6018.patch`,
    `0081-v7.1-dt-bindings-clock-qcom-Add-CMN-PLL-support-for-IPQ8074.patch`,
    `0082-v7.1-clk-qcom-ipq-cmn-pll-Add-IPQ6018-SoC-support.patch`,
    `0083-v7.1-clk-qcom-ipq-cmn-pll-Add-IPQ8074-SoC-support.patch`,
    `0084-02-Allow-CMN-PLL-bias-clocks.patch`,
    `0087-v7.2-dt-bindings-net-ethernet-phy-increase-max-clock-count-to-two.patch`,
    `0088-v7.2-dt-bindings-net-qca-ar803x-Add-clocks-for-IPQ5018-PHY.patch`,
    `0089-v7.2-net-phy-at803x-add-RX-and-TX-clock-management-for-IPQ5018-PHY.patch`,
    `0091-v6.19-dt-bindings-usb-qcom-snps-dwc3-Correct-IPQ5018-interrupts.patch`,
    `0091-v7.4-spi-spi-qpic-snand-reject-when-no-enough-OOB-space.patch`,
    `0142-arm64-dts-qcom-ipq5018-Flatten-usb-controller-node.patch`,
    `0143-arm64-dts-qcom-ipq6018-move-DR-mode-to-board-DTS.patch`,
    `0144-arm64-dts-qcom-ipq6018-Flatten-usb-controller-nodes.patch`,
    `0145-arm64-dts-qcom-ipq8074-move-DR-mode-to-board-DTS.patch`,
    `0146-arm64-dts-qcom-ipq8074-Flatten-usb-controller-nodes.patch`,
    `0152-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Refactor-ini.patch`,
    `0153-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Use-bulk-res.patch`,
    `0154-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Improve-erro.patch`,
    `0155-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Add-support-.patch`,
    `0156-arm64-dts-qcom-ipq5018-Add-USB-Super-Speed-PHY-node.patch`,
    `0157-dt-bindings-usb-qcom-snps-dwc3-Add-clocks-for-USB3-o.patch`,
    `0158-arm64-dts-qcom-ipq5018-Add-clocks-required-for-USB3-.patch`,
    `0159-arm64-dts-qcom-ipq5018-Add-Super-Speed-UNIPHY-to-USB.patch`,
    `0160-dt-bindings-power-qcom-cpr4-take-the-fusing-revision-on-IPQ8074.patch`,
    `0161-arm64-dts-qcom-ipq8074-pass-the-CPR-fusing-revision-to-CPRv4.patch`,
    `0162-pmdomain-qcom-cpr4-keep-target-quotients-monotonic-per-ring-oscillator.patch`,
    `0163-pmdomain-qcom-cpr4-handle-a-fuse-corner-with-a-lower-quotient.patch`,
    `0164-pmdomain-qcom-cpr4-start-at-the-corner-that-covers-the-boot-rate.patch`,
    `0165-pmdomain-qcom-cpr4-fix-the-debugfs-file-before-the-CPUs-attach.patch`,
    `0166-pmdomain-qcom-cpr4-apply-the-IPQ8074-fuse-voltage-adjustments.patch`,
    `0167-pmdomain-qcom-cpr4-interpolate-corners-between-fuse-corners.patch`,
    `0168-pmdomain-qcom-cpr4-bound-IPQ8074-corners-by-their-open-loop-voltage.patch`,
    `0169-pmdomain-qcom-cpr4-keep-the-ring-oscillators-of-other-corners-masked.patch`,
    `0170-pmdomain-qcom-cpr4-NACK-an-interrupt-that-did-not-move-the-rail.patch`,
    `0171-pmdomain-qcom-cpr4-do-not-program-the-hardware-closed-loop-settings.patch`,
    `0172-pmdomain-qcom-cpr4-let-the-IPQ8074-loop-raise-the-rail-again.patch`,
    `0173-dt-bindings-power-qcom-cpr4-add-the-IPQ8074-NPU-rail.patch`,
    `0174-pmdomain-qcom-cpr4-add-an-open-loop-mode.patch`,
    `0175-pmdomain-qcom-cpr4-add-the-IPQ8074-NPU-rail.patch`,
    `0176-pmdomain-qcom-cpr4-drop-the-open-loop-cold-margin-when-warm.patch`,
    `0177-arm64-dts-qcom-ipq8074-add-the-NPU-rail-power-domain.patch`,
    `0178-pmdomain-qcom-cpr4-keep-fused-voltages-monotonic-before-the-clamp.patch`,
    `0179-pmdomain-qcom-cpr4-keep-each-corner-closed-loop-voltage.patch`,
    `0180-pmdomain-qcom-cpr4-select-ring-oscillator-7-on-IPQ6018-revision-1.patch`,
    `0181-pmdomain-qcom-cpr4-use-QCA-IPQ6018-corner-floors.patch`,
    `0182-dt-bindings-power-qcom-cpr4-add-the-CPR-mode-register.patch`,
    `0183-pmdomain-qcom-cpr4-honour-the-CPR-mode-of-the-boot-firmware.patch`,
    `0184-mailbox-tmelite-qmp-Introduce-TMEL-QMP-mailbox-driver.patch`,
    `0186-arm64-dts-qcom-ipq6018-ipq8074-pass-the-CPR-mode-register-to-CPRv4.patch`,
    `0187-pmdomain-qcom-cpr4-round-the-open-loop-voltage-once-after-interpolation.patch`,
    `0188-pmdomain-qcom-cpr4-let-the-loop-cross-the-APM-threshold.patch`,
    `0190-pmdomain-qcom-cpr4-interpolate-the-target-quotients-as-QCA-does.patch`,
    `0191-pmdomain-qcom-cpr4-use-the-lower-fuse-corner-adjustment-at-an-RO-change.patch`,
    `0192-pmdomain-qcom-cpr4-compute-IPQ6018-corners-at-QCA-corner-frequencies.patch`,
    `0305-pinctrl-qcom-IPQ5018-update-pwm-groups.patch`,
    `0811-remoteproc-qcom-wcss-sec-enable-qdss-clock.patch`,
    `0812-remoteproc-qcom-wcss-sec-add-ipq6018-support.patch`,
    `0830-soc-qcom-smp2p-fix-rproc-restart-handle.patch`,
    `0917-clk-qcom-gcc-ipq6018-mark-gcc_xo_clk_src-as-critical.patch`,
    `0918-clk-qcom-gcc-ipq6018-keep-port-5-on-uniphy1-at-SGMII-rates.patch`,
    `0921-clk-qcom-gcc-ipq8074-add-uniphy1-sgmii-rates-for-port5.patch`.
  - 54 new patches added:
    `0083-v7.5-dt-bindings-clocks-qcom-gcc-ipq8074-Allow-CMN-PLL-bias-clocks.patch`,
    `0095-v7.5-arm64-dts-qcom-ipq5018-Flatten-usb-controller-node.patch`,
    `0096-v7.5-arm64-dts-qcom-ipq6018-move-DR-mode-to-board-DTS.patch`,
    `0097-v7.5-arm64-dts-qcom-ipq6018-Flatten-usb-controller-nodes.patch`,
    `0098-v7.5-arm64-dts-qcom-ipq8074-move-DR-mode-to-board-DTS.patch`,
    `0099-v7.5-arm64-dts-qcom-ipq8074-Flatten-usb-controller-nodes.patch`,
    `0149-mailbox-tmelite-qmp-Introduce-TMEL-QMP-mailbox-driver.patch`,
    `0152-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Remove-unuse.patch`,
    `0153-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Drop-unused.patch`,
    `0154-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Refactor-ini.patch`,
    `0155-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Use-bulk-res.patch`,
    `0156-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Assert-reset.patch`,
    `0157-phy-qualcomm-qcom-uniphy-pcie-usb3-28lp-Add-support.patch`,
    `0158-arm64-dts-qcom-ipq5018-Add-USB-Super-Speed-PHY-node.patch`,
    `0159-dt-bindings-usb-qcom-snps-dwc3-Add-clocks-for-USB3-o.patch`,
    `0160-arm64-dts-qcom-ipq5018-Add-clocks-required-for-USB3.patch`,
    `0161-arm64-dts-qcom-ipq5018-Add-Super-Speed-UNIPHY-to-USB.patch`,
    `0162-dt-bindings-power-qcom-cpr4-take-the-fusing-revision-on-IPQ8074.patch`,
    `0163-arm64-dts-qcom-ipq8074-pass-the-CPR-fusing-revision-to-CPRv4.patch`,
    `0164-pmdomain-qcom-cpr4-keep-target-quotients-monotonic-per-ring-oscillator.patch`,
    `0165-pmdomain-qcom-cpr4-handle-a-fuse-corner-with-a-lower-quotient.patch`,
    `0166-pmdomain-qcom-cpr4-start-at-the-corner-that-covers-the-boot-rate.patch`,
    `0167-pmdomain-qcom-cpr4-fix-the-debugfs-file-before-the-CPUs-attach.patch`,
    `0168-pmdomain-qcom-cpr4-apply-the-IPQ8074-fuse-voltage-adjustments.patch`,
    `0169-pmdomain-qcom-cpr4-interpolate-corners-between-fuse-corners.patch`,
    `0170-pmdomain-qcom-cpr4-bound-IPQ8074-corners-by-their-open-loop-voltage.patch`,
    `0171-pmdomain-qcom-cpr4-keep-the-ring-oscillators-of-other-corners-masked.patch`,
    `0172-pmdomain-qcom-cpr4-NACK-an-interrupt-that-did-not-move-the-rail.patch`,
    `0173-pmdomain-qcom-cpr4-do-not-program-the-hardware-closed-loop-settings.patch`,
    `0174-pmdomain-qcom-cpr4-let-the-IPQ8074-loop-raise-the-rail-again.patch`,
    `0175-dt-bindings-power-qcom-cpr4-add-the-IPQ8074-NPU-rail.patch`,
    `0176-pmdomain-qcom-cpr4-add-an-open-loop-mode.patch`,
    `0177-pmdomain-qcom-cpr4-add-the-IPQ8074-NPU-rail.patch`,
    `0178-pmdomain-qcom-cpr4-drop-the-open-loop-cold-margin-when-warm.patch`,
    `0179-arm64-dts-qcom-ipq8074-add-the-NPU-rail-power-domain.patch`,
    `0180-pmdomain-qcom-cpr4-keep-fused-voltages-monotonic-before-the-clamp.patch`,
    `0181-pmdomain-qcom-cpr4-keep-each-corner-closed-loop-voltage.patch`,
    `0182-pmdomain-qcom-cpr4-select-ring-oscillator-7-on-IPQ6018-revision-1.patch`,
    `0183-pmdomain-qcom-cpr4-use-QCA-IPQ6018-corner-floors.patch`,
    `0184-dt-bindings-power-qcom-cpr4-add-the-CPR-mode-register.patch`,
    `0186-pmdomain-qcom-cpr4-honour-the-CPR-mode-of-the-boot-firmware.patch`,
    `0187-arm64-dts-qcom-ipq6018-ipq8074-pass-the-CPR-mode-register-to-CPRv4.patch`,
    `0188-pmdomain-qcom-cpr4-round-the-open-loop-voltage-once-after-interpolation.patch`,
    `0190-pmdomain-qcom-cpr4-let-the-loop-cross-the-APM-threshold.patch`,
    `0191-pmdomain-qcom-cpr4-interpolate-the-target-quotients-as-QCA-does.patch`,
    `0192-pmdomain-qcom-cpr4-use-the-lower-fuse-corner-adjustment-at-an-RO-change.patch`,
    `0193-pmdomain-qcom-cpr4-compute-IPQ6018-corners-at-QCA-corner-frequencies.patch`,
    `0802-dt-bindings-remoteproc-qcom-multipd-add-IPQ5018.patch`,
    `0821-remoteproc-qcom-wcss-sec-enable-qdss-clock.patch`,
    `0822-remoteproc-qcom-wcss-sec-add-ipq6018-support.patch`,
    `0830-soc-qcom-smp2p-kick-WCSS-after-restart-when-requested.patch`,
    `0831-dt-bindings-soc-qcom-smp2p-document-WCSS-restart-kick.patch`,
    `0921-clk-qcom-gcc-ipq8074-keep-port-5-on-uniphy1-at-SGMII-rates.patch`,
    `0922-clk-qcom-gcc-ipq6018-keep-port-5-on-uniphy1-at-SGMII-rates.patch`.
  - 54 patches refreshed to apply cleanly on 7.4 against the generic backport/pending/hack set:
    `0084-01-Correct-IPQ8074-NSS-NoC-rate.patch`,
    `0103-pwm-ipq-fix-period-calculation.patch`,
    `0121-pmdomain-qcom-add-CPRv4-power-domain-driver.patch`,
    `0122-pmdomain-qcom-cpr4-add-IPQ8074-APSS-support.patch`,
    `0123-cpufreq-qcom-attach-IPQ8074-CPUs-to-CPRv4-domain.patch`,
    `0125-arm64-dts-qcom-ipq8074-add-APSS-CPRv4-and-OPPs.patch`,
    `0130-arm64-dts-qcom-ipq8074-add-secure-WCSS-remoteproc.patch`,
    `0131-arm64-dts-ipq8074-Add-WLAN-node.patch`,
    `0133-pmdomain-qcom-add-IPQ6018-APSS-CPRv4-support.patch`,
    `0134-cpufreq-qcom-attach-CPRv4-domain-for-IPQ6018.patch`,
    `0135-arm64-dts-qcom-ipq6018-add-APSS-CPRv4.patch`,
    `0140-usb-dwc3-core-Allow-glue-layer-to-pass-reference-clo.patch`,
    `0141-usb-dwc3-qcom-Add-support-for-selecting-UTMI-as-refe.patch`,
    `0145-arm64-dts-qcom-ipq6018-add-uniphy-clocks-to-gcc.patch`,
    `0147-arm64-dts-qcom-ipq8074-add-uniphy-clocks-to-gcc.patch`,
    `0148-arm64-dts-qcom-ipq6018-add-CMN-PLL-clocks-to-GCC.patch`,
    `0150-dt-bindings-phy-qcom-ipq5332-uniphy-pcie-Document-th.patch`,
    `0151-phy-qualcomm-qcom-uniphy-pcie-28lp-Convert-to-PCIe-U.patch`,
    `0185-firmware-qcom_scm-ipq5332-add-support-to-pass-metadata-size.patch`,
    `0189-arm64-dts-qcom-ipq5018-add-nodes-to-bringup-q6.patch`,
    `0314-spi-spi-gpio-Implement-spidelay-when-requested-bit-r.patch`,
    `0400-mtd-rawnand-add-support-for-TH58NYG3S0HBAI4.patch`,
    `0411-mtd-rawnand-qpic-only-support-max-4-bytes-ID.patch`,
    `0412-mtd-spinand-qpic-only-support-max-4-bytes-ID.patch`,
    `0422-spi-spi-qpic-snand-pick-default-ECC-settings-based-o.patch`,
    `0721-clk-gcc-ipq5018-remove-the-unsupported-clk-combinati.patch`,
    `0723-clk-qcom-gcc-ipq5018-fix-uniphy-soft-reset-issue.patch`,
    `0724-clk-qcom-gcc-ipq5018-fix-swapped-MDIO-clocks-and-resets.patch`,
    `0803-firmware-qcom_scm-ipq5332-add-msa-lock-unlock-suppor.patch`,
    `0804-remoteproc-qcom-q6v5-Add-multipd-interrupts-support.patch`,
    `0805-remoteproc-qcom-Add-Hexagon-based-multipd-rproc-driv.patch`,
    `0806-rproc-qcom_q6v5_mpd-split-q6_wcss-to-rootpd-and-user.patch`,
    `0807-remoteproc-qcom_q6v5_mpd-fix-incorrent-use-of-rproc-.patch`,
    `0809-remoteproc-qcom-wcss-sec-enable-PRNG-clock.patch`,
    `0810-remoteproc-qcom-wcss-sec-add-ipq8074-compatible.patch`,
    `0811-firmware-qcom_scm-support-MPD.patch`,
    `0812-soc-qcom-mdt_loader-support-MPD.patch`,
    `0813-remoteproc-qcom_q6v5_mpd-enable-clocks.patch`,
    `0814-remoteproc-qcom_q6v5_mpd-support-ipq5018.patch`,
    `0815-remoteproc-qcom_q6v5_mpd-add-support-for-passing-v1-bootargs.patch`,
    `0816-arm64-dts-qcom-ipq5018-add-wifi-support.patch`,
    `0818-remoteproc-qcom_q6v5_mpd-skip-MSA-lock-for-internal-radio.patch`,
    `0819-remoteproc-qcom-wcss-sec-don-t-hold-recovery-for-a-coredump.patch`,
    `0820-dt-bindings-net-wireless-ath11k-add-bindings-for-QCN6122.patch`,
    `0842-arm64-dts-qcom-ipq5018-add-uniphy-node.patch`,
    `0905-arm64-dts-qcom-ipq6018-use-secure-WCSS-remoteproc.patch`,
    `0906-arm64-dts-qcom-ipq6018-add-wifi-node.patch`,
    `0911-arm64-cmdline-replacement.patch`,
    `0920-clk-add-clk_hw_recalc_rate-to-trigger-HW-clk-rate-re.patch`,
    `0951-net-pcs-Enable-for-QCA-UNIPHY-PCS-driver.patch`,
    `0953-net-ethernet-qca-add-EDMA.patch`,
    `0954-net-stmmac-Introduce-Qualcomm-IPQ5018-DWMAC-driver.patch`,
    `0955-net-dsa-tag_qca-add-a-variant-behind-an-ethertype.patch`,
    `0956-net-dsa-qca8k-support-the-qca-etype-tagging-protocol.patch`.

- `target/linux/qualcommax/files/drivers/net/ethernet/qualcomm/qca_ppe_scheduler.c`
  - Updated to the 7.4 devlink parameter API: `ppe_shaper_get()` takes a
    trailing `struct netlink_ext_ack *extack`, and `ppe_shaper_validate()`
    receives `union devlink_param_value *val` by pointer.

- `target/linux/qualcommax/config-7.4`
  - 385 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

## Feed packages that need patches

The following feed packages require patches to build against Linux 7.4 on qualcommax:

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
  - Patch: `200-kernel-7.4-string-api.patch`
  - Location: `feeds/packages/admin/netatop/patches/`

- **`xtables-addons` / `kmod-nf-nathelper-rtsp`**
  - Failure without patch: removed `strncpy`; `nf_conntrack_helper.tuple` removed; new `nf_conntrack_helper_register()` signature
  - Patch: `700-kernel-7.4-string-api.patch`, `701-rtsp-kernel-helper-api.patch`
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
    target/linux/generic/hack-7.4/jool-kernel-7.4.patch \
    target/linux/generic/hack-7.4/libpfring-kernel-7.4.patch \
    target/linux/generic/hack-7.4/netatop-kernel-7.4.patch \
    target/linux/generic/hack-7.4/xtables-addons-kernel-7.4.patch; do
    patch -p1 -N < "$p" || true
done
```