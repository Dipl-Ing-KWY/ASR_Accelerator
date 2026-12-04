#ifndef ASR_TEST_FFN3_REPLAY_MATRIX_PORT_H
#define ASR_TEST_FFN3_REPLAY_MATRIX_PORT_H

#include "matrix_job_backend.h"
#include "asr_matrix_w0_review.h"
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <memory>
#include <map>
#include <string>
#include <vector>

namespace asr { namespace test {

struct ReplayCounts {
    std::uint64_t installs = 0;
    std::uint64_t stages = 0;
    std::uint64_t submits = 0;
    std::uint64_t rtl_terminals = 0;
    std::uint64_t rtl_acks = 0;
    std::uint64_t c_reads = 0;
    std::uint64_t quarantines = 0;
    std::uint64_t c_bytes = 0;
};

// Test-only adapter: stages captured bytes through MatrixJobBackend, validates
// actual XSim terminal/ACK records, and replays its private-C dump. Its addresses
// are sentinel values for the software lease predicate, never physical mappings.
class Ffn3ReplayMatrixPort final : public hal::MatrixPort {
public:
    explicit Ffn3ReplayMatrixPort(const std::filesystem::path& fixture_dir,
                                  bool inject_late_generation = false);
    ~Ffn3ReplayMatrixPort() override;

    hal::MatrixHandles install(unsigned node,
                               const std::vector<std::uint8_t>& panel) override;
    void stage_a(std::uint32_t handle, const std::uint8_t* data,
                 std::size_t size) override;
    void discard_staged_a(std::uint32_t handle) noexcept override;
    hal::MatrixCompletion submit(const asr_matrix_job_v1& descriptor,
                                 const fixed::RunContext& run) override;
    void read_c(std::uint32_t handle, std::int32_t* dst,
                std::size_t elements) override;
    void quarantine() noexcept override;

    ReplayCounts counts() const noexcept;
    enum asr_matrix_owner_state owner_state() const noexcept;
    bool has_unpublished_c() const noexcept;

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

struct ReplayManifest {
    std::filesystem::path root;
    std::map<std::string,std::string> fields;
    std::vector<std::uint8_t> a[2], b, rtl_c[2], golden_c[2];
    std::uint8_t za[2]{};
    asr_w0_terminal terminal[2]{};
    bool ack_valid[2]{};
};
ReplayManifest load_replay_manifest(const std::filesystem::path& fixture_dir);
const std::vector<std::uint8_t>& replay_a(const ReplayManifest&, unsigned index);
const std::vector<std::uint8_t>& replay_golden_c(const ReplayManifest&, unsigned index);
std::uint8_t replay_za(const ReplayManifest&, unsigned index);

}} // namespace asr::test

#endif
