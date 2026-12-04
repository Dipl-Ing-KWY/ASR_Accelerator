#include "linux_ffn3_matrix_port.h"
#include "fixed_projection_sha256.h"

#include <algorithm>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using namespace asr;
constexpr std::size_t kABytes = 20480;
constexpr std::size_t kBBytes = 122880;
constexpr std::size_t kCBytes = 24576;
constexpr std::size_t kCElements = 6144;
constexpr char kRawBHash[] = "3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3";
static_assert(sizeof(asr_matrix_job_v1) == 32, "pinned pointer-free W0 submit ABI");
static_assert(ASR_MATRIX_SUBMIT_V1 == 0x40205030u, "pinned W0 submit ioctl number");

void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

std::vector<std::uint8_t> read_file(const char* path) {
    std::ifstream input(path, std::ios::binary);
    check(bool(input), "fixture open");
    std::vector<std::uint8_t> bytes(std::istreambuf_iterator<char>(input), {});
    check(!input.bad(), "fixture read");
    return bytes;
}

std::vector<std::int32_t> oracle(const std::vector<std::uint8_t>& a,
                                 const std::vector<std::uint8_t>& raw_b,
                                 std::uint8_t za) {
    check(a.size() == kABytes && raw_b.size() == kBBytes, "oracle fixture extent");
    std::vector<std::int32_t> output(kCElements);
    for (std::size_t m = 0; m < 32; ++m) {
        for (std::size_t n = 0; n < 192; ++n) {
            std::int64_t sum = 0;
            for (std::size_t k = 0; k < 640; ++k) {
                const auto weight = static_cast<std::int8_t>(raw_b[k * 192 + n]);
                sum += (static_cast<int>(a[m * 640 + k]) - za) * weight;
            }
            check(sum >= INT32_MIN && sum <= INT32_MAX, "oracle INT32 range");
            output[m * 192 + n] = static_cast<std::int32_t>(sum);
        }
    }
    return output;
}

std::vector<std::uint8_t> packed_b(const std::vector<std::uint8_t>& raw) {
    check(raw.size() == kBBytes, "packed B input extent");
    std::vector<std::uint8_t> panel(kBBytes);
    for (std::size_t n = 0; n < 192; ++n)
        for (std::size_t k = 0; k < 640; ++k)
            panel[(n / 16 * 640 + k) * 16 + n % 16] = raw[k * 192 + n];
    return panel;
}

enum class Fault {
    none, submit_uncertain, generation, node, status, error, rd_bytes, wr_bytes,
    rd_pending, wr_pending, irq_quiescence, cpu_acquire, short_read, a_write,
    descriptor_echo, allocation_denied, allocation_extent, allocation_handle_collision,
    changed_clock_after_stage, changed_identity_after_stage
};

struct Calls {
    unsigned query = 0;
    unsigned allocate = 0;
    unsigned b_writes = 0;
    unsigned a_writes = 0;
    unsigned submits = 0;
    unsigned reads = 0;
    unsigned quarantines = 0;
};

class MockKernelSession final : public hal::W0KernelSession {
public:
    explicit MockKernelSession(Fault fault = Fault::none, Calls* observer = nullptr)
        : fault(fault), observer(observer) {}
    ~MockKernelSession() override {
        if (observer) *observer = calls;
    }

    bool query(hal::W0KernelAttestation* result) override {
        ++calls.query;
        if (!result) return false;
        *result = attestation;
        if ((fault == Fault::changed_clock_after_stage ||
             fault == Fault::changed_identity_after_stage) && calls.query >= 3) {
            if (fault == Fault::changed_clock_after_stage)
                result->clock.fclk0_ctrl = 0x00600600;
            else
                result->identity ^= 1;
        }
        return query_ok;
    }

    bool allocate_fixed_ffn3(hal::W0KernelFfn3Buffers* result) override {
        ++calls.allocate;
        if (!result || fault == Fault::allocation_denied) return false;
        *result = {{0x101, kABytes}, {0x102, kBBytes}, {0x103, kCBytes}};
        if (fault == Fault::allocation_extent) result->b.bytes--;
        if (fault == Fault::allocation_handle_collision) result->c.handle = result->b.handle;
        return true;
    }

