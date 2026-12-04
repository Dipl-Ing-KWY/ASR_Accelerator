#include "ffn3_replay_matrix_port.h"
#include "fixed_projection_sha256.h"
#include "sherpa_adapter.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iostream>
#include <utility>

namespace {
using asr::fixed::BackendStatus;
constexpr std::size_t kRows = 32, kK = 640, kN = 192;
constexpr std::uint32_t kA = 1, kB = 2, kC = 3;
constexpr char kPanelSha[] =
    "3d1f25e2af9b596f2fffe3b0272086eeaff7c3cd30457852204a64754dbf6f36";

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

std::uint32_t load_le32(const std::uint8_t* p) {
    return std::uint32_t(p[0]) | (std::uint32_t(p[1]) << 8) |
           (std::uint32_t(p[2]) << 16) | (std::uint32_t(p[3]) << 24);
}

// Synchronous HOST-only fixture transport. No handles map to operating system
// resources. Only the exact prior XSim audio activation carries an RTL record.
class AudioPort final : public asr::hal::MatrixPort {
public:
    explicit AudioPort(const char* fixture)
        : witness_(asr::test::load_replay_manifest(fixture)) {
        check(asr::fixed::Sha256Hex(witness_.a[1].data(), witness_.a[1].size()) ==
              "f87ef71421c27e3f1f4de7e50b48cfaa0729fabf3b7c0e366d7c47f5f63f425f" &&
              asr::fixed::Sha256Hex(witness_.rtl_c[1].data(), witness_.rtl_c[1].size()) ==
              "b8a774e5978f907f85d847d94610453a8b094ebc63320b8a5e0f79e9f2e59412" &&
              witness_.za[1] == 2, "wrong XSim audio witness");
    }

    asr::hal::MatrixHandles install(unsigned node, const std::vector<std::uint8_t>& panel) override {
        check(node == 2 && b_.empty() && panel.size() == kK * kN &&
              asr::fixed::Sha256Hex(panel.data(), panel.size()) == kPanelSha,
              "expected one pinned FFN3 B panel");
        b_.resize(panel.size());
        for (std::size_t j = 0; j < kN; ++j)
            for (std::size_t k = 0; k < kK; ++k)
                b_[k * kN + j] = panel[(j / 16 * kK + k) * 16 + j % 16];
        return {kA, kB, kC};
    }

    void stage_a(std::uint32_t handle, const std::uint8_t* data, std::size_t size) override {
        check(handle == kA && data && size == kRows * kK && !b_.empty() &&
              a_.empty() && phase_ == Phase::idle && owner_.state == ASR_MATRIX_IDLE,
              "FFN3 A staging precondition");
        a_.assign(data, data + size);
    }

    void discard_staged_a(std::uint32_t handle) noexcept override {
        if (handle == kA && phase_ == Phase::idle) a_.clear();
    }

