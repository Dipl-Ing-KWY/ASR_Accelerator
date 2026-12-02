#include "job_planner.h"

#include <chrono>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

using namespace asr::hal;

static std::vector<std::uint8_t> read_bytes(const std::string &path) {
    std::ifstream input(path.c_str(), std::ios::binary);
    if (!input) throw std::runtime_error("cannot open fixture: " + path);
    return std::vector<std::uint8_t>(std::istreambuf_iterator<char>(input),
                                     std::istreambuf_iterator<char>());
}

int main(int argc, char **argv) {
    try {
        if (argc != 3) throw std::runtime_error("usage: bench FIXTURE_DIR ITERATIONS");
        const std::string dir = argv[1];
        const unsigned iterations = static_cast<unsigned>(std::stoul(argv[2]));
        if (iterations == 0) throw std::runtime_error("iterations must be nonzero");

        const std::vector<std::uint8_t> a = read_bytes(dir + "/p1.a.bin");
        std::vector<std::uint8_t> alternate_a = a;
        for (std::size_t i = 0; i < alternate_a.size(); ++i) alternate_a[i] ^= 0x5a;
        const std::vector<std::uint8_t> raw_b = read_bytes(dir + "/p1.b.bin");
        const std::vector<std::uint8_t> expected = read_bytes(dir + "/p1.expected.bin");
        std::vector<std::int8_t> b(raw_b.size());
        std::memcpy(b.data(), raw_b.data(), raw_b.size());

        MatrixInputs inputs = {32, 2432, 192, a.data(), a.size(), b.data(), b.size(), 114};
        const PacketTemplate packet = BuildPacketTemplate(Projection::out, b.data(), b.size());
        const std::shared_ptr<ReusablePacketBuffer> slot(new ReusablePacketBuffer());
        const std::uint8_t *stable_address = nullptr;
        {
            PreparedJob first(Projection::out, inputs, packet, slot);
            if (first.work_count() != 24 || first.tx() != expected)
                throw std::runtime_error("independent T5 packet oracle mismatch");
            stable_address = first.tx().data();
            bool overlap_rejected = false;
            try {
                PreparedJob overlapping(Projection::out, inputs, packet, slot);
            } catch (const std::logic_error &) {
                overlap_rejected = true;
            }
            if (!overlap_rejected) throw std::runtime_error("overlapping lease accepted");
        }

        std::uint64_t checksum = 0;
        const auto start = std::chrono::steady_clock::now();
        for (unsigned i = 0; i < iterations; ++i) {
            const bool alternate = (i & 1U) != 0;
            inputs.a = alternate ? alternate_a.data() : a.data();
            inputs.za = alternate ? static_cast<std::uint8_t>(114 ^ 0xa5) : 114;
            PreparedJob job(Projection::out, inputs, packet, slot);
            if (job.tx().data() != stable_address)
                throw std::runtime_error("reusable allocation address changed");
            checksum += job.tx()[i % job.tx().size()];
        }
        const auto stop = std::chrono::steady_clock::now();
        const auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(stop - start).count();
        std::cout << "PASS T5 oracle/lease; works=24 iterations=" << iterations
                  << " alternating_A_Za=1 checksum=" << checksum
                  << " elapsed_ns=" << elapsed << '\n';
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "FAIL " << error.what() << '\n';
        return 1;
    }
}