    bool seal_fixed_ffn3_b(std::uint32_t handle,
                           const std::uint8_t* source, std::size_t bytes) override {
        if (!source || handle != 0x102 || bytes != kBBytes) return false;
            ++calls.b_writes;
            b.assign(source, source + bytes);
            return true;
    }

    bool stage_ffn3_a(std::uint32_t handle, const std::uint8_t* source,
                      std::size_t bytes) override {
        ++calls.a_writes;
        if (!source || handle != 0x101 || bytes != kABytes || fault == Fault::a_write)
            return false;
        a.assign(source, source + bytes);
        return true;
    }

    bool discard_staged_a(std::uint32_t handle) noexcept override {
        if (handle != 0x101) return false;
        a.clear();
        return true;
    }

    bool submit(const asr_matrix_job_v1& descriptor,
                hal::W0KernelCompletion* result) override {
        ++calls.submits;
        last_descriptor = descriptor;
        check(result != nullptr, "completion destination");
        if (fault == Fault::submit_uncertain) return false;
        check(a.size() == kABytes && b.size() == kBBytes, "submit before whole buffers ready");
        result->descriptor = descriptor;
        if (fault == Fault::descriptor_echo)
            result->descriptor.generation_lo++;
        c = oracle(a, unpack_b(), static_cast<std::uint8_t>(descriptor.za));
        result->terminal = {generation(descriptor), 2, 0, 2, 143360, 24576, 0, 0};
        result->irq_quiesced = true;
        result->c_acquired_for_cpu = true;
        switch (fault) {
        case Fault::generation: ++result->terminal.generation; break;
        case Fault::node: result->terminal.node = 1; break;
        case Fault::status: result->terminal.status = 1; break;
        case Fault::error: result->terminal.error = 1; break;
        case Fault::rd_bytes: --result->terminal.rd_bytes; break;
        case Fault::wr_bytes: --result->terminal.wr_bytes; break;
        case Fault::rd_pending: result->terminal.rd_pending = 1; break;
        case Fault::wr_pending: result->terminal.wr_pending = 1; break;
        case Fault::irq_quiescence: result->irq_quiesced = false; break;
        case Fault::cpu_acquire: result->c_acquired_for_cpu = false; break;
        default: break;
        }
        a.clear();
        return true;
    }

    std::size_t read_retired_ffn3_c(std::uint32_t handle, std::uint64_t generation,
                                    std::uint8_t* destination, std::size_t capacity) override {
        ++calls.reads;
        check(handle == 0x103 && generation == calls.submits && destination && capacity == kCBytes,
              "private C whole-buffer read");
        for (std::size_t i = 0; i < c.size(); ++i) {
            const auto word = static_cast<std::uint32_t>(c[i]);
            for (unsigned byte = 0; byte < 4; ++byte)
                destination[4 * i + byte] = static_cast<std::uint8_t>(word >> (8 * byte));
        }
        if (fault == Fault::short_read) {
            std::fill(destination + 32, destination + capacity, 0xee);
            return capacity - 1;
        }
        return capacity;
    }

    void quarantine_permanently() noexcept override {
        ++calls.quarantines;
        permanently_quarantined = true;
    }

    static std::uint64_t generation(const asr_matrix_job_v1& d) {
        return (std::uint64_t(d.generation_hi) << 32) | d.generation_lo;
    }

    std::vector<std::uint8_t> unpack_b() const {
        check(b.size() == kBBytes, "packed B size");
        std::vector<std::uint8_t> raw(kBBytes);
        for (std::size_t n = 0; n < 192; ++n)
            for (std::size_t k = 0; k < 640; ++k)
                raw[k * 192 + n] = b[(n / 16 * 640 + k) * 16 + n % 16];
        return raw;
    }

