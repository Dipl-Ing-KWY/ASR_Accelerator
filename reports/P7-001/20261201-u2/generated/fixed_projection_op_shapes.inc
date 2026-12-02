// Generated from the T5 profile and fixed M3 model configuration.
static const OpShape kOpShapes[] = {
    {hal::Projection::out, "/out/MatMul_quant", "82f9dd274b298967f2bac24a44be2e8e792a11b43cf518ffec872bc75208f646", "935fbd406ef993f29ecdce89ce03bb647729c72545170b401942358507dc08eb", {1, 32, 2432}, {2432, 192}, {1, 32, 192}},
    {hal::Projection::ffn3, "/feed_forward3/out_proj/MatMul_quant", "3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3", "508a120bb11d391d30a38849b7aa637bd09511d76747417a29b8cac0b17c7aa4", {32, 1, 640}, {640, 192}, {32, 1, 192}},
};
