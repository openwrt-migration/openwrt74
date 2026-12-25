# exynos Linux 7.4 build notes

This file documents the out-of-tree packages that do not build against
Linux 7.4 on exynos, and the patches used to make them work.
**Not compile-tested on 7.4 yet; carried over from the 7.3 migration (tested on Linux 7.3.10):**
- `cortexa9` — `knowngood.config` (Linux 7.3.10).

## Kernel and target prerequisites

The following target changes were made to enable a Linux 7.4 build for exynos:

- `target/linux/exynos/patches-7.4`

- `target/linux/exynos/config-7.4`
  - 1 new defaults appended to config-7.4 (unique `CONFIG_*` symbols added in 4/4).

## Out-of-tree packages that do not build against Linux 7.4

None observed: no out-of-tree package failures were seen during the 7.4
migration for exynos.

## Feed packages that need patches

None observed for exynos during this migration.

## Materialising the feed patches

The `7.4 feed fixes` commit materialises feed patches into
`feeds/packages/**` for the packages that need them. Run
`scripts/feeds update packages && scripts/feeds install -a` before
building; the feed patches apply on `feeds/packages` checkout.
