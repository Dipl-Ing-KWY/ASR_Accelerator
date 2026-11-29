# Independent T2 scalar oracle, deliberately contains no RTL imports or expected RTL outputs.
from itertools import product

INT24_MIN, INT24_MAX = -(1 << 23), (1 << 23) - 1
KMAX = 4096
A_C = range(-255, 256)
B_S4 = range(-8, 8)
products = [int(a) * int(b) for a, b in product(A_C, B_S4)]
assert min(products) == -2040 and max(products) == 2040

# Exhaustive bound for every legal prefix length and constant legal product.
for k in range(KMAX + 1):
    for p in (min(products), max(products)):
        s64 = int(k) * int(p)
        assert -(1 << 63) <= s64 < (1 << 63)
        assert INT24_MIN <= s64 <= INT24_MAX

# Explicit scalar full-INT64 sequence models corresponding to directed RTL works.
def decode(raw, signed):
    raw = int(raw) & 0xff
    return raw - 256 if signed and (raw & 0x80) else raw

def run_work(k, a_raw_by_row, za_raw, a_signed, b_by_col, valid_m, valid_n, slices=64):
    assert k == 4096 and slices * 64 == k
    za = decode(za_raw, a_signed)
    total = [[0 for _ in range(4)] for _ in range(2)]
    max_abs_prefix = [[0 for _ in range(4)] for _ in range(2)]
    sign_cross = [[False for _ in range(4)] for _ in range(2)]
    prev_sign = [[0 for _ in range(4)] for _ in range(2)]
    for q in range(k):
        for m in range(valid_m):
            ac = decode(a_raw_by_row[m], a_signed) - za
            for n in range(valid_n):
                b = int(b_by_col[n][q])
                assert -8 <= b <= 7
                total[m][n] = int(total[m][n]) + int(ac) * int(b)
                assert -(1 << 63) <= total[m][n] < (1 << 63)
                max_abs_prefix[m][n] = max(max_abs_prefix[m][n], abs(total[m][n]))
                now_sign = (total[m][n] > 0) - (total[m][n] < 0)
                if prev_sign[m][n] and now_sign and prev_sign[m][n] != now_sign:
                    sign_cross[m][n] = True
                if now_sign:
                    prev_sign[m][n] = now_sign
                assert INT24_MIN <= total[m][n] <= INT24_MAX
    return total, max_abs_prefix, sign_cross

constant_pos = [[-8] * KMAX for _ in range(4)]
constant_neg = [[-8] * KMAX for _ in range(4)]
flip = [[(7 if q < 2048 else -8) for q in range(KMAX)] for _ in range(4)]

# Signed A: -128 - 127 = -255, times -8 reaches +8,355,840.
pos, pos_peak, _ = run_work(KMAX, [0x80, 0x7f], 0x7f, True, constant_pos, 2, 4)
assert pos[0] == [8_355_840] * 4 and pos[1] == [0] * 4
# Unsigned A: 255 - 0 = 255, times -8 reaches -8,355,840.
neg, neg_peak, _ = run_work(KMAX, [0xff, 0x00], 0x00, False, constant_neg, 2, 4)
assert neg[0] == [-8_355_840] * 4 and neg[1] == [0] * 4
# Signed center=255; +7 for first half then -8 crosses through zero and ends negative.
flip_out, flip_peak, flip_cross = run_work(KMAX, [0x7f, 0x80], 0x80, True, flip, 1, 3)
assert flip_out[0][:3] == [-522_240] * 3 and flip_cross[0][:3] == [True] * 3
# Odd valid dimensions make row 1 and column 3 invalid; sentinel values there are never accumulated.
odd, _, _ = run_work(KMAX, [0xff, 0x01], 0x00, False, constant_neg, 1, 3)
assert odd[0][:3] == [-8_355_840] * 3 and odd[1] == [0] * 4 and odd[0][3] == 0
# Fresh-work reference starts at zero: a later work with a new input cannot inherit any prior sum.
fresh, _, _ = run_work(KMAX, [0x01, 0xff], 0x00, False, [[1] * KMAX for _ in range(4)], 2, 4)
assert fresh[0] == [4096] * 4 and fresh[1] == [1_044_480] * 4
print('PASS independent INT64 scalar oracle: product=[-2040,2040], all constant-product prefixes K=0..4096 within signed24')
print('PASS signed-A positive extreme: final=+8355840; unsigned-A negative extreme: final=-8355840')
print('PASS signed-A intermediate sign flip: positive prefix then final=-522240; odd 1x3 mask oracle=valid outputs only')
print('PASS fresh-work expected sums: row0=4096, row1=1044480; scalar state initialized independently per work')