    asr::hal::MatrixCompletion submit(const asr_matrix_job_v1& descriptor,
                                      const asr::fixed::RunContext& run) override {
        check(descriptor.node == 2 && descriptor.a_handle == kA &&
              descriptor.b_handle == kB && descriptor.c_handle == kC &&
              phase_ == Phase::idle && a_.size() == kRows * kK && !run.cancelled(),
              "FFN3 submit precondition");
        // Software sentinels deliberately lie below the DDR aperture.
        const asr_matrix_span spans[] = {{kA, 0x1000, kRows * kK},
                                        {kB, 0x8000, kK * kN},
                                        {kC, 0x26000, kRows * kN * sizeof(std::int32_t)}};
        asr_matrix_dma_job job{};
        check(asr_matrix_begin(&owner_, &descriptor, spans, &job),
              "FFN3 ownership admission failed");
        check(run.identity().chunk_sequence == job.generation, "unexpected FFN3 per-Decode dispatch");
        const bool xsim = job.generation == 1;
        if (xsim)
            check(a_ == witness_.a[1] && descriptor.za == witness_.za[1],
                  "first Decode A/Za differs from XSim witness");
        compute(descriptor.za);
        unsigned irq_ack = 1;
        asr_w0_terminal terminal{job.generation, 2, 0, 2, 143360, 24576, 0, 0};
        if (xsim) {
            for (std::size_t i = 0; i < c_.size(); ++i)
                check(static_cast<std::uint32_t>(c_[i]) ==
                      load_le32(witness_.rtl_c[1].data() + sizeof(std::uint32_t) * i),
                      "first Decode HOST value differs from XSim private C");
            // Rebase the paired standalone generation onto this session.
            terminal = witness_.terminal[1];
            terminal.generation = job.generation;
            irq_ack = witness_.ack_valid[1];
        }
        source_ = xsim ? "xsim-witness" : "host-int8-reference";
        a_digest_ = asr::fixed::Sha256Hex(a_.data(), a_.size());
        za_ = descriptor.za;
        a_.clear();
        phase_ = Phase::irq;
        ack_evidence_ = irq_ack;
        const asr_w0_retire_ops ops{ack, acquire, publish};
        if (!asr_w0_finish(&owner_, &job, &terminal, &ops, this))
            return {BackendStatus::error, job.generation, 0, false};
        return {BackendStatus::success, job.generation, c_.size() * sizeof(c_[0]), true};
    }

    void read_c(std::uint32_t handle, std::int32_t* dst, std::size_t elements) override {
        check(handle == kC && dst && phase_ == Phase::published && elements == c_.size(),
              "FFN3 C publication precondition");
        std::array<std::uint8_t, kRows * kN * sizeof(std::uint32_t)> little_endian{};
        for (std::size_t i = 0; i < c_.size(); ++i) {
            const auto word = static_cast<std::uint32_t>(c_[i]);
            for (std::size_t byte = 0; byte < sizeof(word); ++byte)
                little_endian[i * sizeof(word) + byte] = static_cast<std::uint8_t>(word >> (8 * byte));
        }
        std::copy(c_.begin(), c_.end(), dst);
        std::cout << "ffn3_dispatch=" << owner_.last_generation << " source=" << source_
                  << " A_sha256=" << a_digest_ << " Za=" << za_
                  << " C_sha256=" << asr::fixed::Sha256Hex(little_endian.data(), little_endian.size())
                  << " terminal_valid=1 ack=1 acquired=1 published=1 int32=" << elements << '\n';
        phase_ = Phase::idle;
    }

    void quarantine() noexcept override {
        owner_.state = ASR_MATRIX_OFFLINE;
        phase_ = Phase::quarantined;
    }

private:
    enum class Phase { idle, irq, acked, acquired, published, quarantined };

    void compute(std::uint8_t za) {
        c_.assign(kRows * kN, 0);
        for (std::size_t m = 0; m < kRows; ++m)
            for (std::size_t k = 0; k < kK; ++k) {
                const int centered = int(a_[m * kK + k]) - za;
                for (std::size_t n = 0; n < kN; ++n) {
                    // The INT8 product sum is bounded by 640 * 255 * 128.
                    const int weight = b_[k * kN + n];
                    c_[m * kN + n] += centered * (weight < 128 ? weight : weight - 256);
                }
            }
    }

    static int ack(void* context) {
        auto& self = *static_cast<AudioPort*>(context);
        if (self.phase_ != Phase::irq || !self.ack_evidence_) return 0;
        self.phase_ = Phase::acked;
        return 1;
    }
    static int acquire(void* context) {
        auto& self = *static_cast<AudioPort*>(context);
        if (self.phase_ != Phase::acked || self.c_.size() != kRows * kN) return 0;
        self.phase_ = Phase::acquired;
        return 1;
    }
    static void publish(void* context) {
        auto& self = *static_cast<AudioPort*>(context);
        if (self.phase_ == Phase::acquired) self.phase_ = Phase::published;
    }