    void set_good_attestation() {
        attestation.contract_version = 1;
        attestation.identity = 0x4d4a5631;
        attestation.build = 0xf6060002;
        attestation.config = 0xf6064001;
        attestation.abi = 1;
        attestation.clock.fclk0_ctrl = 0x00300600;
        attestation.clock.fclk0_gate = 0;
        attestation.clock.iopll_ctrl = 0x00036000;
        attestation.clock.boot_mode = 0;
        attestation.clock.pll_status = 0x3f;
        attestation.clock.ps_hz = 33333333;
        attestation.clock.ccf_hz = 99999999;
        attestation.clock.ccf_enabled = 1;
        attestation.exclusive_irq = true;
        attestation.owner_idle = true;
        attestation.irq_disabled = true;
        attestation.permanently_owned_backing = true;
        attestation.no_userspace_mmap = true;
        attestation.no_release_on_close = true;
        attestation.no_unbind_or_reprobe = true;
        attestation.verified_fixed_pool = true;
    }

    Fault fault;
    Calls* observer;
    Calls calls;
    hal::W0KernelAttestation attestation{};
    bool query_ok = true;
    bool permanently_quarantined = false;
    asr_matrix_job_v1 last_descriptor{};
    std::vector<std::uint8_t> a, b;
    std::vector<std::int32_t> c;
};

std::unique_ptr<hal::MatrixJobBackend> make_backend(
    std::unique_ptr<MockKernelSession> session, bool enabled = true,
    MockKernelSession** inspected = nullptr) {
    if (inspected) *inspected = session.get();
    auto port = hal::make_linux_ffn3_matrix_port(std::move(session), enabled);
    return std::unique_ptr<hal::MatrixJobBackend>(
        new hal::MatrixJobBackend(std::move(port)));
}

std::unique_ptr<MockKernelSession> make_session(Fault fault, Calls* observer = nullptr) {
    auto session = std::unique_ptr<MockKernelSession>(new MockKernelSession(fault, observer));
    session->set_good_attestation();
    return session;
}

void expect_rejected_without_allocation(hal::W0KernelAttestation bad) {
    Calls observed;
    auto session = make_session(Fault::none, &observed);
    session->attestation = bad;
    bool rejected = false;
    try { (void)make_backend(std::move(session)); }
    catch (const std::runtime_error&) { rejected = true; }
    check(rejected && observed.query == 1 && observed.allocate == 0,
          "invalid attestation passed pre-allocation admission");
}

void test_disabled_and_attestation() {
    Calls observed;
    auto disabled = make_session(Fault::none, &observed);
    bool rejected = false;
    try { (void)make_backend(std::move(disabled), false); }
    catch (const std::runtime_error&) { rejected = true; }
    check(rejected && observed.query == 0 && observed.allocate == 0 &&
          observed.submits == 0, "default-off factory contacted session");

    MockKernelSession good;
    good.set_good_attestation();
    hal::W0KernelAttestation bad = good.attestation;
    bad.contract_version++;
    expect_rejected_without_allocation(bad);
    bad = good.attestation; bad.identity++;
    expect_rejected_without_allocation(bad);
    bad = good.attestation; bad.build = 0xf6060001;
    expect_rejected_without_allocation(bad);
    bad = good.attestation; bad.abi++;
    expect_rejected_without_allocation(bad);
    bad = good.attestation; bad.clock.fclk0_ctrl = 0x00600600;
    expect_rejected_without_allocation(bad);
    bad = good.attestation; bad.clock.iopll_ctrl |= ASR_W0_IOPLL_BYPASS_FORCE;
    expect_rejected_without_allocation(bad);
    bad = good.attestation; bad.clock.fclk0_gate = 1;
    expect_rejected_without_allocation(bad);
    bad = good.attestation; bad.clock.pll_status = 0;
    expect_rejected_without_allocation(bad);
    bad = good.attestation; bad.clock.ccf_hz = 50000000;
    expect_rejected_without_allocation(bad);
    auto reject_flag = [&](auto field) {
        bad = good.attestation;
        bad.*field = false;
        expect_rejected_without_allocation(bad);
    };
    reject_flag(&hal::W0KernelAttestation::exclusive_irq);
    reject_flag(&hal::W0KernelAttestation::owner_idle);
    reject_flag(&hal::W0KernelAttestation::irq_disabled);
    reject_flag(&hal::W0KernelAttestation::permanently_owned_backing);
    reject_flag(&hal::W0KernelAttestation::no_userspace_mmap);
    reject_flag(&hal::W0KernelAttestation::no_release_on_close);
    reject_flag(&hal::W0KernelAttestation::no_unbind_or_reprobe);
    reject_flag(&hal::W0KernelAttestation::verified_fixed_pool);

    Calls no_query_observed;
    auto no_query = make_session(Fault::none, &no_query_observed);
    no_query->query_ok = false;
    rejected = false;
    try { (void)make_backend(std::move(no_query)); }
    catch (const std::runtime_error&) { rejected = true; }
    check(rejected && no_query_observed.query == 1 && no_query_observed.allocate == 0,
          "failed query allocated backing");
}

