# V06-08 private HP0 pool review recipe

The replacement configuration and placement tools are offline review tools. The real candidate remains disabled and unplaced. The reviewed maintenance DT describes Linux RAM and the route describes an HP0 DDR/LOWOCM decode aperture. The supplied artifacts lack an independently established DDR-only subset of that aperture and a complete bootloader occupancy map for the intended replacement boot. The numerical 1 GiB match therefore cannot authorize a pool.

## Intended private configuration

Generate a seed from the archived production config using the pinned decompressed hash. The helper sets the default CMA size to zero, keeps ARM/Zynq, 4 KiB pages, OF reserved-memory and the noncoherent CMA support, and requests that IOMMU, bounce/global pools, dynamic OF, FPGA reconfiguration, modules and other teardown or access paths stay disabled. The seed has a distinct marker and the config checker rejects it. A future authorized offline build must resolve Kconfig at `31626ef92ff11f9d3dee01926720572666fcc65a` and check its actual output. The checker verifies values in the input text; the future build and boot witness must establish provenance.

```sh
python scripts/build/prepare_w0_pool_config.py seed \
  reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz \
  build/host/w0-pool-recipe/maintenance.config.seed
python scripts/build/prepare_w0_pool_config.py check PATH_TO_FUTURE_RESOLVED_PRIVATE_CONFIG
```

The original private resolved `.config` was lost. The earlier [static audit build](../../../tests/dma/board/w0_static_audit/build.sh) documents intent and the [clock-only DT script](../../../scripts/build/prepare_w0_clock100_dt.sh) preserves the disabled matrix node. Their kernel and FIT workflows were left separate. This slice ran no target build.

## Placement and allocator proof

The placement check accepts the pinned effective maintenance DTB, the exact seed and an explicit schema-1 JSON plan. The plan holds `config_seed_sha256`, `hp0_ddr_allowlist`, `bootloader_exclusions`, `pool` and `pool_placement_evidence`. Intervals use integer byte offsets `start` inclusive and `end` exclusive. Each allowlist or exclusion entry carries an `evidence` object with a checkout-relative `path`, `sha256` and `statement`. The placement evidence has the same fields. Exclusion entries declare `bootloader-image` or `kernel-image` in `role`, and the plan needs both.

```sh
python scripts/verification/validate_w0_pool_dt.py \
  --dtb build/host/w0-target-arm-of-review/effective-maintenance.dtb \
  --config-seed build/host/w0-pool-recipe/maintenance.config.seed \
  --plan PATH_TO_SOURCE_BOUND_PLAN --out build/host/w0-pool-review
```

The outputs are `pool-review.json` and a diagnostic-only DTS fragment with vendor metadata. Even a passing case leaves physical placement unverified. The fragment supplies no allocator or reservation binding and does not modify the effective DT. No production placement plan is provided.

- The pinned effective DT contains the initrd reservation `[0x2f12c000,0x2ffff514)`, a disabled W0 node at `0x43c40000`, and no explicit HP0 DMA range or dedicated pool. An actual placement must fit within independent, translated DDR-only bounds after excluding LOWOCM aliases, DT reservations, exact bootloader and kernel-image occupancy, and any effective RAM restrictions.
- A future active DT must bind a dedicated pool to a single never-bound HP0 owner, without a default-pool marker or fallback to a global allocator. Hash the exact reservation and attachment path from `drivers/of/of_reserved_mem.c`, `kernel/dma/contiguous.c` for CMA or `kernel/dma/coherent.c` for a declared coherent pool, and the selected ARM allocation code alongside the replacement Kconfig, bootargs and effective tree. These inputs must prove that the pool remains exclusive and that the full rounded allocation is translatable before the first allocator call. The supplied ARM mapping code does not establish those properties or the allocator-specific alignment. The offline placement check covers 4 KiB page geometry.
- A successful offline placement report cannot admit a kernel allocation. A later authorized boot witness must bind the resolved config, kernel, effective DT, actual boot placement, DDR/OCM map and pool ownership. It must confirm the 32-bit/4 KiB noncoherent direct path and initially disabled exclusive IRQ. The previous JTAG DT evidence predates any pool.

Input archive, DT, route and seed hashes are recorded locally. The VM stayed off. Legacy remains the default. [Input hashes](input-hashes.log) · [Prior allocation policy](../20261203-v06-08-ffn3-allocation-policy/summary.md)

## Host verification

The separate Luna High implementation and verification roles ran in the same local session. Seven config fixtures and seven synthetic DT fixtures passed. The positive DT fixture emits inert review metadata. Targeted failures cover evidence and digest mismatches, geometry, unaccounted bootloader occupancy, and overlap with reserved or occupied memory. The real pinned DT and config seed with an empty placement plan returned exit 2 and created no output. The routed Tcl identity uses its LF-normalized Git contents so the precheck is reproducible with Windows line endings. [Config results](host-config.log) · [DT results](host-dt.log) · [Real-input blocked result](real-input-blocked.log)
