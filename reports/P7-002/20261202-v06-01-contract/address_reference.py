"""Independent fixed-shape lease and 4 KiB transfer reference, no device access."""
def spans(k, bases, capacities):
    if k not in (640, 2432):
        raise ValueError("shape")
    lengths = (32*k, k*192, 32*192*4)
    used = []
    for start, size, capacity in zip(bases, lengths, capacities, strict=True):
        end = start + size
        if start < 0 or start % 8 or capacity < size or end > 2**32:
            raise ValueError("extent")
        if any(start < hi and lo < end for lo, hi in used):
            raise ValueError("alias")
        used.append((start, end))
    for start, end in used:
        while start < end:
            size = min(end-start, 4096-start%4096)
            yield start, size
            start += size


if __name__ == "__main__":
    for k in (640, 2432):
        starts = (0x100ff8, 0x200000, 0x300000)
        sizes = (32*k, k*192, 24576)
        seq = list(spans(k, starts, sizes))
        assert seq[0][1] == 8 and sum(n for _, n in seq) == sum(sizes)
        assert all(a//4096 == (a+n-1)//4096 and n%8 == 0 for a,n in seq)
        for bases, caps in [(starts, (sizes[0]-1, *sizes[1:])),
                            ((starts[0], starts[0], starts[2]), sizes),
                            ((0xfffffff8, *starts[1:]), sizes)]:
            try:
                list(spans(k, bases, caps))
            except ValueError:
                continue
            raise AssertionError("accepted invalid descriptor")
        print(k, len(seq), sum(sizes), "bytes; short/alias/wrap rejected")
