# U3 BTT17 independent criteria and host vector check

## Bound source and oracle

- Diagnostic contract: board diagnostic contract at commit `c3934cb98196d49dd72bbdec734a9d5927d6bed8`; U3 RTL frozen at `7dd9a1962bb4fa17a18fc8a40577f2e2b48c2519`.
- Plan: throughput optimization plan v2, commit `55d0b34`; public packet/completion/stop rules: `M00-IF-009`, `M00-TM-003`, `M00-TM-007`.
- Independent numerical oracle: U0a evidence commit `eca2d541ac4000d17446f376fb783284a466b935`; its frozen ledger copy is present in U3 snapshot `7dd9a1962bb4fa17a18fc8a40577f2e2b48c2519`.
- Byte reference: U0a full `input.bin` / `golden.bin` oracle and archived final T5 package `E7867AADEEFE61AF95FC46571C69D587199F6DB37BB298C80E98CC0923EB0AB2`.

## Expected diagnostic group

One OUT `p1` group has outer `HOST_TAG` and the selected group ID `0x80000000`; it contains exactly the U0a work rows `M0=0,N0=0,FILL` and `M0=0,N0=16,HIT`, both generation 1, shape `16x16`, `K=2432`, `Za=114`. Group TX is the first T5 work packet followed by the second work's 8-byte parameter prefix and its B slices. The original source slots interleave A/B per K chunk, so the HIT B panel is gathered as the second 1,024 bytes from each 2,048-byte operand chunk, in order. Expected group lengths are TX 116,752 bytes and RX 2,048 bytes. Each leaf has expected `(TX,RX)` `(77,832,1,024)` then `(38,920,1,024)` bytes. Both outputs are tile-major and independently calculated with signed INT64 accumulation then serialized little-endian INT32.

Reconciled TX SHA-256 is `d5362861068ba0fb58f0a7aba6c35f211b2e3bdec3ce0a61a236cc0e65155fe2`; RX Golden SHA-256 is `8e000284d7a93358c227ed0f6ee609fedbd22a50e623ef81f24fc8baa697ec1f`. The corrected host checker proves exact equality against both U0a oracle prefix and archived final T5 work slots. See [TX reconciliation](tx-reconciliation.md).

The external DMA stream must carry `TKEEP=0xff`; only group-final accepted output beat may assert external TLAST. The internal work boundary is reconstructed at the exact ledger lengths. First leaf uses `HOST_TAG`; second leaf uses `HOST_TAG XOR 0x80000000`; outer M6 status/response retains the original group HOST_TAG and matching 64-bit generation/epoch. Do not equate group selection ID with HOST_TAG.

## Board acceptance predicates (parent-owned execution)

| Predicate | Pass condition |
| --- | --- |
| Identity | ABI `0x80000003`, BUILD `0xF6060001`, CONFIG `0xF6060301`, expected group/shape/node, HOST_TAG and generation readbacks match the frozen manifest. |
| Ordering | For the sole group: submit/issue S2MM first; START M6 and read ACTIVE_TAG; only then submit/issue MM2S. No unstarted group is queued in the DMA provider. |
| Leaf chaining | N16 leaf cannot START until N0 response, actual TX/RX lengths, panel owner retire, and quiet/idle proof all match. Exactly two ordered leaf responses are consumed. |
| Physical completions | Exactly one successful physical completion/IRQ per DMA direction for this group's one descriptor (MM2S=1, S2MM=1); callback cookie and actual length match. Error IRQs are recorded separately and cannot count as success. |
| Group success | M6 DONE and both DMA successes are jointly observed; TX/RX actual lengths equal 116,752/2,048; group HOST_TAG and generation match; RX is byte-for-byte identical to the independent 2,048-byte INT32 golden. A single event is insufficient. |
| Stream | Input/output keep is full (`0xff`); TLAST appears only on accepted final group beat; no intermediate leaf DONE/ACK is externally published; no extra or stale beat. |
| Stop / drain | On stop/cancel/error, no new work/output commitment occurs; already-valid output remains stable through handshake or coordinated reset; late input is accepted and discarded per `M00-TM-007`. Wait for external-fire/TKEEP accounting pipeline, internal M7/owner work and RAM responses, and DMA stop/sync plus old callback/IRQ drain. |
| Reuse | No buffer release/retry until M6 `!BUSY` final readback, counters/epoch readback and all old IRQ/callbacks drained. If stop cannot be proven, buffers stay quarantined. |

## Host command and result

Run from the INT8-U3 worktree:

```powershell
python reports/P7-002/20261201-u3-independent/check_group_vectors.py `
  --project D:/Github_Project/ASR_Accelerator `
  --u0a-report reports/P7-001/20261201-u0a-int8 `
  --u0a-oracle-vectors D:/Github_Project/ASR_Accelerator-int8-util-20261201/build/u0a-int8-oracle `
  --u3-report reports/P7-002/20261201-u3-int8 `
  --t5-bundle D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t5/build/t5-product-final `
  --out reports/P7-002/20261201-u3-independent/group-vectors-reconciled.json
```

The checker validates frozen U0a ledger rows and full vector hashes, the transformed T5 FILL→HIT payload layout, equality with archived T5 work slots, and independent INT64 bytewise output. It does not claim RTL, physical IRQ, DMA-provider, board or recovery acceptance. Parent board evidence must bind its run manifest and log to the same frozen RTL/contract plus the reconciled result JSON; retain the complete raw board log separately under the board run's evidence path.
