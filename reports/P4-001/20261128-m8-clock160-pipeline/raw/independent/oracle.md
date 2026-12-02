# Independent integer oracle

The test does not derive expected values from RTL. For each output `(m,n)`, it calculates `sum_k (A[m,k]-1) * signed(B[n,k][3:0])` with ordinary signed integers.

| Slice / q | centered A | W columns |
|---|---|---|
| 0 / 0 | `[254, 127, 2]` | `[-8, 7, -1]` |
| 1 / 0 | `[3, 4, 5]` | `[1, -2, 3]` |
| 1 / 1 | `[6, 7, 8]` | `[-3, 4, 2]` |

The final row-major INT32 matrix is:

```text
[-2047, 1796, -233]
[-1033,  909, -101]
[  -35,   36,   29]
```

This checks accumulation across the non-final slice. In WEIGHT_MODE=2, physical row 0 uses a paired DSP product for columns 0/1 and the scalar odd tail for column 2; rows 1/2 use LUT scalar products. The same final values are compared for every lane after the final commit.
