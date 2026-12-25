# apm821xx Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on apm821xx, and the patches used to make them work.

**Compile-tested against Linux 7.4-rc5 with these seeds:**
- `nand` — `knowngood.config`.

**Additional known-good device seeds (not compile-tested on 7.4):**
- `sata` — `knowngood2.config`.

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for apm821xx:

- `target/linux/apm821xx/Makefile`
  - `KERNEL_TESTING_PATCHVER:=7.4` added to enable 7.4 kernel builds.
- `target/linux/apm821xx/patches-7.4`
  - 25 outdated backports removed (now upstream in 7.4 or versioned backports):
    `151-v7.2-crypto-amcc-convert-irq_of_parse_and_map-to-platform.patch`,
    `152-v7.3-crypto-crypto4xx-move-ioremapping-up.patch`,
    `153-v7.3-crypto-amcc-fix-racy-teardown-with-devm_request_irq.patch`,
    `154-v7.4-crypto-crypto4xx-get-irq-and-ioremap-resource-first.patch`,
    `155-v7.4-crypto-crypto4xx-pass-core_dev-to-request_irq.patch`,
    `156-v7.4-crypto-crypto4xx-use-int-for-ppc4xx_trng_probe.patch`,
    `160-02-crypto-amcc-embed-the-device-context-and-pd_uinfo-ar.patch`,
    `160-03-crypto-amcc-allocate-the-descriptor-rings-with-dmam_.patch`,
    `160-04-crypto-amcc-convert-from-tasklet-to-BH-workqueue.patch`,
    `160-05-crypto-amcc-select-the-SoC-reset-from-the-match-data.patch`,
    `160-06-crypto-amcc-convert-the-TRNG-to-the-hwrng-read-callb.patch`,
    `160-07-crypto-amcc-tear-down-the-IRQ-BH-work-and-TRNG-with-.patch`,
    `160-09-crypto-amcc-embed-the-SAs-in-the-transform-context.patch`,
    `160-10-crypto-amcc-return-int-from-the-ring-allocation-func.patch`,
    `160-11-crypto-amcc-remove-unused-fields-macro-and-includes.patch`,
    `160-12-crypto-amcc-give-back-a-packet-s-descriptors-in-one-.patch`,
    `160-13-crypto-amcc-use-aes_check_keylen.patch`,
    `160-14-crypto-amcc-merge-the-identical-rfc3686-encrypt-and-.patch`,
    `160-18-crypto-amcc-use-the-circ_buf-helpers-for-the-rings.patch`,
    `160-19-crypto-amcc-merge-the-core-device-into-the-device-co.patch`,
    `160-20-crypto-amcc-rename-the-platform-device-to-pdev.patch`,
    `160-21-crypto-amcc-use-the-kernel-byte-order-helpers-for-ke.patch`,
    `700-net-ibm-emac-Clear-MAL-descriptors-without-memset.patch`,
    `710-net-ibm_emac-Use-napi_gro_receive-for-Rx-packets.patch`,
    `711-v7.4-net-ibm-emac-size-RX-buffers-for-the-MTU.patch`.
  - 16 new patches added:
    `160-02-crypto-amcc-embed-the-device-context-and-pd_uinfo-ar.patch`,
    `160-03-crypto-amcc-allocate-the-descriptor-rings-with-dmam_.patch`,
    `160-04-crypto-amcc-convert-from-tasklet-to-BH-workqueue.patch`,
    `160-05-crypto-amcc-select-the-SoC-reset-from-the-match-data.patch`,
    `160-06-crypto-amcc-convert-the-TRNG-to-the-hwrng-read-callb.patch`,
    `160-07-crypto-amcc-tear-down-the-IRQ-BH-work-and-TRNG-with-.patch`,
    `160-09-crypto-amcc-embed-the-SAs-in-the-transform-context.patch`,
    `160-10-crypto-amcc-return-int-from-the-ring-allocation-func.patch`,
    `160-11-crypto-amcc-remove-unused-fields-macro-and-includes.patch`,
    `160-12-crypto-amcc-give-back-a-packet-s-descriptors-in-one-.patch`,
    `160-13-crypto-amcc-use-aes_check_keylen.patch`,
    `160-14-crypto-amcc-merge-the-identical-rfc3686-encrypt-and-.patch`,
    `160-18-crypto-amcc-use-the-circ_buf-helpers-for-the-rings.patch`,
    `160-19-crypto-amcc-merge-the-core-device-into-the-device-co.patch`,
    `160-20-crypto-amcc-rename-the-platform-device-to-pdev.patch`,
    `160-21-crypto-amcc-use-the-kernel-byte-order-helpers-for-ke.patch`.
  - 11 patches refreshed to apply cleanly on 7.4 against the generic backport/pending/hack set:
    `149-v7.5-crypto-amcc-fix-scatter-ring-full-check.patch`,
    `150-02-crypto-amcc-fix-missing-DMA-memory-barriers-in-descr.patch`,
    `150-03-crypto-amcc-allocate-all-algorithm-wrappers-before-r.patch`,
    `150-04-crypto-amcc-don-t-use-memcpy-on-the-coherent-SA-and-.patch`,
    `150-05-crypto-amcc-fix-the-DMA-mappings-of-the-source-and-d.patch`,
    `150-06-crypto-amcc-fix-the-inverted-AEAD-error-ratelimit.patch`,
    `157-crypto-amcc-set-up-the-TRNG-before-registering-the-a.patch`,
    `160-01-crypto-amcc-map-the-TRNG-registers-with-devm_of_ioma.patch`,
    `301-fix-memory-map-wndr4700.patch`,
    `712-net-ibm-emac-use-page_pool-for-RX-buffers.patch`,
    `910-dma-direct-Clear-pages-before-coherent-remap.patch`.

- `target/linux/apm821xx/config-7.4`
  - 95 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

## Feed packages that need patches

The following feed packages require patches to build against Linux 7.4 on apm821xx:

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