    const asr::test::ReplayManifest witness_;
    asr_matrix_owner owner_{ASR_MATRIX_IDLE, 0};
    Phase phase_ = Phase::idle;
    bool ack_evidence_ = false;
    std::vector<std::uint8_t> a_, b_;
    std::vector<std::int32_t> c_;
    const char* source_ = nullptr;
    std::string a_digest_;
    unsigned za_ = 0;
};

std::vector<float> read_wave(const char* path) {
    std::ifstream in(path, std::ios::binary);
    check(bool(in), "cannot open f32le waveform");
    std::vector<float> samples;
    std::uint8_t bytes[4];
    static_assert(sizeof(float) == sizeof(bytes), "requires binary32 floats");
    while (in.read(reinterpret_cast<char*>(bytes), sizeof(bytes))) {
        const auto bits = load_le32(bytes);
        float sample;
        std::memcpy(&sample, &bits, sizeof(sample));
        check(std::isfinite(sample), "nonfinite sample");
        samples.push_back(sample);
    }
    check(in.eof() && !in.bad() && in.gcount() == 0 && !samples.empty(), "invalid f32le waveform");
    return samples;
}

unsigned run_audio(asr::runtime::InferenceBackend& runtime, const std::vector<float>& audio) {
    check(runtime.Create(), "sherpa stream setup failed");
    unsigned decodes = 0;
    const auto drain_ready = [&] {
        bool ready;
        for (;;) {
            check(runtime.Ready(&ready), "sherpa readiness failed");
            if (!ready) break;
            const auto context = std::make_shared<asr::fixed::RunContext>(
                asr::fixed::RunIdentity{1, 1, ++decodes});
            check(runtime.DecodeRun(context), "sherpa Decode failed (no fallback)");
        }
    };
    for (std::size_t i = 0; i < audio.size(); i += 1600) {
        check(runtime.Feed(audio.data() + i, std::min<std::size_t>(1600, audio.size() - i),
                           16000), "sherpa Feed failed");
        drain_ready();
    }
    check(runtime.Finish(), "sherpa EOF failed");
    drain_ready();
    return decodes;
}
}  // namespace

int main(int argc, char** argv) {
    try {
        const std::string mode = argc > 1 ? argv[1] : "";
        check((mode == "cpu" && argc == 5) || (mode == "ffn3" && argc == 6),
              "use cpu MODEL TOKENS WAVE_F32LE or ffn3 MODEL TOKENS WAVE_F32LE WITNESS_FIXTURE");
        std::shared_ptr<asr::hal::MatrixJobBackend> matrix;
        if (mode == "ffn3")
            matrix = std::make_shared<asr::hal::MatrixJobBackend>(std::make_unique<AudioPort>(argv[5]));
        auto runtime = asr::runtime::make_sherpa_backend(argv[2], argv[3], matrix);
        const unsigned decodes = run_audio(*runtime, read_wave(argv[4]));
        if (matrix) {
            const auto counts = matrix->counters();
            check(decodes > 0 && counts.b_loads == 1 && counts.a_copies == decodes &&
                  counts.a_bytes == decodes * kRows * kK && counts.submits == decodes &&
                  counts.irq_retired == decodes &&
                  counts.c_bytes == decodes * kRows * kN * sizeof(std::int32_t),
                  "missing FFN3 dispatch, retirement or publication");
            std::cout << "ffn3_b_installs=1 xsim_witness=1 host_reference=" << decodes - 1
                      << " cpu_fallback=0 physical_dma=0\n";
        }
        std::string transcript;
        check(runtime->Text(&transcript) && !transcript.empty(), "sherpa transcript missing");
        std::cout << "transcript=" << transcript << "\ndecode_calls=" << decodes << '\n';
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "FAIL FFN3 audio smoke: " << e.what() << '\n';
        return 1;
    }
}
