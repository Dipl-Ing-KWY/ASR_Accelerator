#include "job_planner.h"
#include "fixture.h"
#include <algorithm>
#include <cstring>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace asr::hal;
static void require(bool ok, const char *message) { if (!ok) throw std::runtime_error(message); }
static std::vector<std::uint8_t> read_file(const std::string &p) {
    std::ifstream f(p.c_str(), std::ios::binary);
    require(bool(f), "cannot open fixture");
    return std::vector<std::uint8_t>((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
}
template<class F> static void rejects(F f) {
    bool rejected = false;
    try { f(); } catch (const std::exception &) { rejected = true; }
    require(rejected, "invalid input accepted");
}
static void run(const std::string &dir, const Fixture &f) {
    std::vector<std::uint8_t> a = read_file(dir + "/" + f.name + "_a.bin");
    const std::vector<std::uint8_t> raw_b = read_file(dir + "/" + f.name + "_b.bin");
    std::vector<std::int8_t> b(raw_b.size());
    std::memcpy(b.data(), raw_b.data(), raw_b.size());
    MatrixInputs in = {f.rows, f.k, f.cols, a.data(), a.size(), b.data(), b.size(), f.za};
    const std::vector<std::uint8_t> golden = read_file(dir + "/" + f.name + "_gold.bin");
    PreparedJob job(f.projection, in);
    require(job.tx() == golden, "published full-slot TX mismatch");
    require(job.work_count() == f.count && f.count == 96, "work count mismatch");
    require(job.rx_bytes() == f.rx && job.aggregate_bytes() == f.aggregate, "RX/aggregate size mismatch");
    require(std::strcmp(job.schedule_sha256(), f.sha) == 0, "schedule identity mismatch");
    std::size_t copy_index = 0;
    for (std::size_t i = 0; i < f.count; ++i) {
        const Work &w = job.work(i), &e = f.works[i];
        require(w.tx_offset == e.tx_offset && w.tx_bytes == e.tx_bytes && w.rx_bytes == e.rx_bytes &&
                w.m0 == e.m0 && w.n0 == e.n0 && w.m_valid == e.m_valid && w.n_valid == e.n_valid,
                "work metadata mismatch");
        for (std::size_t row = 0; row < e.m_valid; ++row) {
            const OutputRowCopy got = job.copy_row(i, row), expected = f.copies[copy_index++];
            require(got.src_offset == expected.src_offset && got.dst_offset == expected.dst_offset &&
                    got.length == expected.length, "copy descriptor mismatch");
        }
        rejects([&] { (void)job.copy_row(i, e.m_valid); });
    }
    rejects([&] { (void)job.copy_row(f.count, 0); });
    rejects([&] { (void)job.work(f.count); });
    rejects([&] { (void)job.work(static_cast<std::size_t>(-1)); });
    for (unsigned z : {0U, 255U}) {
        in.za = static_cast<std::uint8_t>(z);
        PreparedJob endpoint(f.projection, in);
        require(endpoint.tx() == read_file(dir + "/" + f.name + (z ? "_za255.bin" : "_za0.bin")),
                "Za endpoint full-slot mismatch");
    }
    std::transform(a.begin(), a.end(), a.begin(), [](std::uint8_t x) { return static_cast<std::uint8_t>(x ^ 0x5a); });
    for (std::size_t i = 0; i < b.size(); ++i) {
        unsigned char v = 0;
        std::memcpy(&v, &b[i], 1);
        v ^= 0x35;
        std::memcpy(&b[i], &v, 1);
    }
    require(job.tx() == golden, "snapshot changed after caller tensor mutation");
    in.za = static_cast<std::uint8_t>(f.za ^ 0xa5);
    PreparedJob changed(f.projection, in);
    require(changed.tx() == read_file(dir + "/" + f.name + "_changed.bin"), "changed operands/Za mismatch");
    MatrixInputs bad = in;
    bad.rows++; rejects([&] { PreparedJob x(f.projection, bad); });
    bad = in; bad.k++; rejects([&] { PreparedJob x(f.projection, bad); });
    bad = in; bad.cols++; rejects([&] { PreparedJob x(f.projection, bad); });
    bad = in; --bad.a_bytes; rejects([&] { PreparedJob x(f.projection, bad); });
    bad = in; ++bad.a_bytes; rejects([&] { PreparedJob x(f.projection, bad); });
    bad = in; --bad.b_bytes; rejects([&] { PreparedJob x(f.projection, bad); });
    bad = in; ++bad.b_bytes; rejects([&] { PreparedJob x(f.projection, bad); });
    bad = in; bad.a = nullptr; rejects([&] { PreparedJob x(f.projection, bad); });
    bad = in; bad.b = nullptr; rejects([&] { PreparedJob x(f.projection, bad); });
    rejects([&] { PreparedJob x(static_cast<Projection>(999), in); });
    std::cout << "PASS " << f.name << " full slots, metadata, snapshot, repack and negatives\n";
}
int main(int argc, char **argv) {
    try {
        require(argc == 2, "fixture directory required");
        run(argv[1], fixture_out); run(argv[1], fixture_ffn3);
        return 0;
    } catch (const std::exception &e) { std::cerr << "FAIL: " << e.what() << '\n'; return 1; }
}
