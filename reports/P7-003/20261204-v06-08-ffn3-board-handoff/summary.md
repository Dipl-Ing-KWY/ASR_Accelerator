# Direct SMP result and next fixed W0 FFN3 gate

The reviewed [cold PL sequence](cold-pl.md) defines the exact `0xe34c` checkpoint and the conditional handoff through `ps7_post_config`. It is host-tested and awaits Komma’s first live cold checkpoint.

**Same-boot SMP and PS clock-register checks passed. FFN3 remains blocked at admission.** The current diagnostic Linux stays in place. Komma’s first physical boundary for the next stage is a separately coordinated cold power-off of the RAM-only diagnostic with the original SD still removed, before any PL configuration. The PID 1 has no shell or shutdown interface. No PL operation belongs in the live diagnostic session.

## Completed SMP evidence

The detached load `20261204-223551-818c7890b34e` and launch `20261204-223634-0a86563e0771` both returned PASS and XSDB exit 0. I reran the detached receipt checks against all three full PA readbacks for both stages. The launch UART returned exit 0, and a fresh offline parser run accepted the matching full capture and saved snapshot. It recorded one pinned kernel startup, CPU1 executing its secondary startup, Linux bringing up two cores, `CPU_ONLINE=0-1` and 4,096 matching affinity samples on each core. The postboot PS register receipt shows `ctrl=00300600 pll=00036000 lock=0000003f gate=00000000 nominal_hz=99999999`. The two clock snapshots establish the nominal register predicate at their observation points. Linux CCF, metrology and continuous physical frequency remain outside this evidence. No PL programming, actual DMA or media write is part of the observed run. [Exact receipt hashes](artifacts.sha256)

The independent live-run fix is commit `9150fca`. It selects the installed `D:/Python/python.exe -I -B` inside XSDB and matches the new Tcl digest in the supervisor. The installed XSDB and reviewed script digests matched, and all 11 staged Tcl host cases passed. The existing diagnostic artifacts remain byte-identical.

## Exact next-stage checklist

| Item | Status and next proof |
|---|---|
| Routed W0 image | Existing run-26 XC7Z020 DCP and exported bitstream are hash-verified locally. The DCP passed 10 ns setup/hold at +0.065/+0.062 ns. W0 MM2S/S2MM use HP0 and the separate audio movers use HP1. The routed level-high IRQ goes through concat In2 to PS IRQF2P[2], DT `<0 31 4>` and GIC INTID 63. Keep those exact artifacts. |
| Cold program and PS release | After power-off, retain SD absence and JTAG mode and establish an exclusive cold session. PL configuration and release belong before running Linux in that session. The pinned FSBL’s JTAG branch at `0xe34c–0xe354` tests DEVCFG INT_STS `PCFG_DONE` before calling `ps7_post_config` at `0xe3b0`. Adding the bitstream after that branch would not execute it. The generated post-config tables enable `LVL_SHFTR_EN[3:0]` and release FPGA resets. Match the exact programmer/FSBL order and actual reset, shifter and clock readbacks before the first AXI access. The earlier FSBL-only halt and the SMP boot do not qualify this sequence. |
| First W0 witness | After the cold sequence is reviewed and authorized, the first useful PL evidence is a bounded pre-Linux read-only identity/idle check on the verified window `[0x43c40000,0x43c50000)`. Owner predicates require ID `4d4a5631`, BUILD `f6060002`, CONFIG `f6064001`, ABI `1`, READY `0`, error and both pending counts zero, and IRQ_SOURCE at offset `0x60` equal to `00010000`. No CONTROL write belongs in this check. Guard the observed 100 MHz and reset/clock accessibility first. This cannot witness an IRQ transition or DMA drain. |
| Kernel and effective FDT | Existing `ba580cc` link is the proven Cortex-A9 source/config baseline and already resolves OF overlays off privately. The linked endpoint seed is zero in `asr_w0_ffn3_linux.c`, and the effective SMP diagnostic DT disables W0 and has no dedicated pool. A DT edit alone cannot enable the existing binary. After the exact facts below exist, the missing artifact is a new **private attestation-bearing built-in link** against the same pinned `31626ef92` source/config and a separate effective FDT. It must hash the exact final `initial_boot_params` bytes and retain immutable OF. Stock Navigator keeps `CONFIG_OF_OVERLAY=y` and is ineligible for this owner. |
| IRQ resource and CCF | Resolve the Linux virq on the exact candidate domain/FDT and verify it is level-high and exclusive. INTID 63 is the hardware identity, not a Linux virq assignment. The permanent owner checks the live W0 IRQ_SOURCE after ACK and independently synchronizes the real handler. An older Linux GIC LINE_LEVEL query is superseded by this versioned RTL witness. The old review probe expects BUILD `f6060001` and can claim the MMIO/IRQ resources, so exclude it from the validation owner boot. The owner itself checks Linux CCF against the SLCR clock state before admission and START. A separate debugfs observer is unnecessary for that predicate. |
| HP0 backing | A specific exclusive, enabled and named `shared-dma-pool` with `no-map` remains unset. Prove its actual reservation and all placement exclusions on the prospective SMP boot. Bind physical DDR, the translated DMA interval and verified HP0 aperture across both ends, with no IOMMU/competing references and exact pool-only attachment. The runtime allocator claims an order-6 `0x40000` block for the `0x29000` arena. The existing diagnostic 128 MiB bank and 1 GiB routed decode do not supply a region reservation. No generic fallback or warm reuse is admitted. |
| One job and oracle | Existing FD CLI now has a separately built static ARM alternative. A 1.55 MB program plus vectors requires a new RAM userspace placement/archive check if the private boot uses an initramfs. The 1,321-byte SMP diagnostic initrd cannot host the job. Keep the existing guarded interface and avoid legacy/mmap/physical-address access. Launch one command only after admission below. |

