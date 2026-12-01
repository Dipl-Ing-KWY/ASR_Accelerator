#include "job_planner.h"
#include "fixture.h"

#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

using namespace asr::hal;

static void check(bool ok, const char *what) {
    if (!ok) throw std::runtime_error(what);
}
static std::vector<std::uint8_t> read_file(const std::string &path) {
    std::ifstream f(path.c_str(), std::ios::binary);
    check(bool(f), "cannot open fixture");
    return std::vector<std::uint8_t>((std::istreambuf_iterator<char>(f)),
                                     std::istreambuf_iterator<char>());
}
template <class F> static void rejects(F f) {
    bool rejected = false;
    try { f(); } catch (const std::exception &) { rejected = true; }
    check(rejected, "invalid packet preparation accepted");
}

static void verify(const std::string &dir, const Fixture &f) {
    const std::vector<std::uint8_t> a = read_file(dir + "/" + f.name + "_a.bin");
    const std::vector<std::uint8_t> raw_b = read_file(dir + "/" + f.name + "_b.bin");
    std::vector<std::int8_t> b(raw_b.size());
    std::memcpy(b.data(), raw_b.data(), raw_b.size());
    const std::vector<std::uint8_t> golden = read_file(dir + "/" + f.name + "_gold.bin");
    MatrixInputs in = {f.rows, f.k, f.cols, a.data(), a.size(), b.data(), b.size(), f.za};

    // Baseline constructor is the existing independent full-packet oracle gate.
    const PreparedJob baseline(f.projection, in);
    check(baseline.tx() == golden, "baseline packet differs from frozen oracle");

    // The template must own B bytes and leave A, Za, and slot padding neutral.
    const PacketTemplate packet_template = BuildPacketTemplate(f.projection, b.data(), b.size());
    check(packet_template.projection() == f.projection && packet_template.size() == golden.size(),
          "template identity or byte length mismatch");
    std::vector<std::uint8_t> zero_a(a.size(), 0);
    MatrixInputs zero_in = {f.rows, f.k, f.cols, zero_a.data(), zero_a.size(),
                            b.data(), b.size(), 0};
    check(PreparedJob(f.projection, zero_in, packet_template).tx() ==
              PreparedJob(f.projection, zero_in).tx(),
          "template is not the neutral-A/Za packet oracle");

    // Reusing a template creates a complete private packet snapshot.
    const PreparedJob reused(f.projection, in, packet_template);
    check(reused.tx() == golden, "template-built packet differs from frozen full bytes");
    const std::vector<std::uint8_t> returned_snapshot = reused.tx();
    std::fill(b.begin(), b.end(), 0);
    check(reused.tx() == returned_snapshot,
          "prepared packet borrowed or changed with caller-owned storage");
    check(baseline.tx() == golden, "baseline TX snapshot changed after caller storage mutation");

    // Equal bytes at another address make an equivalent template; changed B bytes
    // must produce different B segments while dynamic A/Za remain freshly overlaid.
    const std::vector<std::uint8_t> raw_b_again = read_file(dir + "/" + f.name + "_b.bin");
    std::vector<std::int8_t> b_copy(raw_b_again.size());
    std::memcpy(b_copy.data(), raw_b_again.data(), raw_b_again.size());
    const PacketTemplate same_template = BuildPacketTemplate(f.projection, b_copy.data(), b_copy.size());
    check(same_template.size() == packet_template.size() && same_template.projection() == packet_template.projection(),
          "equal-byte template geometry mismatch");
    MatrixInputs same_in = {f.rows, f.k, f.cols, a.data(), a.size(), b_copy.data(), b_copy.size(), f.za};
    const std::vector<std::uint8_t> same_bytes_packet = PreparedJob(f.projection, same_in, same_template).tx();
    check(same_bytes_packet == golden,
          "same B bytes at a different address changed packet bytes");

    std::vector<std::uint8_t> changed_a = a;
    for (std::size_t i = 0; i < changed_a.size(); ++i) changed_a[i] ^= 0x5a;
    MatrixInputs changed_a_in = {f.rows, f.k, f.cols, changed_a.data(), changed_a.size(),
                                 b_copy.data(), b_copy.size(), f.za};
    const PreparedJob a_overlay(f.projection, changed_a_in, same_template);
    check(a_overlay.tx() == PreparedJob(f.projection, changed_a_in).tx(),
          "changed A was not overlaid on reusable B template");

    std::vector<std::int8_t> changed_b = b_copy;
    for (std::size_t i = 0; i < changed_b.size(); ++i) {
        std::uint8_t u;
        std::memcpy(&u, &changed_b[i], 1);
        u ^= 0x35;
        std::memcpy(&changed_b[i], &u, 1);
    }
    const PacketTemplate changed_template = BuildPacketTemplate(f.projection, changed_b.data(), changed_b.size());
    check(changed_template.size() == same_template.size(), "changed template geometry mismatch");
    MatrixInputs changed_in = {f.rows, f.k, f.cols, changed_a.data(), changed_a.size(), changed_b.data(), changed_b.size(),
                               static_cast<std::uint8_t>(f.za ^ 0xa5)};
    const PreparedJob changed(f.projection, changed_in, changed_template);
    check(changed.tx() == PreparedJob(f.projection, changed_in).tx(),
          "changed B/A/Za template path differs from fresh full pack");
    const std::vector<std::uint8_t> changed_oracle = read_file(dir + "/" + f.name + "_changed.bin");
    if (changed.tx() != changed_oracle) {
        std::size_t at = 0;
        while (at < changed_oracle.size() && changed.tx()[at] == changed_oracle[at]) ++at;
        throw std::runtime_error("changed B/A/Za differs from oracle at " + std::to_string(at) +
                                 " got=" + std::to_string(changed.tx()[at]) +
                                 " expected=" + std::to_string(changed_oracle[at]));
    }
    check(changed.tx() != same_bytes_packet, "changed B bytes left old packet contents in place");
    check(PreparedJob(f.projection, same_in, packet_template).tx() == golden,
          "template did not retain owned B bytes after source storage mutation");

    // A caller-owned slot is initialized once and then reused for alternating
    // A/Za snapshots. Every dynamic byte must be overwritten on each lease.
    std::shared_ptr<ReusablePacketBuffer> slot(new ReusablePacketBuffer());
    const std::uint8_t *slot_address = nullptr;
    {
        const PreparedJob first(f.projection, same_in, packet_template, slot);
        check(first.tx() == golden, "first reusable slot packet differs from frozen oracle");
        slot_address = first.tx().data();
        rejects([&] { PreparedJob overlap(f.projection, same_in, packet_template, slot); });
        rejects([&] { (void)slot->capacity(); });
        check(first.tx() == golden, "rejected overlapping lease modified active packet bytes");
    }
    MatrixInputs changed_dynamic = changed_a_in;
    changed_dynamic.b = b_copy.data();
    changed_dynamic.b_bytes = b_copy.size();
    changed_dynamic.za = static_cast<std::uint8_t>(f.za ^ 0xa5);
    {
        const PreparedJob second(f.projection, changed_dynamic, packet_template, slot);
        check(second.tx().data() == slot_address,
              "reusable packet storage was reallocated for the same template");
        check(second.tx() == PreparedJob(f.projection, changed_dynamic).tx(),
              "reused slot leaked stale A or Za bytes");
    }
    {
        const PreparedJob third(f.projection, same_in, packet_template, slot);
        check(third.tx().data() == slot_address && third.tx() == golden,
              "alternating back to original A/Za retained stale dynamic bytes");
    }
    rejects([&] { PreparedJob wrong(f.projection, same_in, same_template, slot); });
    std::shared_ptr<ReusablePacketBuffer> replacement(new ReusablePacketBuffer());
    check(PreparedJob(f.projection, same_in, same_template, replacement).tx() == golden,
          "replacement reusable slot did not bind an equal-byte template");

    MatrixInputs invalid = in;
    ++invalid.k;
    rejects([&] { PreparedJob bad(f.projection, invalid, same_template); });
    const std::string other_name = f.projection == Projection::out ? "ffn3" : "out";
    const std::vector<std::uint8_t> other_raw = read_file(dir + "/" + other_name + "_b.bin");
    std::vector<std::int8_t> other_b(other_raw.size());
    std::memcpy(other_b.data(), other_raw.data(), other_raw.size());
    const Projection other_projection = f.projection == Projection::out ? Projection::ffn3 : Projection::out;
    const PacketTemplate mismatched = BuildPacketTemplate(other_projection, other_b.data(), other_b.size());
    rejects([&] { PreparedJob bad(f.projection, in, mismatched); });
    rejects([&] { BuildPacketTemplate(f.projection, b_copy.data(), b_copy.size() - 1); });
    rejects([&] { BuildPacketTemplate(static_cast<Projection>(999), b_copy.data(), b_copy.size()); });
    std::cout << "PASS " << f.name << " template reuse, ownership, dynamic overlay, B change, padding, invalid shape\n";
}

int main(int argc, char **argv) {
    try {
        check(argc == 2, "fixture directory required");
        verify(argv[1], fixture_out);
        verify(argv[1], fixture_ffn3);
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "FAIL: " << e.what() << '\n';
        return 1;
    }
}
