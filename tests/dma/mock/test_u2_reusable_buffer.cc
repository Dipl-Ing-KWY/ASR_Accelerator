#include "job_planner.h"
#include "fixed_projection_sha256.h"

#include <cstdint>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <vector>

using namespace asr::hal;

static void check(bool condition, const char *message) {
    if (!condition) throw std::runtime_error(message);
}

int main() {
    try {
        const std::uint8_t abc[] = {'a', 'b', 'c'};
        check(asr::fixed::Sha256Hex(abc, sizeof(abc)) ==
              "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
              "M4 SHA-256 identity helper differs from the standard vector");
        const std::uint8_t a0[] = {1, 2, 3, 4};
        const std::uint8_t a1[] = {9, 8, 7, 6};
        const std::int8_t b[] = {11, 12, 21, 22, 31, 32, 41, 42};
        const MatrixInputs first = {1, 4, 2, a0, sizeof(a0), b, sizeof(b), 3};
        const MatrixInputs alternate = {1, 4, 2, a1, sizeof(a1), b, sizeof(b), 7};
        const std::vector<std::uint8_t> expected0 = {3,0,0,0,0,0,0,0,1,2,3,4,11,12,21,22,31,32,41,42};
        const std::vector<std::uint8_t> expected1 = {7,0,0,0,0,0,0,0,9,8,7,6,11,12,21,22,31,32,41,42};
        const PacketTemplate packet = BuildPacketTemplate(Projection::out, b, sizeof(b));
        std::shared_ptr<ReusablePacketBuffer> slot(new ReusablePacketBuffer());
        const std::uint8_t *stable_address = nullptr;
        {
            PackTiming timing;
            const PreparedJob job(Projection::out, first, packet, slot, &timing);
            check(job.tx() == expected0, "first reusable packet differs from independent bytes");
            check(job.dynamic_bytes() == 5, "dynamic byte ledger mismatch");
            stable_address = job.tx().data();
            bool overlap_rejected = false;
            try { PreparedJob overlap(Projection::out, first, packet, slot); }
            catch (const std::logic_error &) { overlap_rejected = true; }
            check(overlap_rejected, "overlapping reusable slot lease accepted");
            bool inspect_rejected = false;
            try { (void)slot->capacity(); } catch (const std::logic_error &) { inspect_rejected = true; }
            check(inspect_rejected, "live reusable slot was inspected");
        }
        {
            const PreparedJob job(Projection::out, alternate, packet, slot);
            check(job.tx().data() == stable_address, "reusable TX allocation changed");
            check(job.tx() == expected1, "alternate A/Za bytes retained stale data");
        }
        {
            const PreparedJob job(Projection::out, first, packet, slot);
            check(job.tx().data() == stable_address && job.tx() == expected0,
                  "returning A/Za did not restore exact packet bytes");
        }
        const PacketTemplate equal_b_new_identity = BuildPacketTemplate(Projection::out, b, sizeof(b));
        bool identity_rejected = false;
        try { PreparedJob wrong(Projection::out, first, equal_b_new_identity, slot); }
        catch (const std::invalid_argument &) { identity_rejected = true; }
        check(identity_rejected, "slot silently rebound to another template identity");
        std::shared_ptr<ReusablePacketBuffer> replacement(new ReusablePacketBuffer());
        check(PreparedJob(Projection::out, first, equal_b_new_identity, replacement).tx() == expected0,
              "replacement buffer did not bind the new immutable template identity");
        std::cout << "PASS U2 reusable buffer exclusivity, template identity, alternating dynamic bytes\n";
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "FAIL U2 reusable buffer: " << error.what() << '\n';
        return 1;
    }
}
