# P4-003 M7.S05/S06 Leaf RTL

- Snapshot: `reports/P4-003/20261125-m7-result-tx-leaves`
- Scope: `pl/rtl/dataflow/result_store.sv` and `axis_tx_packer.sv` only.
- Frozen leaf specification: `docs/spec/implementation/M7_8X8_RESULT_TX.md`, SHA-256 `5D2BBE4E532B8036B91002D67EAAB512A14D6C4C8BBAF581E39988137A3989E0`.
- Parent behavior source: `docs/spec/implementation/07_DATAFLOW_BUFFER_IMPL.md`, SHA-256 `E2AFA561DC15B1A6278FD999770EA247174C2C8EE0ACA4E72AAF8FF00F275F20`.
- RTL SHA-256: `result_store.sv` `76762AC0B759834446A7D1C8156859D7E30CC2EDEB4362E7579C5402ECD419BD`; `axis_tx_packer.sv` `738D6C31D8EF10541D894BFB6344323980283D79BF86A111BA2C4828FE5E25B7`.
- ResultStore checks row-major tag/coordinate/last order, stages one pending write, reports received versus committed completion, and returns synchronous word pairs. Fault and cancel stop new work; cancel discards pending write.
- AxisTxPacker requests one result pair at a time, holds AXIS payload through stalls, sets odd final `TKEEP=0x0f`, counts bytes on handshakes, and drains any promised beat after cancel without `tx_done`.
- Check: `iverilog -g2012 -Wall -tnull pl/rtl/dataflow/result_store.sv pl/rtl/dataflow/axis_tx_packer.sv` exited 0. Icarus printed a nonfatal constant-select sensitivity note for the packer's `always_comb`; complete output is in `raw/iverilog_syntax.log`.
- Functional verification was not run here; it is assigned to the verification agent. No board checks were run.
- This workspace snapshot has no `.git` directory, so Git status/diff identity was unavailable; source and spec SHA-256 values above identify the reviewed files.
