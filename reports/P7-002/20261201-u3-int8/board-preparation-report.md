# U3 BTT17 offline board preparation

Task: P7-002 / isolated U3 diagnostic, BTT17 only
State: Offline preparation complete; physical campaign remains parent-owned and NOT_RUN.
Identity: candidate 7b756b9; RTL 7dd9a19; plan 55d0b34 v2 搂7; reviewed diagnostic contract `reports/P7-002/20261201-u3-int8/board-diagnostic-contract.md` (frozen documentation commit c3934cb).
Scope: U3-only test profile, board RTL shell, ARM32 test module build, and exact T5 panel16 FCLK overlays. No production UAPI changes.

## Implementation and bound outputs

- Vivado R3 reset-fixed, post-route `AggressiveExplore`: `build/u3-board-route-r3-reset-fixed/navigator_u3_btt17_diagnostic.bit` SHA256 `8eb31e07b7a4b01381f83f47ff0ad7ad9699ed65b1f097bdae2a775e42f16a88`; XSA SHA256 `994af8a23005261b02ae4b70ba9a5850498501d0268bbdbdfe451d94c59c54b4`.
- R3 timing: 100 MHz `clk_fpga_0`, WNS +0.233 ns, WHS +0.046 ns, TNS/THS 0, no failing endpoints; route completed with 35,465/35,465 routable nets and zero routing errors. `check_timing.rpt` reports zero no-clock and unconstrained internal endpoints. DRC contains warnings only; see raw report.
- ARM32 R4 module `build/u3-arm32-btt17-r4/asr_u3_btt17_diag_test.ko`, SHA256 `6242476cc9ac3545b9a1cf111f445aa35470f35b34bc1b529ede4c565d2c1699`. Guest kernel is 6.12.40-xilinx, ARMv7 EABI5. Kbuild `W=1` completed without warnings. Test ABI remains 0x80000003; profile is `deployable=false`.
- The driver is generated from the reviewed M5 joint probe base using `scripts/build/u3_btt17_diag.patch`, SHA256 `b0530e0bc617d9ef7aaa3ff288085aa4ef62e72df322b0a817a42025810caab5`. The base source is hash-pinned by the generator. U3 flow programs/readbacks a fresh nonzero 64-bit M6 generation before START, issues RX before M6 START then TX, verifies three-way completion, actual RX BTT, exact golden/guards, M6 cycles and elapsed time, drains DMA and IRQ before ACK/reset, and quarantines buffers if stopped state is uncertain.
- Effective fixture reset is `rst_compute OR local_reset`; status reflects the effective signal. Test header now identifies idle fixture status 0xf6060300 and GPIO2 DATA at 0x08. `raw/board-route-r3-reset-fixed/reset-header-check.log` records the header/top binding and compiled static asserts.
- Frozen T5 `panel16.dtbo` base SHA256 `9845402913d659962934ddd46b1f5dcb0c88288997f048c6d540e42c17b50c3e`. New original-overlay variants assign FCLK15 at 50 MHz (restore) or 100 MHz (matched-rate test); their decoded DTS tree matches the original after removing only the assigned clock properties and corresponding fixup. Hashes and manifest are under `build/t5-original-overlay/variants/manifest.json`.
  - Restore: `panel16-fclk50.dtbo`, SHA256 `9c3e59cd6bf90a5157be759d078cb095229d530a51ca474b9b337df0426ec869`.
  - Test: `panel16-fclk100.dtbo`, SHA256 `1b0538b882b0af8e6fbe3785d3b167b53e3c56f4257b9a23cd0ef27db1323b74`.
- U3 diagnostic overlay variant also compiled with the reviewed BTT17 topology and FCLK15 100 MHz assignment: `build/u3-btt17-overlay-r3-100mhz/panel-u3-100mhz.dtbo`, SHA256 `df7086463f7cdc216a60fe674242063ecca8a5d5ea97f01aba9967c77937217e`.

## Checks and commands

- Vivado command, full logs, route reports, hashes, reset shell check, and input snapshot: `reports/P7-002/20261201-u3-int8/raw/board-route-r3-reset-fixed/`. R3 Tcl command is `scripts/build/build_navigator_u3_group_board_refine.tcl`, using the pinned 100 MHz T5 BD/profile inputs shown in `command.txt`.
- ARM32 command: `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/build/build_u3_btt17_diag.ps1 -RunId r4`. Full host/guest command, Kbuild output, source/vector hashes, module metadata and shell syntax status: `reports/P7-002/20261201-u3-int8/raw/arm32-btt17-r4/`.
- U3 runtime overlay command: `python scripts/build/generate_navigator_u3_btt17_dt.py --out build/u3-btt17-overlay-r3-100mhz --assigned-fclk-hz 100000000`, followed by `dtc.exe -@ -I dts -O dtb -o build/u3-btt17-overlay-r3-100mhz/panel-u3-100mhz.dtbo build/u3-btt17-overlay-r3-100mhz/navigator_u3_btt17_test.dts`. Logs: `reports/P7-002/20261201-u3-int8/raw/runtime-overlay-100mhz/`.
- T5 variants command: `python scripts/build/generate_t5_panel16_fclk_variants.py --base-dtbo D:/Github_Project/ASR_Accelerator-int8-u6-20261201/build/u6-live-kit-v2/panel16.dtbo --dtc dtc.exe --out build/t5-original-overlay/variants`. Manifest and compilation logs bind the exact base and variants; raw command output: `reports/P7-002/20261201-u3-int8/raw/t5-overlay-variants/`.

## Not run / remaining gates

No serial, JTAG, board access, bitstream load, GPIO access, or kernel module execution was performed by this offline task. Parent-owned live validation later reported checker PASS for `u3_live_02`: FCLK0 99,999,999 Hz, exact group/golden/guards, one MM2S and one S2MM physical IRQ, one M6 IRQ event, M6 20,732 cycles, START-to-completion readback 396,792 ns, stopped-only recovery and restore to T5 idle at 49,999,999 Hz. Full evidence is `reports/P7-002/20261201-u3-independent/board-quiet-result.json` and `u3-clocked-live-02/`; the earlier console-contaminated timing run remains preserved as `board-verbose-result.json` and `u3-clocked-live-01/`. The parent owns these live results. The 50 MHz and 100 MHz T5 overlay variants remain available for safe restore and matched-clock retests.
