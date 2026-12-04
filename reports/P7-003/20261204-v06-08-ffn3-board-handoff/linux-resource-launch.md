# One guarded W0 SMP resource boot

**Already executed.** The current RAM Linux session and its read-only results are recorded in the [saved console review](linux-resource-console.md). This launch procedure is retained as provenance for that run.

**Komma only, after reviewing the diff.** Use the current cold session with the pinned PL configuration in place, CPU0 halted at `0xe3c8`, JTAG selected and SD absent. Confirm the same uninterrupted custody as the saved cold release and seven-group batch, the exact FSBL as the only executed payload, no competing owner, debugger, PCAP request or other masters, and exclusive use of `[0x08000000,0x10000000)`. A history gap or prior pending debugger request stops this procedure. The worker does not reset or program PL and makes no debugger change to CPU1. Linux handles the normal secondary-core release.

```powershell
D:/Python/python.exe -B scripts/verification/run_w0_resource_target.py --confirm-current-exclusive-ddr-jtag-no-sd
```

The command returns a detached PID and one directory under `build/w0-smp-detached`. Monitor `state.json`, `xsdb.log` and `uart.log` there. The final verdict is `result.json`. A complete Linux observation also produces `resources.json` with individual SMP, raw FDT, CCF, IRQ and DDR results. The following diagnostic command only reads saved files.

```powershell
D:/Python/python.exe -B scripts/verification/run_w0_resource_target.py --inspect-run $runId
```

The host pins both cold-batch files, the cold-release receipt, routed bitstream, existing checked debugger sources and exact [run-42 manifest](linux-resource-boot.md). The worker opens the receive-only COM6 reader first and requires its ready marker. One unforced XSDB connection on the existing loopback server checks all seven current cold groups and all nine W0 words. It then applies the original CPU0/SCU/DDR/watchdog/PL330/PCAP gate before changing CPU0. The earlier unconfigured witness read `DEVCFG STATUS 0x40000a30` from `0xf8007014`. The cold release and batch recorded `INT_STS` at `0xf800700c`, so the post-program PCAP queue/FIFO status still needs this live check. The original `(STATUS & 0xc1f7f000) == 0x40000000` remains in force before and after the tail and before entry. It records `PS_QUIET_RAW` on mismatch. The current IRQ-source idle word, PS reset/shifter state and nominal FCLK0 are checked under the existing guards.

Only after that gate does the worker execute seven CPU0 FSBL instructions and stop before WFE at `0xe3e4`. The existing PA loader transfers the three exact payloads with aligned 32 KiB-or-smaller word chunks, a two-byte FDT tail and a one-byte initrd tail. It reads back every byte and checks each SHA-256. The host independently checks the saved readback files and the active receiver, then emits a one-time run-specific local entry grant. Tcl must see that grant and pass another CPU0, quiescence and PL-release check before setting the reviewed ARM SVC entry registers and requesting exactly one resume. The target deadline is 185 seconds and the original UART receiver is bounded to 240 seconds. The Linux batch reads that same saved capture and checks both executing CPUs, exact raw FDT, CCF against nominal PS clock, mapped but disabled GIC resource with no handler, registered no-map DDR exclusion, and owner absence.

On an `Invalid context`, PCAP mismatch, corrupt readback, receiver loss or timeout, preserve the worker and debugger receipts. No retry, reconnect or forced termination is issued. `build/w0-smp-detached/active` remains as the fence on a blocked run. An abort flag blocks further Tcl commands once a pending operation returns. If the receipt says entry was granted, preserve the possibility that Linux has already started even if no complete UART marker exists. Before proceeding after any failure Komma must establish the actual state and resolve the outstanding operation. A successful resource observation still leaves physical IRQ delivery, DMA retirement and the FFN3 golden comparison for a later stage.

The file/tool preflight accepted the exact zImage, 14,826-byte FDT and 6,501-byte initrd. Host runs passed 10 new integrated launch/worker cases, 4 earlier detached runner cases, 11 earlier Tcl loader cases, 3 same-boot resource parser cases and 8 consolidated batch cases. The new tests exercise post-tail PCAP drift, `Invalid context` without replay, transfer corruption, host hash and receiver refusal, timeout fences, exact chunk tails and one detached start/inspection. No target, serial, JTAG or VM operation was run in this increment.

| Entry file | SHA-256 |
| --- | --- |
| `scripts/verification/run_w0_resource_target.py` | `5fd246a0f0fbb40672334c5bcbe9cfbf193f4262bca153df1e42277458df09dd` |
| `scripts/verification/w0_resource_launch.tcl` | `c821fc77f9e052b1a2462a736cbcd8054b035bc7e33c0fa11042a74d4e713626` |
