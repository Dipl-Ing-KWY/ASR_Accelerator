# V06-05 private C behavioral milestone

The experimental matrix_w0_projection connects the input job retirement and M8 result seam to a fixed 32×192 row-major S2MM writer. Admission requires an authorized disjoint private C extent from M5. The RTL also checks alignment and address wrap. It checks tile, row and column before storing each word. One 64-byte row segment is buffered. Each segment can split at 4 KiB. A single outstanding command uses tag 6 and requires successful matching status. Only after all 24 tiles, all write statuses and input retirement can the job owner observe DONE. Quarantine lasts until external reset. Software must retain the physical lease across faults.

Run from the repository root with Python, NumPy and Verilator 5:

```sh
python scripts/verification/run_matrix_raw_loader.py --sim verilator --private-c
```

The test memory checks every address, beat and strobe, rejects duplicate positions, and compares the private row-major words with the independent INT64 oracle. On both projections the final status was held 32 cycles. Separate cases replace the generation during that delay and cancel during the first stalled input command. Both suppress completion. See rtl.log and manifest.json.

64-byte scatter gives 384 logical segments. With C starting eight bytes before a page boundary six segments split, yielding 390 commands and 12 short extents per projection. A fixed 12288-byte row-panel assembly would need 192× the payload storage of this writer; its cycle count and actual BRAM mapping are unmeasured. The one-segment choice is an experimental baseline. No actual-IP C test, place/route, board bandwidth, IRQ or CPU cache publication was measured. Legacy build selection is unchanged.
