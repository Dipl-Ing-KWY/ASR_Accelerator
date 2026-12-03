# Issue 20 · 100 MHz W0 boot candidate

BOARD evidence supplied by Windows: Bootgen identifies the original SD BOOT.BIN FSBL at 0x1700 for 0x18010 bytes. Within it the F8000170 masked writes at file offsets 0x1012c, 0x10aac and 0x1144c all encode 00600600. The W0 handoff encodes 00300600. With the observed 33,333,333 Hz reference and locked IO PLL ×54 this changes divisors 6×6 to 6×3. Loading a PL image alone retains the PS boot initialization. Historical U3 independently read 99,999,999 Hz with 18×1 under its assigned clock overlay. W0's previous identity test exercised the 50 MHz clock and balanced its gate reference.

## Offline build

Use the W0 board project with the approved Rev.37 XCI (SHA-256 6737f63d335455875062b01c5d5f47ebb4e955fb55204311dad88ae7120589ce). Record the Vivado version, source commit and XSA digest; pair the design with qualified DCP c41c8eae7a37d3c060a2ae284d6ed0d7811dfbfec41b44d6cf442351debb791b and raw BIN 778076dd6c026e3c8caa1c95516a2536a9e74ba05cde4f17478232bdb078a922.

    vivado -mode batch -source scripts/build/build_navigator_w0.tcl -tclargs W0_PS_HANDOFF NEW_DIR VERIFIED_XCI
    scripts/build/build_w0_fsbl100.sh NEW_DIR/w0_100mhz.xsa VERIFIED_XSA_SHA ORIGINAL_UBOOT_ELF VERIFIED_UBOOT_SHA NEW_BOOT_DIR
    scripts/build/prepare_w0_clock100_dt.sh VERIFIED_DISABLED_COMBINED_DTB NEW_DT_DIR
    scripts/verification/test_w0_clock100.sh

Build in the original isolated 2025.2 environment. Keep the original DT/FIT, SD and PetaLinux tree intact. Record Bootgen partition listing, confirm partition order and U-Boot payload against original boot chain before considering separate media. Bind candidate DT digest to the independent maintenance boot manifest. Existing identity reader pins the historical boot FDT; it must reject a different FDT until separately reviewed and pinned after boot fixups.

## Ownership and acceptance

FSBL is the only divider programmer. Linux clkc fclk-enable bit 0 adopts a running FCLK0; stop if inherited gate is closed. Audit the effective consumer tree, including devcfg which only requests ref_clk in the pinned driver. Exclude other rate owners, old assigned-clock overlays and the gate-only helper. The candidate DT keeps W0 disabled. Following isolated boot, capture PS-only values first with check_navigator_t5_fclk100.sh --w0-clock-only. Require the exact W0 mux/dividers, PLL locked and gate open, then corroborate with CCF. Preserve reset/isolation through PL programming; before GP0 access require manager operating, matching PL, level shifters, enabled GP0, released fabric reset and synchronized leaf reset under the running clock per identity-board.md. A correct divider alone cannot establish that sequence.

Physical-frequency acceptance remains open. Measure the W0 clock or a documented divided output against an independent calibrated reference; archive probe point, division, interval, uncertainty and result. Without a qualified tap this needs a separately reviewed instrumented image. Register-derived Hz, route timing and M8 cycles cannot close this gate. FCLK0 also clocks control/AXI and audio DMA/reset crossings; audio MCLK has its own sys_clk source. Preserve audio CDC-10 findings and repeat playback/control validation under the final clock before shared-system approval. W0 BOARD at 100 MHz, DMA and PERF remain blocked.