void test_allocation_rejections(const std::vector<std::uint8_t>& raw_b) {
    for (Fault fault : {Fault::allocation_denied, Fault::allocation_extent,
                        Fault::allocation_handle_collision}) {
        auto session = make_session(fault);
        auto* observed = session.get();
        auto backend = make_backend(std::move(session));
        // The adapter rejects allocation metadata before sealing B.
        bool rejected = false;
        try { backend->bind_constant(2, reinterpret_cast<const std::int8_t*>(raw_b.data()), raw_b.size()); }
        catch (const std::exception&) { rejected = true; }
        check(rejected && observed->calls.allocate == 1 && observed->calls.submits == 0 &&
              observed->calls.quarantines == 1,
              "invalid allocation did not quarantine before B seal or submit");
    }
}

void test_success(const std::vector<std::uint8_t>& a,
                  const std::vector<std::uint8_t>& raw_b) {
    auto session = make_session(Fault::none);
    auto* observed = session.get();
    auto backend = make_backend(std::move(session));
    backend->bind_constant(2, reinterpret_cast<const std::int8_t*>(raw_b.data()), raw_b.size());
    backend->bind_constant(2, reinterpret_cast<const std::int8_t*>(raw_b.data()), raw_b.size());
    check(observed->calls.b_writes == 1 && observed->calls.allocate == 1,
          "fixed B was not reused after one install");
    fixed::RunContext first({1, 1, 1});
    const auto c0 = backend->run(2, a.data(), a.size(), 1, first);
    check(c0 == oracle(a, raw_b, 1), "first MatrixBackend result differs from independent oracle");
    auto second_a = a;
    for (std::size_t i = 0; i < second_a.size(); ++i)
        second_a[i] = static_cast<std::uint8_t>(second_a[i] ^ static_cast<std::uint8_t>(i * 13 + 19));
    fixed::RunContext second({1, 1, 2});
    const auto c1 = backend->run(2, second_a.data(), second_a.size(), 7, second);
    check(c1 == oracle(second_a, raw_b, 7), "second MatrixBackend result differs from oracle");
    check(observed->calls.submits == 2 && observed->calls.a_writes == 2 &&
          observed->calls.reads == 2 && observed->calls.quarantines == 0 &&
          observed->last_descriptor.node == 2 && observed->last_descriptor.abi == 1 &&
          observed->last_descriptor.za == 7 && MockKernelSession::generation(observed->last_descriptor) == 2,
          "successful descriptor/reuse transaction counts mismatch");
}

void test_private_c_read_is_atomic(const std::vector<std::uint8_t>& a,
                                   const std::vector<std::uint8_t>& raw_b) {
    auto session = make_session(Fault::short_read);
    auto* observed = session.get();
    auto port = hal::make_linux_ffn3_matrix_port(
        std::unique_ptr<hal::W0KernelSession>(session.release()), true);
    const auto panel = packed_b(raw_b);
    const auto handles = port->install(2, panel);
    port->stage_a(handles.a, a.data(), a.size());
    const asr_matrix_job_v1 descriptor{1, 2, 1, 0, handles.a, handles.b, handles.c, 1};
    fixed::RunContext context({4, 7, 1});
    const auto completion = port->submit(descriptor, context);
    check(completion.status == fixed::BackendStatus::success &&
          completion.generation == 1 && completion.irq_retired,
          "short-C fixture did not pass valid completion");

    std::vector<std::int32_t> destination(kCElements, 0x13572468);
    bool rejected = false;
    try { port->read_c(handles.c, destination.data(), destination.size()); }
    catch (const std::runtime_error&) { rejected = true; }
    check(rejected && observed->calls.reads == 1 && observed->calls.quarantines == 1,
          "short C was not quarantined");
    check(std::all_of(destination.begin(), destination.end(),
                      [](std::int32_t value) { return value == 0x13572468; }),
          "short C read partially changed caller destination");
}

