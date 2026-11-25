# Independent expected behavior — M7.S05/S06

This oracle was derived from `docs/spec/implementation/M7_8X8_RESULT_TX.md` (ResultStore, AxisTxPacker, and Combination timing), parent `docs/spec/implementation/07_DATAFLOW_BUFFER_IMPL.md` (M7.S05/S06, final-slice commit gate), and `docs/verification/TEST_PLAN.md` (T-DATA-01/02/03). It was written before opening RTL source.

## Reference model

For a started work with `M,N ∈ [1,8]`, expected words are an independent queue of length `M*N`. The expected word at index `i` is the synthetic stimulus value assigned to row-major coordinate `(i/N, i%N)`. The only accepted result at cursor `i` has the active tag, exact cursor coordinates, and `last == (i == M*N-1)`. A legal handshake appends that value to committed storage one cycle later; received count advances on legal handshake, committed count only on the later write edge. A bad tag, row, column, or last on a handshake latches fault, discards that item, and cannot produce successful completion. Cancel has priority over receive, write commit, and start; it stops local work and drops an uncommitted write.

After every word commits, pair address `p` yields `word[2p]` in bits `[31:0]` and `word[2p+1]` in `[63:32]`; when the word count is odd, the absent high word is zero. Pair requests are legal only after all commits and for `p < ceil(M*N/2)`. A request is followed by its corresponding one-cycle read-valid response. Release requires no same-edge read request.

The transmit reference emits the pair queue in order. For each pair, `TDATA={word[2p+1],word[2p]}` (zero high half if absent); `TKEEP=8'h0f` only on an odd-word final beat and `8'hff` otherwise; `TLAST=1` only on the final beat. The beat remains bit-stable while `TVALID && !TREADY`. `tx_bytes` increments by 8 per full beat or 4 for the odd final beat, and only on transfer. The final transfer produces one-cycle `tx_done`, unless cancel occurred; cancel suppresses new reads and `tx_done`, preserves an already offered beat until it transfers, and discards any read response that returns in flight.

## Directed cases / boundaries

- Shape set: 1x1, 1x8, 2x3, 3x2, 3x3, 8x8. This includes minimum, odd/even word totals, odd/even dimensions, partial pairs, and maximum 64 words.
- Every legal result is compared against independently generated row-major tag/coordinate/last expectations; count and committed data are checked before reads.
- Error cases: wrong tag, wrong row, wrong column, early last, missing final last; each must fault, drop the bad item, and never report successful ready/done.
- Backpressure: result input stalls before handshake; pending-write cycle separation; read request/response; AXIS output stall with all payload controls stable; stall the final beat and ensure no early done.
- Cancellation: while a beat is stalled, cancel then release ready (beat drains, no done); cancel coincident with ready on the stalled beat; cancel with a read pending/response returning (response discarded, no new beat or done). Also ensure pending result write is dropped.

## Status before implementation inspection

Only specifications and repository ownership/planning documents have been inspected. RTL source has not yet been opened. Values are deterministic synthetic patterns and are not a deployable model profile.
