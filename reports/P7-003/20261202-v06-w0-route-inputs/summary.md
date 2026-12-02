# Experimental Navigator W0 route inputs

Starting commit 72ae013. This entry reconstructs the archived Navigator playback BD in a fresh project and replaces its legacy matrix DMA. The existing MIC and playback top uses a new compile-time branch only in this route entry. The W0 engine instantiates matrix_w0_mmio and the 16×16 INT8 M8 with 12 DSP rows. M8 consumes the accepted vector, returns result and tile retirement, receives controller cancellation and feeds faults back to the controller. Both mover error lines feed the controller fault input. The legacy GPIO has a zero status and no control over W0 reset.

From the repository root, Python 3 on PATH:

    python scripts/verification/check_navigator_w0.py
    vivado -mode batch -source scripts/build/build_navigator_w0.tcl -tclargs W0_ROUTE_ONLY <new-directory> <verified-matrix_mover.xci>

Use Vivado 2025.2 build 6299465 on xc7z020clg400-2. The entry checks the exact input XCI hash, imports a copy in a temporary reference project, creates a dedicated BD DataMover, and compares catalog revision and CONFIG.c_* properties after validation. It does not reuse Simple DMA configuration to infer mover settings. The original IP and legacy projects/boot files stay outside the build. The intended outputs include a BD Tcl, routed checkpoint, timing (including unconstrained paths), utilization, route, DRC and CDC reports. A completed route alone does not close timing/coverage or board gates.

## Vendor checks still outstanding

- The GP0 interconnect must present full addresses to M6_AXI. The new mapping is 0x43c40000/64 KiB. Legacy M6 and matrix DMA addresses must disappear. GP audio/tx DMA and GPIO mappings must survive relocation of the final TX GPIO interconnect slot to the vacated slot 0.
- joint_irq exclusively drives concat In2, historically DT SPI31 level-high. Vacated In0/In1 are tied low; MIC In3 and playback In4 stay connected. A matching W0 DT must replace the legacy matrix overlay so SPI31 has one software owner.
- Mover MM2S/S2MM use data_axi S00/S01 to HP0 only; audio capture/playback retain HP1. Verify 64-bit data and 32-bit addresses, both DDR spaces [0,0x40000000), FCLK0 at 100 MHz across MM, stream and CMD/STS, and synchronous active-low peripheral resets. Unrecognized input/reset pins stop the build for inspection.
- Verify the generated external AXIS pin names/widths (72-bit CMD, 8-bit STS with keep/last, 64-bit payloads), and the two mover error outputs. Review synthesis warnings, complete route, WNS/WHS >=0, TNS/THS=0, no unconstrained functional paths, legal resources and DSP <=192.
- Physical programming, boot packaging, target driver/kernel/Module.symvers, IRQ/cache/lease ownership and paired BOARD/PERF remain outside this run.

HOST checks passed on the archived BD, legacy DT, profile and 21-source inventory. Both legacy top preprocessor variants have identical tokens to 72ae013. Verilator lint elaborated the new W0 engine down through M8 and the register/transport RTL. Strict Icarus elaboration with the route file list resolved all non-vendor modules; unresolved leaves were navigator_ps, es8388_smoke_clock, IBUF, BUFG and xpm_fifo_async. These static checks do not validate live BD object names, catalog properties, vendor DRC or routing. Cloud has neither Vivado nor the operator's original XCI.

### Windows BD audit, pending route

The Windows operator reports that c874614 ran validate_bd_design and the owner/address audit. Property comparison then stopped at CONFIG.c_dummy. Across the reference CONFIG.c_* properties, only c_dummy differed (standalone 0, BD 1). Both c_s2mm_include_sf values were true. The installed AMD BD propagation Tcl copies SF into the hidden dummy and restores SF from it when widths are equal.

The Windows scratch revision allows only that exact pair with SF true on both sides and compares every other reference property. It sets only slave AXIS properties and checks both command interfaces for 9 bytes without KEEP/LAST and both status interfaces for 1 byte with KEEP/LAST after propagation. The read-only status warnings cleared. AXI USER width warnings still require review. The scratch source and final route report are pending reconciliation. This evidence adds no target driver, BOARD or PERF result.
