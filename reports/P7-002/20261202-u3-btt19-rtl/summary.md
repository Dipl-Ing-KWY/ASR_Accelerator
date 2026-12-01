# U3 BTT19 RTL candidate report

Task: P7-002, isolated BTT19 first candidate
State: Four-group functional baseline implemented; physical board work is out of scope.
Worktree: `D:/Github_Project/ASR_Accelerator-int8-btt19-20261202`
Input commit: `9438d460fb6733fafe298fa98379715a158efd73`
Frozen contract: `reports/P7-002/20261201-u3-int8/btt19-contract-draft.md`, SHA-256 `73641b4042d0d92febca550663d44b4c79880ac2abfd0938c5276d4d1c40eb8c`
Final implementation commit: `bc0781fcc4b88be0cf6dd9130405a4891effdce2`

## RTL and generated profile

The test-only top `navigator_u3_btt19_group_trial` retains the BTT17 trial's external AXI-Lite, 64-bit AXIS and IRQ signature. `m7_u3_btt19_group_trial` accepts the four frozen selectors, executes 12 sequential T5 leaves per group using source FILL/HIT/cache/job-last rows, tracks per-leaf 17-bit TX and 11-bit RX counts separately from 19-bit TX and 14-bit RX group totals, checks external packet framing/counts and leaf response tag/count, and produces only one external output TLAST at the final group leaf. It retains the parent tag for M6 and derives unique leaf tags as parent tag plus leaf index; accepted parent tags are 1 through `0xfffffff4`. A same-cycle trailing input handshake suppresses success response so a long packet cannot race M6 DONE. Coordinated reset remains the trial recovery mechanism.

The M3 generator `scripts/model_preparation/generate_u3_btt19_group_profile.py` binds the frozen contract, independent `raw/group-ledger.json`, the exact T5 source control profile, prior BTT17 generated M6 package and T5 reference constants. It emits profile-r3 under `build/u3-btt19/profile-r3/`, including M6 group validation and M7 leaf schedule. `group_profile.json` records per-node job-local group starts and contiguous per-leaf group-local offsets without padding. Each node restarts at job offset zero: OUT panel 0/16 at TX offsets 0/505952 and RX 0/12288; FFN3 panel 0/16 at TX 0/133216 and RX 0/12288.

Bound r3 identities:

- Contract SHA-256: `73641b4042d0d92febca550663d44b4c79880ac2abfd0938c5276d4d1c40eb8c`
- Independent group ledger SHA-256: `acc490a3d554515d3fb2533744d6bf57c02bf84173b82c8b21e995b1b0fb8504`
- T5 control profile SHA-256: `efe11f82273251ddc655119cb45ee1a85db907f1c635a1b0960edfbd92c45a03`
- Generated group table SHA-256: `e143bd5ff9a477f00268be577cb0a0778a0198e1b4076dd7618084f295e245bb`
- Generated `m6_control_params_pkg.sv`: `12eddf16f6eaa239b791f0f67d1a016e2b52f461581abeaa75188e9419557fa2`
- Generated `m7_u3_btt19_group_params_pkg.sv`: `2ffb6914e69082584dec3b3500b8c50e3e9fc5271029a375690a613d1d5c9607`

## Checks and evidence

- Profile generation and offset assertions passed. Command and full logs: `reports/P7-002/20261202-u3-btt19/raw/profile-generation/`; manifest: `build/u3-btt19/profile-r3/manifest.json`.
- Vivado 2025.2 xvlog and xelab both passed on the final RTL and r3 generated profile. Exact source file list and commands: `reports/P7-002/20261202-u3-btt19/raw/xsim-r2/filelist.f` and `command.txt`; full logs are `xvlog.log`, `xelab.log`, and `exit.log`. Elaborated snapshot: `build/u3-btt19/xsim-r2/u3_btt19_top_elab`.
- Parent-owned Vivado OOC on the same candidate/profile passed at 100 MHz: WNS +0.593 ns, WHS +0.179 ns. Evidence: `reports/P7-002/20261202-u3-btt19-ooc/raw/`.
- Independent verifier reports full XSim PASS for all four selectors / 48 leaves, byte totals/DONE, malformed first TKEEP, a same-edge trailing beat during pending response, and cancellation with output stalled. Its testbench, driver and evidence are owned by the verifier under `reports/P7-002/20261202-u3-btt19-verify/`; they were not edited by this task.

## Scope and remaining work

No BTT17 production RTL, UAPI, HAL, board, COM, JTAG or serial files were changed or accessed. The BTT19 configuration remains test-only and `deployable=false`. This is an offline RTL baseline; BTT19 physical route/device-tree/provider and board evidence remain separate tasks. Verifier-owned negative cases remain with the independent verifier.

Implementation history: `d620331e52d3f4065fdb2e3ded874297039c5785` added the initial candidate; `9d73a45d8cc7e27bb6d6d2d81e6c63b9a71d1a3e` reset job offsets per node; `bc0781fcc4b88be0cf6dd9130405a4891effdce2` blocks response on a same-edge trailing beat.

