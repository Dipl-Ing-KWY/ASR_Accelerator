# Offline Navigator Linux probe kit

Functional base e39db1d. The module is a read-only identity/resource probe with exclusive, disabled IRQ reservation. The new overlay remains disabled. No userspace submit entry or live DMA allocator is included.

## Target provenance and recovery

The P3-002 historical Kbuild manifest pins Xilinx Linux **31626ef92ff11f9d3dee01926720572666fcc65a**, release **6.12.40-xilinx-g31626ef92ff1**, .config SHA-256 **486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486** and kernel Module.symvers SHA-256 **5ecd00489905f2c56a59cfa9ed4ee1b97ee5928b157de9a6d3b9be1e45b4ee96**. The ARM SDK compiler was arm-amd-linux-gnueabi GCC 13.4.0. The V05 object-only CI build used a different compiler and a different normalized config. Only the historical target config bytes are present here. [P3-002 manifest](../../P3-002/20261124-linux-staging/manifest.json) · [Archived config](../../P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz)

Recover from the offline Ubuntu PetaLinux 2025.2 VM project /home/ubuntu/navigator-sd-firstboot-r2/navigator-linux. The archived R3 module build lists build/tmp/work-shared/zynq-generic-7z020/kernel-source and a prepared output /home/ubuntu/p3-002-work/kernel-6.12.40.ufFppB. If the latter temporary directory was removed, locate kernel-build-artifacts or the linux-xlnx recipe's kernel build directory within the same project. Search the VM copy with the following commands. Match the *kernel* symbol hash, obtain the corresponding .config, generated headers, prepared Makefiles/scripts and release file. A MODPOST file from an external module output is a different artifact. If the output was discarded, rebuild virtual/kernel from the same archived project, layers, inputs and SDK in a separate output and verify these identities before packaging. modules_prepare alone cannot generate the target symbol table. [Historical module build](../../P9-T04/20261128-driver-r3/build.log) · [Original build provenance](../../P1-003/20261121-navigator-petalinux/summary.md)

    find /home/ubuntu/navigator-sd-firstboot-r2 /home/ubuntu/p3-002-work -type f -name Module.symvers -exec sha256sum {} +
    git -C "$KERNEL_SRC" rev-parse HEAD
    sha256sum "$KERNEL_OUT/.config" "$KERNEL_OUT/Module.symvers"

Recover the matching **boot-selected** image.ub from the archived SD delivery or the exact associated project images/linux output. Supply its independently recorded whole-FIT hash from the relevant boot bundle/readback manifest. The old pre-autologin backup hash 7f3e5bc08706125bc3b694c82cc8305954d410ca24df62888e2b619e4521a13c identifies only that backup. Current target FIT/DTB identity remains unresolved. A bare DTB needs its own independently established matching hash. If overlays are applied after boot, obtain the exact offline overlay set/order and audit that composition too. The base FIT alone cannot establish runtime exclusivity. [FIT history](../../P1-003/20261124-navigator-serial-autologin/summary.md)

## Run from the checkout, then from the extracted kit on the build host

    scripts/build/prepare_navigator_w0_linux.sh pack /tmp/w0-kit
    (cd /tmp/w0-kit && sha256sum -c SHA256SUMS)
    mkdir /tmp/w0-src
    tar xzf /tmp/w0-kit/w0-review.tar.gz -C /tmp/w0-src
    cd /tmp/w0-src
    scripts/build/prepare_navigator_w0_linux.sh fit "$ARCHIVED_FIT" "$TRUSTED_FIT_SHA256" /tmp/w0-fit-review
    scripts/build/prepare_navigator_w0_linux.sh module "$KERNEL_SRC" "$KERNEL_OUT" /tmp/w0-module-review

Use new output directories each time. The FIT entry selects the default configuration's named inline, uncompressed DTB and records its hash. The dt entry also accepts a directly pinned DTB. dtc, fdtoverlay and fdtget are required. Review enabled MMIO ranges and direct GIC consumers before applying the disabled overlay to an offline copy. Confirm the GIC phandle, SPI31 level-high, root cell widths and window afterwards. The scanner covers translated reg ranges and direct interrupts/interrupts-extended consumers; independently review any interrupt-map nexus, platform devices registered outside DT, active overlays and actual IRQ ownership. The kernel probe performs its own OF scan, resource reservation and exclusive IRQ request. The module entry requires the target SDK on PATH, CROSS_COMPILE and modinfo; checks exact revision/config/symbols/release, compiles just the probe, checks ARM ELF/vermagic and hashes the result.

## Evidence and gates

Run scripts/verification/test_w0_linux_pack.sh with dtc tools and host C compiler on PATH. The test packs twice, compares bytes, extracts the kit and uses its actual entry. It verifies archived config bytes, resolves the named FDT in a synthetic FIT, composes the disabled overlay, rejects a wrong FIT digest, catches an active SPI31 consumer and detects a translated register span starting eight bytes below the window. The portable owner regression checks all fourteen terminal scenarios and two identities. These are HOST results. Exact W0 target Kbuild, actual base DT composition, IRQ exit, cache visibility, and BOARD/PERF remain pending.

The existing staging close path unconditionally removes buffers via dma_free_coherent. Do not wire W0 submission into it. Before enabling transfers, the active driver must pin device, A/B/private C mappings and backing independently of fd/VMA/module teardown; retain all on unresolved timeout/error even after late IRQ. Verify matching snapshots, IRQ ACK/deassertion and handler exit before CPU ownership, with the correct streaming sync or coherent barriers. A successful review module build or disabled overlay composition gives no authority to start DMA.

### Host teardown and late response experiment (baseline 5869aa4)

The archive now includes a C++17 pthread prototype used only by the host verification entry. The anchor is allocated outside the modeled file and platform owners. Its independent job reference covers the device and all three buffers. Close and unbind run on separate threads. Their operations and retirement serialize on the process lock; the response thread never needs that lock. On the normal path retirement joins that thread before copying a device-side sentinel into the CPU view and then publishing it. A weak reference checks actual host object destruction after success.

The five schedules cover normal retirement, missing terminal witness, pending write, detach before retirement, and failed CPU acquisition. Each injects a valid-looking late or duplicate notification. In three quarantine schedules the response thread writes the backing after both external references have actually disappeared. The fourth quarantine follows a joined handler and a failed CPU acquisition. All four retain the anchor pin, keep the CPU sentinel private and reject the next generation. See lifetime-host.log. Host fixture destruction at the end is process cleanup only. A real driver needs a durable owner beyond unbind, module lifetime pinning, target DMA mapping semantics, and actual IRQ synchronization before this can be used on a device.

The operator confirmed original target Kbuild compiled the first probe object but MODPOST rejected __of_find_all_nodes and of_irq_count. The revised probe visits consumers with interrupts and interrupts-extended via of_find_node_with_property. Its own binding requires the frozen three-cell interrupts property. Pinned linux-xlnx revision 31626ef92ff11f9d3dee01926720572666fcc65a exports of_find_node_with_property and of_find_property in drivers/of/base.c and of_irq_parse_one in drivers/of/irq.c. scripts/verification/check_w0_of_exports.sh checked these source declarations and accepted/rejected complete/incomplete synthetic symbol lists. The full module build entry additionally runs this check on the pinned target Module.symvers before Kbuild. Offline DT conflict/overlap regression passed. No target MODPOST result for this revision yet. The operator separately reports ARM32 CPU/Custom Op golden smoke passed on board; manager unknown and W0 hardware identity unobserved.
