# Detached SMP transfer retry

**Komma executes the retry only after confirming the old action has ended or completing an isolated session teardown, and rechecking the board is still in the same exclusive session.** The new entry point repeats the post-tail hardware gates before any DDR write. Do not rerun the FSBL or the CPU0 tail. The original qualification and last preflight logs remain intact.

| Retained live evidence in `build/w0-ram-board-preflight` | SHA-256 |
|---|---|
| `smp-preflight-2025-2.20261204-213520187.log` | `cd27904b25b84ed2f4bf4adba3b4f969e87b639368e971e38c262f360e9f565b` |
| `smp-staged.qualify.20261204-220958315.log` | `a7059b5036f2a5c4fb4fbb45182fab69b7615f0c73a6e4577bdf257e6914abbc` |
| `smp-staged.cpu0-tail.20261204-221008614.log` | `d4fe2c41aa97faa24f5e3ea83ccbb85f2d9182d4c9ab423b365d02c628227ec0` |
| `smp-staged.load.20261204-221016057.log` | `684d95d589a2aa032e3e93c3fc91863f1d5572fd4bde5f61092641f688acf54c` |

The failed load log ends at the readback-directory announcement, before the first readback file or completion marker. Unknown bytes may have reached DDR. The runner permits a fresh full overwrite only after the root's independent old-session assessment. It neither reuses a partial load nor terminates a debugger or hardware server.

Run each command separately from a standalone local PowerShell terminal. The confirmation covers old debugger/server isolation and continued exclusive cold custody with the original SD absent and no competing masters.

```powershell
python -B scripts/verification/run_w0_smp_retry.py --stage load --confirm-prior-session-cleared
```

Save the printed run path and PID. Under that run directory, `state.json` identifies the supervisor and command-wrapper processes, and `xsdb.log` prints the native XSDB PID and each chunk begin/end. `result.json` is the terminal receipt. Poll these local files across turns. Require `status=PASS`, `xsdb_exit=0`, three exact archived PA readbacks and absence of `build/w0-smp-detached/active` before advancing. A missing result is pending or uncertain. A blocked run deliberately retains the active marker and writes `abort`. Root handles recovery only after independently establishing debug/session quiescence. Expiry never licenses another write or a new turn starting a third process while one may remain active.

For the one dual-core boot, use the directory name of the completed load run as `$loadRun`. The launch supervisor verifies the earlier receipt and saved bytes and claims it once, opens the receive-only COM6 observer, then starts the pre-launch reread after the receiver reports ready. No manual second receiver is needed. The 240-second receive window covers the bounded 150-second launch/reread plus boot output. Require `status=PASS` and the matching raw UART witness in the launch directory. Then run the unchanged [separate postboot PS register clock check](summary.md) with the same boot still executing. CCF and metrology remain separate.

```powershell
python -B scripts/verification/run_w0_smp_retry.py --stage launch --load-run $loadRun --confirm-prior-session-cleared
```

The Tcl stage uses explicit Cortex `PA`, word-sized binary operations up to 32 KiB and raw byte operations for the final 1–3 bytes. Installed Vivado 2025.2 source takes the count in selected-width units and forwards exactly `count × width` bytes in its `-bin` branch, with no endian transformation. Run-34 uses 155 word transactions for zImage, then a word transaction and one byte for each of the DTB and initrd. The readback is a separate PA pass with SHA-256 and exact length checked by Tcl and independently by the Python supervisor. The pinned CPU0 A/I/F, ARM SVC, R0/R1/R2 and entry checks are preserved, as are the CPU1, clock, watchdog, DMA, ownership and halt guards. No media or PL commands are part of the retry.

Deadlines are 40 seconds without progress, 300 seconds total for load, and 150 seconds for launch XSDB. Before subsequent writes, readback operations and entry/resume, Tcl checks the absolute deadline and the supervisor's abort marker. An in-flight command can remain outstanding after a host timeout. The terminal receipt explicitly leaves hardware quiescence unconfirmed, with no automatic retry or process termination. The supervisor hashes its installed command source and normalizes only Git LF versus Windows CRLF for the pinned Tcl and UART scripts.

Host checks passed 11 Tcl cases via `python -B tests/dma/board/test_w0_smp_staged_launch.py -v`, four runner cases via `python -B tests/dma/board/test_w0_smp_retry_runner.py -v`, and four UART parser cases via `pwsh -NoProfile -File tests/dma/board/test_w0_smp_uart_receipt.ps1`. The detached-process fixture invokes a harmless Windows batch file with quoted paths. The Tcl checks use command doubles. GPT-6 Luna High independently reviewed prior source findings. Its native launcher was unavailable for a fresh read, so the supervisor rechecked the actual installed source and logs. No worker hardware, debugger, serial, VM, or SD action took place.