No positive header, enabled DT, pool address, PL command, or physical FFN3 acceptance was generated in this increment. The first cold PL identity stage still needs review of the exact programmer and PS release order. Further active work waits for real IRQ mapping and dedicated backing evidence, followed by the attestation-bearing link. Keep the original SD rollback separate.

## Exact one-job handoff

The HOST adapter regression passed two exact INT32 oracle jobs with B reuse and fault quarantine. Installed ARM GCC 13.4 linked the real Linux FD CLI as ELF32 ARM EABI5 hard-float with no PT_INTERP or dynamic section. This is a userspace artifact, and target execution remains deferred. The old CLI requests `/lib/ld-linux-armhf.so.3`, which is absent from the diagnostic archive. The optional static flag makes one acceptance binary available without changing the existing default. Open/submit behavior is unchanged.

```powershell
$cxx = 'D:/Github_Project/ASR_Accelerator/build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe'
$arm = 'D:/vivado/2025.2/Vivado/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-g++.exe'
python -B scripts/verification/run_ffn3_linux_port.py --linux-one --static-one --cxx $cxx --arm-cxx $arm --out build/ffn3-board-one-static-repeat
```

In the future authorized target session, stage the verified binary and three verified file bytes from the manifest. Use `p2.b.bin` in original model layout, as the existing backend packs and seals B once. The comparison input is the manifest’s `p2.c.i32le`.

```sh
./w0-ffn3-one --experimental p2.a.bin p2.b.bin p2.c.i32le
```

Require exactly one generation for fixed INT8 FFN3 node 2, reads of 143,360 bytes, writes of 24,576 bytes, zero pending/error, exclusive IRQ delivery, ordered ACK/READY and deassertion plus handler quiescence and coherent CPU acquire before publishing C. The CLI must report `PASS W0 FFN3 Linux job: 1 retired generation, 6144 exact INT32 words`. On error preserve logs and quarantine, with no retry. Throughput, OUT, audio, INT4 and new whitelist entries are outside this gate.

GPT-6 Luna High was requested for independent review. Its native launcher failed before repository reads, so I checked the actual source and receipts under the supervisor. No board, JTAG, UART, VM, kernel rebuild or SD action was run in this turn. The UART parser was used only on the saved log.
