// SPDX-License-Identifier: GPL-2.0
// The explicitly enabled, single-job acceptance path on functional Linux.
#include "linux_ffn3_matrix_port.h"
#include "fixed_projection_sha256.h"

#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>

namespace {
std::vector<std::uint8_t> read_pinned(const char* path, std::size_t n,
                                      const char* sha256)
{
    std::ifstream file(path, std::ios::binary);
    if (!file)
        throw std::runtime_error("cannot open the pinned FFN3 input");
    const std::vector<std::uint8_t> data{std::istreambuf_iterator<char>(file), {}};
    if (data.size() != n || asr::fixed::Sha256Hex(data.data(), data.size()) != sha256)
        throw std::runtime_error("unexpected FFN3 file size or SHA-256");
    return data;
}
}

int main(int argc, char** argv)
{
    try {
        if (argc != 5 || std::strcmp(argv[1], "--experimental")) {
            std::cerr << "usage: w0-ffn3-one --experimental CAPTURED_A RAW_B GOLDEN_C_LE\n";
            return 2;
        }
        const auto a = read_pinned(argv[2], 20480,
            "0bf74a4774196a8363057e8e89e73da4f7582cf82a2aa1ebf35b906b993c8a0c");
        const auto b = read_pinned(argv[3], 122880,
            "3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3");
        const auto golden = read_pinned(argv[4], 24576,
            "7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb");
        asr::hal::MatrixJobBackend backend(asr::hal::make_linux_ffn3_fd_port(true));
        backend.bind_constant(2, reinterpret_cast<const std::int8_t*>(b.data()), b.size());
        const asr::fixed::RunContext ctx({1, 1, 1});
        const auto c = backend.run(2, a.data(), a.size(), 1, ctx);
        const auto counts = backend.counters();
        if (c.size() != 6144 || counts.b_loads != 1 || counts.submits != 1 ||
            counts.irq_retired != 1 || counts.c_bytes != 24576)
            throw std::runtime_error("unexpected FFN3 submission or retirement count");
        for (std::size_t i = 0; i < c.size(); ++i) {
            const auto x = static_cast<std::uint32_t>(c[i]);
            for (std::size_t j = 0; j < 4; ++j)
                if (static_cast<std::uint8_t>(x >> (j * 8)) != golden[i * 4 + j])
                    throw std::runtime_error("FFN3 data mismatch at INT32 index " +
                                             std::to_string(i));
        }
        std::cout << "PASS W0 FFN3 Linux job: 1 retired generation, 6144 exact INT32 words\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "FFN3 Linux job failed: " << e.what() << '\n';
        return 1;
    }
}
