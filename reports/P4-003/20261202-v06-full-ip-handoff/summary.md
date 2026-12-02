# Bidirectional XSim handoff

The ZIP contains complete files for extraction over a fresh isolated 33a63df source tree or the verified input-only simulation copy. Verify the archive and its seven members using manifest.json. Retain the already verified baseline reader, loader, cache and three compute sources. Use the existing six real HEX files and a fresh copy of the matched matrix_mover project (Vivado Win64 2025.2 build 6299465, DataMover 5.1 Rev.37). Run from the repository root:

    vivado -mode batch -source scripts/verification/xsim_matrix_projection_input.tcl -tclargs <xpr> <matching.veo> <absolute-fixtures-directory> private_c

The last argument selects both generated channels. The bench uses physical AW addresses, accepted WDATA/WSTRB and WLAST to update private C. Every word must be written once and match the independent row-major Golden. A single-outstanding AXI slave delays the final BVALID for 32 clocks after physical WLAST. Both jobs require 390 successful command statuses. The third job changes generation during the last physical B delay, allows the B handshake and checks quarantine and suppressed DONE. Require process exit 0, passed=1, two REAL_IP_PRIVATE_C markers and REAL_IP_LATE_B_QUARANTINED. Archive original xsim.log plus Vivado log, source hashes and per-job AW/B counts. Input-only mode still takes three arguments.

Cloud Verilator executed the same generated binding and AXI scoreboard with a locally constructed functional MM2S/S2MM pin stub. The independent behavioral PS-owner regression also passed. These runs exercise testbench wiring and branch behavior. Vivado compile/elaboration and vendor-IP behavior remain pending. The earlier verified 288-byte extent had a different scope.

Board access alone cannot supply the experimental register/IRQ integration, target kernel DMA lifetime/cache implementation, matching routed BD/DT/bitstream, model/profile identity and actual clock readback. Follow the V06-08 readiness checklist before authorizing this profile to submit jobs. No deployment selection changed.

The Windows operator independently completed the earlier input-only XSim regression (fcabb37); see the V06-03 manifest. Full bidirectional vendor-IP verification remains pending. Read-only JTAG enumerated xc7z020 and two running Cortex-A9 cores. This establishes connectivity only. No programming, board workload or performance measurement was reported.

Windows follow-up on bc903cc: xvlog and xvhdl completed; xelab exited 1 during top elaboration before snapshot/glbl, without an explicit HDL error. No full-C testcase ran. An independent bench-only diagnostic replaces the per-word seen-array clear with a single packed vector clear and two-bit beat write. A cloud functional pin stub exercised the same positive/negative assertions. Whether this changes the Win64 elaborator outcome is unresolved; retain the original failing input for attribution.

## Independent Windows full-C result

The original bc903cc bench hit native xelab heap corruption (-1073740940). The successful variant uses a 3072-bit physical-beat bitmap and compares each 64-bit W handshake directly with both addressed INT32 Golden words. Snapshot and simulation completed on the pinned IP, exit 0, passed=1 at 2621300 ns. OUT and FFN3 each matched 6144 words, with 576 AW/B bursts, 390 successful command statuses, 12 short commands and 24576 physical bytes. Final B was withheld 32 clocks. The third generation stayed quarantined after the late B handshake. Per-job model cycles and exact original/final log hashes are in the manifest. This supersedes the earlier pending status. The earlier 2c84e94 word bitmap was a separate diagnostic.

To reproduce the byte-exact Windows pair at bc903cc, apply windows-online.patch at that commit. The current tree retains its later AXI-Lite test branches, so its top testbench hash differs; the scoreboard file itself is byte-identical. Cloud reran the online comparison with a functional pin stub. Windows supplies the vendor-IP evidence; no board result is inferred.
