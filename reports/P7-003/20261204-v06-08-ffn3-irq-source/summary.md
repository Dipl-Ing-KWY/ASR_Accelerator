# V06-08 W0 FFN3 IRQ source witness

Source base `60e1506`. The W0 profile remains experimental, default-off, INT8 and nominal 100 MHz. The read-only historical probe retains its original build identity.

## Pinned GIC behavior

The pinned Linux `31626ef92ff11f9d3dee01926720572666fcc65a` ARM kernel export has outer SHA-256 `26aaf2a8f37ff27d57b6f60dddf9368b21cf7778236777239cd3e415e74df8b0`. The extracted `evidence/vmlinux` matched its manifest at `431597b3986504049ac00a3fee4e35d871a0ce1ee796819fc4dc0b8bf3c8164b`. The source review subsets available here omit the text of `drivers/irqchip/irq-gic.c`. The kernel ELF provides independent exact-build evidence. Its symbol table includes the source-file symbol `irq-gic.c` and `gic_irq_get_irqchip_state` at `c036fd34`. Use the matching ARM toolchain's `objdump -d --disassemble=gic_irq_get_irqchip_state evidence/vmlinux`. It accepts only selectors 0, 1 and 2, using GIC distributor offsets `0x200` (pending), `0x300` (active) and `0x100` (enabled, inverted to masked). Other selectors branch to `c036fd8c`, where `mvn r0,#21` returns `-22` (`-EINVAL`). This confirms the reported rejection of LINE_LEVEL and the deterministic startup rejection in the prior owner.

## Source and retirement contract

The live profile requires BUILD `0xf6060002` and the existing ID, CONFIG and ABI. In the W0 AXI-Lite window, aligned offset `0x60` is read-only. Bits 31:16 are version 1, bits 15:1 are zero, and bit 0 is the same registered `irq` signal exported from the peripheral. READY samples low, completion or isolation samples high, and ACK clears the source. ACK from ISOLATED leaves the owner isolated.

The Linux provider uses ordered `readl`/`writel` through the portable register transaction. A successful wait still requires the exclusively registered Linux handler to have run and masked its IRQ. The transaction samples the PL source high with the matching generation and terminal/drain facts before ACK, and low with READY after ACK and again after `synchronize_irq()`. Neither GIC pending state nor the software completion event serves as the source witness. The source witness observes the PL output before the concat and PS input. Existing route evidence covers `joint_irq → accel_irq/In2 → IRQ_F2P` and SPI31. The future candidate build and Linux delivery must independently substantiate that route. Dedicated HP0 backing, address bounds, clock, lifetime and permanent quarantine gates still apply.

## Offline validation

From the checkout use the installed clang and the local Cortex-A9 GCC used in the [preceding handoff](../20261204-v06-08-ffn3-linux-backend/summary.md).

```powershell
python -B scripts/verification/run_ffn3_submit_core.py --registers --cc "$bin/clang.exe" --arm-cc "${arm}gcc.exe" --xsim-receipt build/ffn3-runtime-repro/rtl0 --out build/ffn3-witness-registers
python -B scripts/verification/run_ffn3_submit_core.py --cc "$bin/clang.exe" --out build/ffn3-witness-core
python -B scripts/verification/run_ffn3_submit_core.py --backing --cc "$bin/clang.exe" --out build/ffn3-witness-backing
python -B scripts/verification/run_ffn3_linux_port.py --linux-one --cxx "$bin/clang++.exe" --arm-cxx "${arm}g++.exe" --out build/ffn3-witness-hal
python -B scripts/verification/check_navigator_w0.py
$env:PATH = "D:/vivado/2025.2/Vivado/bin;$env:PATH"
python -B scripts/verification/run_matrix_raw_loader.py --sim xsim --ffn3-host-replay --ffn3-output build/ffn3-witness-xsim-run1
iverilog -g2012 -s tb_matrix_w0_job_terminal -o build/v06-w0/job_terminal.vvp pl/rtl/control/matrix_w0_job_terminal.sv pl/tb/control/tb_matrix_w0_job_terminal.sv
vvp build/v06-w0/job_terminal.vvp
```

- HOST register integration passed 15 denial cases. The new cases cover old BUILD with a plausible witness, bad witness version, asserted source without IRQ delivery, stuck high after ACK, and source reassertion after handler synchronization. The positive case checks exact register order and one C publication. The archived replay receipt remains evidence for the pre-witness RTL only.
- HOST core passed two clean generations and 25 fault cases plus consume failure. Dedicated backing passed 13 rejection cases. The Linux MatrixPort HOST contract passed two oracle jobs. The portable core, backing and register objects compiled for Cortex-A9. The userspace FD acceptance executable linked for Cortex-A9 hard float (SHA-256 `aae0461de6b6df8a73cd27372eb18cb8b43e65f530844838aaac1df0a0db0fb3`). It was not executed on ARM.
- Archived-route HOST check passed GP0, IRQ[2]/SPI31, HP0, HP1 audio, FCLK0 and reset. No current routed image or physical wiring was tested.
- XSim 2025.2 ran the W0 AXI-Lite slave, projection RTL and modeled mover transports. Initial low readback, rejected write to offset `0x60`, completion high and post-ACK low matched the IRQ output. A stale generation asserted the source in ISOLATED without a new transfer. Its ACK cleared the source and retained ISOLATED. The fresh receipt contains identity `4d4a5631 f6060002 f6064001 00000001` and ACK `1 0 0`. The mixed HOST/RTL run reported `all 6144 published FFN3 INT32 words match; bad ACK published nothing`. Both C files match SHA-256 `7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb`.
- Independent Icarus terminal simulation passed delayed private-C completion and cancelled-job isolation after ACK and late retirement. The rebuilt offline ORT replay also passed 12,288 exact values and zero fallback with the archived fixture and with a copy binding the fresh identity. The latter exercises only identity compatibility over archived responses.

The configured GPT-6.2 Sol Medium supervisor integrated the Linux path and ran the HOST and ARM tools. The GPT-6 Luna High implementation role changed W0 RTL. The separate GPT-6 Luna High verification role added and ran the XSim and Icarus checks.

## First-board and Kbuild handoff

Compile and link the existing `ASR_W0_LINUX=1` built-in against the prepared pinned Linux tree. No kernel IRQ-chip patch is required. Keep probe/backend selection exclusive and use the exact boot attestation, dedicated reserved HP0 backing and cold/quiescent ownership checks from the preceding handoff. Require a reviewed candidate W0 build with the new identity and witness, together with the verified candidate SPI31 route. With separate board approval, run `w0-ffn3-one --experimental CAPTURED_A RAW_B GOLDEN_C_LE`. Require Linux handler delivery, source high before ACK, READY/source low both before and after handler synchronization, and one retired generation yielding 6,144 exact INT32 words. Exact target Kbuild and physical acceptance remain deferred.
