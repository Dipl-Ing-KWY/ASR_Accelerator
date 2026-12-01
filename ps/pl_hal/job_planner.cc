#include "job_planner.h"

#include <algorithm>
#include <chrono>
#include <cstring>
#include <stdexcept>

namespace asr {
namespace hal {
namespace {
struct Phase {
    bool is_a;
    std::uint32_t k0, k_valid, offset, payload;
};
struct WorkPhases {
    std::uint32_t first, count;
};
struct Profile {
    std::uint32_t m, k, n, a_bytes, b_bytes;
    std::uint32_t tile_k, tile_n, za_offset;
    std::uint32_t tx_bytes, rx_bytes, output_bytes;
    const Work *works;
    std::size_t work_count;
    const Phase *phases;
    std::size_t phase_count;
    const char *schedule_sha256;
    const WorkPhases *work_phases;
    bool variable_packets;

    Profile(std::uint32_t m_, std::uint32_t k_, std::uint32_t n_,
            std::uint32_t a_bytes_, std::uint32_t b_bytes_,
            std::uint32_t tile_k_, std::uint32_t tile_n_, std::uint32_t za_offset_,
            std::uint32_t tx_bytes_, std::uint32_t rx_bytes_, std::uint32_t output_bytes_,
            const Work *works_, std::size_t work_count_, const Phase *phases_,
            std::size_t phase_count_, const char *schedule_sha256_,
            const WorkPhases *work_phases_ = nullptr, bool variable_packets_ = false)
        : m(m_), k(k_), n(n_), a_bytes(a_bytes_), b_bytes(b_bytes_),
          tile_k(tile_k_), tile_n(tile_n_), za_offset(za_offset_),
          tx_bytes(tx_bytes_), rx_bytes(rx_bytes_), output_bytes(output_bytes_),
          works(works_), work_count(work_count_), phases(phases_),
          phase_count(phase_count_), schedule_sha256(schedule_sha256_),
          work_phases(work_phases_),
          variable_packets(variable_packets_) {}
};
#ifdef ASR_FFN_BATCH
#include "ffn_batch_profiles.inc"
#else
#include "hal_projection_tables.inc"
#endif

const Profile &get_profile(Projection projection) {
#ifdef ASR_FFN_BATCH
    const auto index = static_cast<std::size_t>(projection);
    if (index < sizeof(kBatchProfiles)/sizeof(kBatchProfiles[0])) return *kBatchProfiles[index];
#else
    switch (projection) {
    case Projection::out: return out_profile;
    case Projection::ffn3_next:
    case Projection::ffn3: return ffn3_profile;
#ifdef ASR_POINTWISE_CONV1
    case Projection::conv1: return conv1_profile;
#endif
    }
#endif
    throw std::invalid_argument("unknown projection");
}
std::uint64_t now_ns() {
    return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count());
}
void validate_inputs(const Profile &p, const MatrixInputs &inputs) {
    if (inputs.rows != p.m || inputs.k != p.k || inputs.cols != p.n ||
        !inputs.a || !inputs.b || inputs.a_bytes != p.a_bytes || inputs.b_bytes != p.b_bytes) {
        throw std::invalid_argument("matrix shape, pointer or byte length mismatch");
    }
}
void pack_weights(std::vector<std::uint8_t> &tx, const Profile &p,
                  const std::int8_t *b) {
    for (std::size_t wi = 0; wi < p.work_count; ++wi) {
        const Work &w = p.works[wi];
        const std::size_t first = p.variable_packets ? p.work_phases[wi].first : 0;
        const std::size_t count = p.variable_packets ? p.work_phases[wi].count : p.phase_count;
        for (std::size_t pi = 0; pi < count; ++pi) {
            const Phase &phase = p.phases[first + pi];
            if (phase.is_a) continue;
            const std::size_t base = static_cast<std::size_t>(w.tx_offset) + phase.offset;
            for (std::uint32_t k = 0; k < phase.k_valid; ++k)
                for (std::uint32_t col = 0; col < w.n_valid; ++col)
                    tx[base + k * p.tile_n + col] = static_cast<std::uint8_t>(
                        b[(phase.k0 + k) * p.n + w.n0 + col]);
        }
    }
}
void pack_dynamic(std::vector<std::uint8_t> &tx, const Profile &p,
                  const MatrixInputs &inputs) {
    for (std::size_t wi = 0; wi < p.work_count; ++wi) {
        const Work &w = p.works[wi];
        tx[w.tx_offset + p.za_offset] = inputs.za;
        const std::size_t first = p.variable_packets ? p.work_phases[wi].first : 0;
        const std::size_t count = p.variable_packets ? p.work_phases[wi].count : p.phase_count;
        for (std::size_t pi = 0; pi < count; ++pi) {
            const Phase &phase = p.phases[first + pi];
            if (!phase.is_a) continue;
            const std::size_t base = static_cast<std::size_t>(w.tx_offset) + phase.offset;
            std::fill(tx.begin() + base, tx.begin() + base + phase.payload, inputs.za);
            for (std::uint32_t row = 0; row < w.m_valid; ++row) {
                const std::size_t row_base = base + row * p.tile_k;
                std::memcpy(tx.data() + row_base,
                            inputs.a + (w.m0 + row) * p.k + phase.k0,
                            phase.k_valid);
            }
        }
    }
}
std::size_t count_dynamic_bytes(const Profile &p) {
    std::size_t total = p.work_count;
    for (std::size_t wi = 0; wi < p.work_count; ++wi) {
        const std::size_t first = p.variable_packets ? p.work_phases[wi].first : 0;
        const std::size_t count = p.variable_packets ? p.work_phases[wi].count : p.phase_count;
        for (std::size_t pi = 0; pi < count; ++pi)
            if (p.phases[first + pi].is_a) total += p.phases[first + pi].payload;
    }
    return total;
}
} // namespace

PacketTemplate BuildPacketTemplate(Projection projection,
                                             const std::int8_t *b,
                                             std::size_t b_bytes,
                                             PackTiming *timing) {
    if (timing) *timing = PackTiming{};
    const Profile &p = get_profile(projection);
    if (!b || b_bytes != p.b_bytes)
        throw std::invalid_argument("matrix B pointer or byte length mismatch");
    const std::uint64_t init_start = timing ? now_ns() : 0;
    std::vector<std::uint8_t> tx(p.tx_bytes, 0);
    if (timing) timing->init_ns = now_ns() - init_start;
    const std::uint64_t weight_start = timing ? now_ns() : 0;
    pack_weights(tx, p, b);
    if (timing) timing->weight_ns = now_ns() - weight_start;
    std::vector<std::int8_t> weights(b, b + b_bytes);
    return PacketTemplate(projection, std::move(tx), std::move(weights), p.schedule_sha256);
}

bool PacketTemplate::matches_weights(const std::int8_t *b, std::size_t bytes) const noexcept {
    return b && bytes == weights_.size() &&
           (bytes == 0 || std::memcmp(weights_.data(), b, bytes) == 0);
}

PreparedJob::PreparedJob(Projection projection, const MatrixInputs &inputs)
    : PreparedJob(projection, inputs, static_cast<PackTiming *>(nullptr)) {}

PreparedJob::PreparedJob(Projection projection, const MatrixInputs &inputs,
                         PackTiming *timing)
    : works_(nullptr), count_(0), rx_bytes_(0), output_bytes_(0), cols_(0), schedule_sha256_(nullptr),
      projection_(projection), variable_packets_(false) {
    if (timing) *timing = PackTiming{};
    const Profile &p = get_profile(projection);
    validate_inputs(p, inputs);
    variable_packets_ = p.variable_packets;
    const std::uint64_t init_start = timing ? now_ns() : 0;
    tx_.assign(p.tx_bytes, 0);
    if (timing) timing->init_ns = now_ns() - init_start;
    for (std::size_t wi = 0; wi < p.work_count; ++wi) {
        const Work &w = p.works[wi];
        const std::uint64_t za_start = timing ? now_ns() : 0;
        tx_[w.tx_offset + p.za_offset] = inputs.za;
        if (timing) timing->dynamic_ns += now_ns() - za_start;
        const std::size_t first = p.variable_packets ? p.work_phases[wi].first : 0;
        const std::size_t count = p.variable_packets ? p.work_phases[wi].count : p.phase_count;
        for (std::size_t pi = 0; pi < count; ++pi) {
            const Phase &phase = p.phases[first + pi];
            const std::size_t base = static_cast<std::size_t>(w.tx_offset) + phase.offset;
            if (phase.is_a) {
                const std::uint64_t dynamic_start = timing ? now_ns() : 0;
                std::fill(tx_.begin() + base, tx_.begin() + base + phase.payload, inputs.za);
                for (std::uint32_t row = 0; row < w.m_valid; ++row)
                    for (std::uint32_t k = 0; k < phase.k_valid; ++k)
                        tx_[base + row * p.tile_k + k] = inputs.a[(w.m0 + row) * p.k + phase.k0 + k];
                if (timing) timing->dynamic_ns += now_ns() - dynamic_start;
            } else {
                const std::uint64_t weight_start = timing ? now_ns() : 0;
                for (std::uint32_t k = 0; k < phase.k_valid; ++k)
                    for (std::uint32_t col = 0; col < w.n_valid; ++col)
                        tx_[base + k * p.tile_n + col] = static_cast<std::uint8_t>(
                            inputs.b[(phase.k0 + k) * p.n + w.n0 + col]);
                if (timing) timing->weight_ns += now_ns() - weight_start;
            }
        }
    }
    works_ = p.works;
    count_ = p.work_count;
    rx_bytes_ = p.rx_bytes;
    output_bytes_ = p.output_bytes;
    cols_ = p.n;
    schedule_sha256_ = p.schedule_sha256;
    dynamic_bytes_ = timing ? count_dynamic_bytes(p) : 0;
}

PreparedJob::PreparedJob(Projection projection, const MatrixInputs &inputs,
                         const PacketTemplate &packet_template,
                         PackTiming *timing)
    : PreparedJob(projection, inputs, packet_template,
                  PacketTemplate::WeightValidation(), timing) {}

PreparedJob::PreparedJob(Projection projection, const MatrixInputs &inputs,
                         const PacketTemplate &packet_template,
                         const PacketTemplate::WeightValidation &validation, PackTiming *timing)
    : works_(nullptr), count_(0), rx_bytes_(0), output_bytes_(0), cols_(0), schedule_sha256_(nullptr),
      projection_(projection), variable_packets_(false) {
    if (timing) *timing = PackTiming{};
    const Profile &p = get_profile(projection);
    validate_inputs(p, inputs);
    variable_packets_ = p.variable_packets;
    const bool validated = validation.identity_ &&
                           validation.identity_ == packet_template.identity_ &&
                           validation.data_ == inputs.b && validation.bytes_ == inputs.b_bytes;
    if (packet_template.projection_ != projection || packet_template.bytes_.size() != p.tx_bytes ||
        std::strcmp(packet_template.schedule_sha256_, p.schedule_sha256) != 0 ||
        (!validated && !packet_template.matches_weights(inputs.b, inputs.b_bytes)))
        throw std::invalid_argument("packet template byte length mismatch");
    const std::uint64_t init_start = timing ? now_ns() : 0;
    tx_ = packet_template.bytes_;
    if (timing) timing->init_ns = now_ns() - init_start;
    const std::uint64_t dynamic_start = timing ? now_ns() : 0;
    pack_dynamic(tx_, p, inputs);
    if (timing) timing->dynamic_ns = now_ns() - dynamic_start;
    works_ = p.works;
    count_ = p.work_count;
    rx_bytes_ = p.rx_bytes;
    output_bytes_ = p.output_bytes;
    cols_ = p.n;
    schedule_sha256_ = p.schedule_sha256;
    dynamic_bytes_ = timing ? count_dynamic_bytes(p) : 0;
}

PreparedJob::PreparedJob(Projection projection, const MatrixInputs &inputs,
                         const PacketTemplate &packet_template,
                         std::shared_ptr<ReusablePacketBuffer> buffer, PackTiming *timing)
    : PreparedJob(projection, inputs, packet_template, std::move(buffer),
                  PacketTemplate::WeightValidation(), timing) {}

PreparedJob::PreparedJob(Projection projection, const MatrixInputs &inputs,
                         const PacketTemplate &packet_template,
                         std::shared_ptr<ReusablePacketBuffer> buffer,
                         const PacketTemplate::WeightValidation &validation, PackTiming *timing)
    : works_(nullptr), count_(0), rx_bytes_(0), output_bytes_(0), cols_(0), schedule_sha256_(nullptr),
      projection_(projection), variable_packets_(false) {
    if (timing) *timing = PackTiming{};
    const Profile &p = get_profile(projection);
    validate_inputs(p, inputs);
    variable_packets_ = p.variable_packets;
    if (!buffer) throw std::invalid_argument("reusable packet buffer is required");
    const bool validated = validation.identity_ &&
                           validation.identity_ == packet_template.identity_ &&
                           validation.data_ == inputs.b && validation.bytes_ == inputs.b_bytes;
    if (packet_template.projection_ != projection || packet_template.bytes_.size() != p.tx_bytes ||
        std::strcmp(packet_template.schedule_sha256_, p.schedule_sha256) != 0 ||
        (!validated && !packet_template.matches_weights(inputs.b, inputs.b_bytes)))
        throw std::invalid_argument("packet template identity or weight mismatch");
    bool expected = false;
    if (!buffer->leased_.compare_exchange_strong(expected, true))
        throw std::logic_error("reusable packet buffer already has a live PreparedJob");
    try {
        if (buffer->template_identity_ && buffer->template_identity_ != packet_template.identity_)
            throw std::invalid_argument("reusable packet buffer is leased to another template");
        const std::uint64_t init_start = timing ? now_ns() : 0;
        if (!buffer->template_identity_) {
            buffer->bytes_ = packet_template.bytes_;
            buffer->template_identity_ = packet_template.identity_;
        }
        if (buffer->bytes_.size() != p.tx_bytes)
            throw std::invalid_argument("reusable packet buffer length mismatch");
        if (timing) timing->init_ns = now_ns() - init_start;
        const std::uint64_t dynamic_start = timing ? now_ns() : 0;
        pack_dynamic(buffer->bytes_, p, inputs);
        if (timing) timing->dynamic_ns = now_ns() - dynamic_start;
        borrowed_buffer_ = std::move(buffer);
        borrowed_lease_ = true;
    } catch (...) {
        buffer->leased_.store(false);
        throw;
    }
    works_ = p.works;
    count_ = p.work_count;
    rx_bytes_ = p.rx_bytes;
    output_bytes_ = p.output_bytes;
    cols_ = p.n;
    schedule_sha256_ = p.schedule_sha256;
    dynamic_bytes_ = timing ? count_dynamic_bytes(p) : 0;
}

PreparedJob::~PreparedJob() {
    if (borrowed_lease_ && borrowed_buffer_)
        borrowed_buffer_->leased_.store(false);
}

const Work &PreparedJob::work(std::size_t index) const {
    if (index >= count_) throw std::out_of_range("work index");
    return works_[index];
}
OutputRowCopy PreparedJob::copy_row(std::size_t work_index, std::size_t local_row) const {
    const Work &w = work(work_index);
    if (local_row >= w.m_valid) throw std::out_of_range("output row index");
    const std::size_t width = static_cast<std::size_t>(w.n_valid) * 4;
    return OutputRowCopy{local_row * width,
                         ((static_cast<std::size_t>(w.m0) + local_row) * cols_ + w.n0) * 4,
                         width};
}
} // namespace hal
} // namespace asr
