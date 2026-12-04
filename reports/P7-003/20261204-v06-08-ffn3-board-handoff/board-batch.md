# W0 board verification batch

## Komma's next read-only check

Use the **current** configured cold session. Confirm exclusive debugger custody, the original SD still removed, no intervening reset/boot and no earlier target operation in flight. CPU0 is expected halted at `0xe3c8`. The checker connects once to the already-running loopback `hw_server`. It checks the cable/part, JTAG boot latch, EOS, FSBL context and mapping, reset/shifters and nominal 100 MHz. With those guards satisfied it uses one temporary `0x64`-byte read-only map on `APU` and unforced AP0 word reads for the nine W0 ID, build, config, ABI, idle and IRQ-source words. The IRQ-source check observes the idle register value.

```powershell
$out = "build/w0-board-batch-cold-$(Get-Date -Format yyyyMMdd-HHmmssfff)"
D:/Python/python.exe -B scripts/verification/run_w0_board_batch.py cold $out --confirm-exclusive-cold-jtag-sd-absent
```

The named cold groups are `session`, `boot`, `release`, `clock`, `identity`, `idle`, and `irq-source`. Repeat `--group` to select multiple groups. For an isolated recheck use a fresh output directory and append `--group irq-source`. This expands to fresh session, boot, release, clock and identity checks, then reads offset `0x60`. It skips the four idle-group reads. An `idle` value mismatch leaves `irq-source` eligible because the returned values completed their transactions and validated identity remains in scope. A release or clock mismatch prevents the dependent W0 checks. A transport exception or deadline prevents any subsequent target command.

The output directory holds `raw.log` and `receipt.json`. The console reports the wrapper PID, per-group `PASS`/`FAIL`/`SKIP`, and the receipt path. Exit `0` requires a clean receipt with zero failed groups. A timeout preserves the raw log, PID and `build/w0-board-batch.active` fence. The checker has no resume or retry switch. Komma may clear the fence only after independently establishing that the wrapper and pending hardware request have ended. It also checks the existing SMP launcher fence before connecting. Physical IRQ delivery, Linux admission and actual FFN3 submission remain separate stages.

## Saved evidence and fixtures

```powershell
D:/Python/python.exe -B scripts/verification/run_w0_board_batch.py evidence build/w0-board-batch-saved-repeat
D:/Python/python.exe -B scripts/verification/run_w0_board_batch.py fixture build/w0-board-batch-fixture-repeat --scenario idle-mismatch
D:/Python/python.exe -B tests/dma/board/test_w0_board_batch.py -v
```

Saved evidence passed four checks. `smp` reused the existing detached PA readback checker and UART parser in file-review mode. `ps-clock` matched the separate historic post-SMP register receipt. `cold-pl` matched the exact prior cold witness and its reference Tcl. `resource-dt` rechecked the actual run-40 DTB, the `<0 31 4>` resource, the HP0 windows and the `no-map` reservation at `[0x0ffc0000,0x10000000)`. The historic SMP and cold PL sessions remain distinct. File validation produces no effective Linux resource evidence.

The batch lists `linux-ccf`, `linux-irq`, and `linux-pool` as prerequisite-blocked. The exact observer module, final effective FDT, both-core and resource observations from the same boot, and the Linux exclusion report are still unavailable. `dma` is unsupported by this verifier. This matches the [run-40 resource handoff](linux-resource-review.md).

All eight batch tests passed. They exercised one connection and nine words, independent continuation after a returned mismatch, skipped dependencies, named recheck, a transport error and a timeout without retry, saved evidence and Windows quoting with an inert batch file. The cold file-only preflight also passed. No live verifier, debugger, UART or hardware was run in this increment.

| File | SHA-256 |
| --- | --- |
| `scripts/verification/run_w0_board_batch.py` | `fd4fcf1dbf965346a6a35fd8243f6d586fbcb17723c09c48ebd871f87b304a3d` |
| `scripts/verification/w0_board_readonly.tcl` | `3717b4e072988583d7fa7ffeb2561b719216785c1e257f2077cb3c051ce902a5` |
| `build/w0-board-batch-run41-evidence/receipt.json` | `0fe3bf8a8c6c15c5105b57a4b4543dafaff2e9d5dfaf181bd76dda507b89a789` |
