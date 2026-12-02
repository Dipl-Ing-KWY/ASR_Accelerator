#include "job_planner.h"

#include <windows.h>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

using namespace asr::hal;
static long long timer_ticks() {
    LARGE_INTEGER ticks;
    if (!QueryPerformanceCounter(&ticks)) throw std::runtime_error("QueryPerformanceCounter failed");
    return ticks.QuadPart;
}

static std::vector<std::uint8_t> bytes(const std::string &path) {
    std::ifstream file(path, std::ios::binary);
    if (!file) throw std::runtime_error("cannot open " + path);
    return {std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
}

int main(int argc, char **argv) {
    if (argc != 6) return 2;
    const bool out = std::string(argv[1]) == "out";
    const auto projection = out ? Projection::out : Projection::ffn3;
    const unsigned k = out ? 2432 : 640;
    const auto qa = bytes(argv[2]);
    const auto qb_bytes = bytes(argv[3]);
    const auto golden = bytes(argv[5]);
    const std::int8_t *qb = reinterpret_cast<const std::int8_t *>(qb_bytes.data());
    const auto az = static_cast<std::uint8_t>(std::stoul(argv[4]));
    MatrixInputs input{32, k, 192, qa.data(), qa.size(), qb, qb_bytes.size(), az};
    auto alternate = qa;
    for (auto &value : alternate) value ^= 0xa5;
    const auto fixed = BuildPacketTemplate(projection, qb, qb_bytes.size());
    LARGE_INTEGER frequency;
    if (!QueryPerformanceFrequency(&frequency)) return 4;
#ifdef U2_REUSE
    const auto slot = std::make_shared<ReusablePacketBuffer>();
#else
    // T5 Custom Op compared all frozen weights before copying its template.
    const std::vector<std::uint8_t> snapshot(qb_bytes);
#endif
    std::vector<long long> elapsed;
    volatile std::uint8_t checksum = 0;
    for (unsigned j = 0; j < 220; ++j) {
        input.a = j % 2 ? alternate.data() : qa.data();
        input.za = j % 2 ? az ^ 127 : az;
        const auto start = timer_ticks();
        {
            // Include the lifetime of PreparedJob and one steady-state access.
#ifdef U2_REUSE
            const PreparedJob job(projection, input, fixed, slot);
#else
            if (std::memcmp(snapshot.data(), input.b, input.b_bytes) != 0) return 5;
            const PreparedJob job(projection, input, fixed);
#endif
            const auto &tx = job.tx();
            checksum = static_cast<std::uint8_t>(checksum ^ tx[j]);
            if (j == 0 && tx != golden) return 3;
        }
        const auto elapsed_ns = (timer_ticks()-start) * 1000000000LL / frequency.QuadPart;
        if (j >= 20) elapsed.push_back(elapsed_ns);
    }
    for (auto sample : elapsed) std::cout << sample << '\n';
    return 0;
}
