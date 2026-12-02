# U3 TX mismatch reconciliation

## Finding

The first reconstruction in `group-vectors-initial-reconstructed.json` used the wrong extraction rule for the second HIT payload. The pinned original single-work packets store operands per K chunk as `A[16x64] || B[64x16]`; the T5 HIT packet must be reconstructed as the 8-byte parameter prefix followed by each 1,024-byte B slice from every 2,048-byte chunk, in order. Copying one contiguous suffix after the entire A panel is incorrect.

The first byte difference between that incorrect reconstruction and U0a `input.bin[0:116752]` is absolute group byte 77,840, which is the first B byte after the second leaf's 8-byte parameter prefix. The FILL packet bytes `0:77832` are identical. The erroneous B extraction had 37,258 byte mismatches and SHA-256 `49ac2251c412d5eb6e1a3edf19f7bc07a1f2672fbbbc12afe0e60ff1dd802a35`.

## Correct rebind

The corrected checker extracts the B slices per interleaved K chunk and asserts exact byte equality against both:

1. Frozen U0a oracle `build/u0a-int8-oracle/input.bin[0:116752]`, with full input hash bound to the U0a ledger.
2. The first two transformed work slots in archived final T5 `build/t5-product-final/p1/input_packets.bin`, bound to archived T5 manifest SHA-256 `e7867aadeefe61af95fc46571c69d587199f6db37bb298c80e98cc0923eb0ab2`.

Correct TX length is 116,752 B and SHA-256 is `d5362861068ba0fb58f0a7aba6c35f211b2e3bdec3ce0a61a236cc0e65155fe2`. RX remains 2,048 B and SHA-256 `8e000284d7a93358c227ed0f6ee609fedbd22a50e623ef81f24fc8baa697ec1f`, matching the independent INT64 output and both archived T5 output slots bytewise.

## Reproduction

```powershell
python reports/P7-002/20261201-u3-independent/check_group_vectors.py `
  --project D:/Github_Project/ASR_Accelerator `
  --u0a-report reports/P7-001/20261201-u0a-int8 `
  --u0a-oracle-vectors D:/Github_Project/ASR_Accelerator-int8-util-20261201/build/u0a-int8-oracle `
  --u3-report reports/P7-002/20261201-u3-int8 `
  --t5-bundle D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t5/build/t5-product-final `
  --out reports/P7-002/20261201-u3-independent/group-vectors-reconciled.json
```

The corrected run passes and is captured in `run-reconciled.log`. The earlier reconstructed result is retained as historical evidence and is superseded for TX binding by the reconciled result. No RTL, board, DMA IRQ, or recovery claim is made.