void test_failure_matrix(const std::vector<std::uint8_t>& a,
                         const std::vector<std::uint8_t>& raw_b) {
    for (Fault fault : {Fault::submit_uncertain, Fault::descriptor_echo, Fault::generation, Fault::node,
                        Fault::status, Fault::error, Fault::rd_bytes, Fault::wr_bytes,
                        Fault::rd_pending, Fault::wr_pending, Fault::irq_quiescence,
                        Fault::cpu_acquire, Fault::short_read,
                        Fault::changed_clock_after_stage, Fault::changed_identity_after_stage}) {
        auto session = make_session(fault);
        auto* observed = session.get();
        auto backend = make_backend(std::move(session));
        backend->bind_constant(2, reinterpret_cast<const std::int8_t*>(raw_b.data()), raw_b.size());
        fixed::RunContext context({4, 7, 1});
        bool failed = false;
        std::vector<std::int32_t> caller_output;
        try {
            caller_output = backend->run(2, a.data(), a.size(), 1, context);
        } catch (const std::exception&) {
            failed = true;
        }
        check(failed && caller_output.empty(), "invalid completion exposed output");
        const unsigned expected_submits =
            fault == Fault::changed_clock_after_stage ||
            fault == Fault::changed_identity_after_stage ? 0u : 1u;
        check(observed->calls.submits == expected_submits,
              "failed, invalidated, or uncertain submit had wrong exchange count");
        check(observed->calls.quarantines == 1 && observed->permanently_quarantined,
              "failed transaction did not quarantine permanently");
        const unsigned expected_reads = fault == Fault::short_read ? 1u : 0u;
        check(observed->calls.reads == expected_reads,
              "C read did not follow only a validated completion");
        const unsigned submits = observed->calls.submits;
        fixed::RunContext retry({4, 7, 2});
        bool offline = false;
        try { (void)backend->run(2, a.data(), a.size(), 1, retry); }
        catch (const std::exception&) { offline = true; }
        check(offline && observed->calls.submits == submits,
              "OFFLINE owner accepted another submission");
    }
}

void test_a_write_failure(const std::vector<std::uint8_t>& a,
                          const std::vector<std::uint8_t>& raw_b) {
    auto session = make_session(Fault::a_write);
    auto* observed = session.get();
    auto backend = make_backend(std::move(session));
    backend->bind_constant(2, reinterpret_cast<const std::int8_t*>(raw_b.data()), raw_b.size());
    fixed::RunContext context({1, 1, 1});
    bool failed = false;
    try { (void)backend->run(2, a.data(), a.size(), 1, context); }
    catch (const std::exception&) { failed = true; }
    check(failed && observed->calls.submits == 0 && observed->permanently_quarantined,
          "failed A staging reached submission or escaped quarantine");
}

} // namespace

int main(int argc, char** argv) {
    try {
        check(argc == 3, "usage: test_linux_ffn3_matrix_port <captured-p2-a.bin> <pinned-p2-b.bin>");
        const auto a = read_file(argv[1]);
        const auto raw_b = read_file(argv[2]);
        check(a.size() == kABytes && raw_b.size() == kBBytes &&
              fixed::Sha256Hex(raw_b.data(), raw_b.size()) == kRawBHash,
              "captured FFN3 A or pinned B identity changed");
        test_disabled_and_attestation();
        test_allocation_rejections(raw_b);
        test_success(a, raw_b);
        test_a_write_failure(a, raw_b);
        test_private_c_read_is_atomic(a, raw_b);
        test_failure_matrix(a, raw_b);
        std::cout << "PASS FFN3 Linux MatrixPort HOST contract: opt-in and attestation fail-closed; "
                  << "fixed B reused; 2 exact INT32 host-oracle jobs; terminal/read failure matrix quarantined; "
                  << "clock/identity revalidated before submit; no retry or invalid output\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "FAIL FFN3 Linux MatrixPort HOST contract: " << error.what() << '\n';
        return 1;
    }
}
