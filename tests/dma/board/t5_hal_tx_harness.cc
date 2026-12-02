// Small public-API harness for byte-for-byte T5 HAL packet verification.
#include "job_planner.h"

#include <cstdint>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

using namespace asr::hal;

static std::vector<std::uint8_t> read_bytes(const std::string &path) {
    std::ifstream in(path.c_str(), std::ios::binary);
    if (!in) throw std::runtime_error("cannot read " + path);
    return std::vector<std::uint8_t>((std::istreambuf_iterator<char>(in)),
                                     std::istreambuf_iterator<char>());
}

static void write_bytes(const std::string &path, const std::vector<std::uint8_t> &data) {
    std::ofstream out(path.c_str(), std::ios::binary | std::ios::trunc);
    if (!out || (!data.empty() && !out.write(reinterpret_cast<const char *>(data.data()),
                                               static_cast<std::streamsize>(data.size()))))
        throw std::runtime_error("cannot write " + path);
}

int main(int argc, char **argv) {
    try {
        if (argc != 8 && argc != 9) throw std::runtime_error(
            "usage: t5_hal_tx_harness projection a.bin b.bin za direct.bin template.bin works.tsv [reuse.bin]");
        const std::string projection_name = argv[1];
        const Projection projection = projection_name == "out" ? Projection::out :
            projection_name == "ffn3" ? Projection::ffn3 : throw std::runtime_error("bad projection");
        std::vector<std::uint8_t> a = read_bytes(argv[2]);
        std::vector<std::uint8_t> raw_b = read_bytes(argv[3]);
        std::vector<std::int8_t> b(raw_b.size());
        for (std::size_t i = 0; i < raw_b.size(); ++i) b[i] = static_cast<std::int8_t>(raw_b[i]);
        const unsigned k = projection == Projection::out ? 2432U : 640U;
        if (a.size() != 32U * k || b.size() != static_cast<std::size_t>(k) * 192U)
            throw std::runtime_error("reference matrix dimensions mismatch");
        const unsigned za = static_cast<unsigned>(std::stoul(argv[4]));
        if (za > 255U) throw std::runtime_error("Za out of range");
        const MatrixInputs inputs = {32, k, 192, a.data(), a.size(), b.data(), b.size(),
                                     static_cast<std::uint8_t>(za)};
        PackTiming direct_timing, template_timing;
        PreparedJob direct(projection, inputs, &direct_timing);
        PacketTemplate packet_template = BuildPacketTemplate(projection, b.data(), b.size());
        PreparedJob templated(projection, inputs, packet_template, &template_timing);
        if (!direct.variable_packets() || !templated.variable_packets() ||
            direct.tx() != templated.tx() || direct.work_count() != 24 ||
            templated.work_count() != 24 || direct.rx_bytes() != 1024 ||
            templated.rx_bytes() != 1024 || direct.aggregate_bytes() != 24576 ||
            templated.aggregate_bytes() != 24576)
            throw std::runtime_error("direct/template T5 preparation contract mismatch");

        std::shared_ptr<ReusablePacketBuffer> slot(new ReusablePacketBuffer());
        std::vector<std::uint8_t> original;
        {
            PreparedJob first(projection, inputs, packet_template, slot);
            original = first.tx();
        }
        std::vector<std::uint8_t> alternate_a = a;
        for (std::size_t i = 0; i < alternate_a.size(); ++i)
            alternate_a[i] ^= static_cast<std::uint8_t>(i * 13U + 0x5aU);
        const MatrixInputs alternate = {32, k, 192, alternate_a.data(), alternate_a.size(),
                                        b.data(), b.size(), static_cast<std::uint8_t>(za ^ 0xa5U)};
        {
            PreparedJob second(projection, alternate, packet_template, slot);
            const PreparedJob direct_alternate(projection, alternate);
            if (second.tx() != direct_alternate.tx())
                throw std::runtime_error("reused T5 slot leaked prior A or Za bytes");
        }
        {
            PreparedJob third(projection, inputs, packet_template, slot);
            if (third.tx() != original || third.tx() != direct.tx())
                throw std::runtime_error("reused T5 slot failed to restore original A or Za");
            if (argc == 9) write_bytes(argv[8], third.tx());
        }

        std::ofstream works(argv[7], std::ios::out | std::ios::trunc);
        if (!works) throw std::runtime_error("cannot write work ledger");
        works << "index tx_offset tx_bytes rx_bytes m0 n0 m_valid n_valid\n";
        std::size_t sum = 0;
        for (std::size_t i = 0; i < direct.work_count(); ++i) {
            const Work &w = direct.work(i);
            const std::uint32_t expected_tx = (i == 0 || i == 12)
                ? (projection == Projection::out ? 77832U : 20488U)
                : (projection == Projection::out ? 38920U : 10248U);
            if (w.tx_offset != sum || w.tx_bytes != expected_tx || w.rx_bytes != 1024 ||
                w.m0 != (i / 12) * 16 || w.n0 != (i % 12) * 16 ||
                w.m_valid != 16 || w.n_valid != 16)
                throw std::runtime_error("unexpected T5 fixed work packet metadata");
            works << i << ' ' << w.tx_offset << ' ' << w.tx_bytes << ' ' << w.rx_bytes << ' '
                  << w.m0 << ' ' << w.n0 << ' ' << w.m_valid << ' ' << w.n_valid << '\n';
            sum += w.tx_bytes;
        }
        if (sum != direct.tx().size()) throw std::runtime_error("TX table does not cover compact TX image");
        write_bytes(argv[5], direct.tx());
        write_bytes(argv[6], templated.tx());
        std::cout << "PASS " << projection_name << " direct/template/reuse bytes=" << sum
                  << " dynamic_bytes=" << templated.dynamic_bytes() << " works=24\n";
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "FAIL: " << error.what() << '\n';
        return 1;
    }
}
