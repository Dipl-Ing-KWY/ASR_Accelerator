# V06-08 offline continuation · Issue #20

Baseline `53485130c43c486eb6fe822a2183c7a4763d5684` on local `develop`. The [clock regression](host-clock.log) passed on implementation commit `ca313f1eb7613f963ac8ab0ab59218a91fb3385e`, closing the local #20 predicate task. The [fixed FFN3 ownership gate](ffn3-lifetime.md) has a specific target-source blocker. Deployment remains disabled.

## Clock evidence and acceptance scope

| Supplied observation | Result |
| --- | --- |
| Restored original SD | `FCLK0_CTRL=00600600` selects 6×6, nominal 50 MHz with the observed reference and PLL. The operator verified restoration. |
| JTAG FSBL | `ctrl=00300600 pll=00036008 lock=0000003f gate=00000000 mode=00000000`. QUAL is set with the bypass strap clear and FORCE clear. |
| No-media JTAG/RAM Linux late init | `ctrl=00300600 pll=00036000 lock=0000003f gate=00000000 ps_hz=33333333 ccf_hz=99999999 running=1 bypass=0`. The operator reported no PL MMIO or ASR DMA. |

The expected register-derived integer clock is 99,999,999 Hz from 33,333,333 × 54 ÷ 6 ÷ 3. CCF corroborates the register configuration and running state. The independent physical-frequency check still requires a calibrated measurement with the tap, division and uncertainty archived. A production SD cold boot with a separately approved image is an open gate. The supplied historical JTAG/RAM witness preceded this source snapshot.

The W0 probe checks the PS clock before mapping the PL window. The Linux code observes the existing Zynq SLCR and CCF provider. FSBL owns mux and divider programming. The audited candidate DT adopts the inherited gate through clkc `fclk-enable` bit 0 and leaves `matrix@43c40000` disabled. The original DT inputs, old DMA/audio path and 50 MHz gate-only experiment remain separate. The W0 driver still requires an explicit `ASR_W0_REVIEW=1` module build. The separate late-init witness reads only PS registers and CCF.

## Verification

- [Host clock regression](host-clock.log) passed the existing XSA, ELF and bounded BOOT fixtures, 14 cases through the actual W0 shell checker with injectable reads, both legacy shell modes, and 17 independent C cases compiled against the production predicate.
- [Pack and staging checks](host-stage.log) verified reproducible review kit bytes, both clock headers in the archive and both headers in the static build's staged sources. The normal static resource FIT still uses the historical disabled-node input. A separate clock-adopt FIT would pair the private kernel with the output of `scripts/build/prepare_w0_clock100_dt.sh` and verify the selected kernel, DT and ramdisk against the offline inputs. FIT assembly was deferred here.
- [Overlay source check](overlay-host.log) compiles and decodes the real tracked DT overlay. It confirms the disabled node, compatible, 64 KiB window at `0x43c40000` and SPI31 level-high. The standalone fragment retains its unresolved GIC phandle fixup until composition.
- [Full Linux pack test](host-pack.log) initially stopped on missing Linux UAPI headers in MinGW. A retry with a fixed-width type shim passed the two identity and fourteen retirement cases, then stopped at the C++ thread fixture. Target kernel source/output, Module.symvers, exact base FIT/DTB bytes and ARM SDK are absent from this checkout. `fdtget` and `fdtoverlay` were unavailable on PATH. The exact target Kbuild/MODPOST and final production DT composition are deferred.
- Historical ownership audit and target input identities are preserved in [issue #20 handoff](../20261202-v06-w0-route-inputs/issue20-clock100.md) and [offline kit review](../20261202-v06-w0-driver-review/offline-pack.md). This run reviewed the ownership arrangement from the archived sources; exact runtime consumers and production cold-boot adoption stay open.

## Execution

The supervisor used the project's `gpt-6.2-sol` / `medium` assignment. The session does not expose a separate supervisor runtime identity query. Named `collaboration.spawn_agent` roles `asr_implement` and `asr_verify` each declare `gpt-6-luna` / `high` in the tool schema and repository role files. Both launched with those named roles. No model override or Astra role was used. The Windows sandbox's normal launcher failed provisioning. The approved local PowerShell path and Git Bash ran the checks within the isolated checkout. The verifier made one external reference lookup contrary to the local-only constraint. The implementation and evidence rely on the supplied register observations and checkout sources.

V06-07 remains deferred. Board DMA, IRQ retirement, cache visibility, paired performance, calibrated metrology and release qualification are open. #20 remains open for its hardware acceptance criteria.
