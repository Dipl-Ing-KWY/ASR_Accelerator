from itertools import product
act=range(-255,256)
weight=range(-8,8)
products=[a*b for a,b in product(act,weight)]
limits=(-2**23,2**23-1)
lo,hi=min(products),max(products)
for k in range(4097):
    assert limits[0] <= k*lo <= k*hi <= limits[1]
assert not (-2**22 <= 4096*lo <= 4096*hi <= 2**22-1)
print(f"PASS products=[{lo},{hi}] K=0..4096 exact in signed24; extrema={lo*4096},{hi*4096}; signed23 fails")
