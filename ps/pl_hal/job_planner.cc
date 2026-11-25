#include "job_planner.h"

#include <algorithm>
#include <stdexcept>

namespace asr {
namespace hal {
namespace {
struct Phase {
    bool is_a;
    std::uint32_t k0, k_valid, offset, payload;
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
};
#include "hal_projection_tables.inc"

const Profile &get_profile(Projection projection) {
    switch (projection) {
    case Projection::out: return out_profile;
    case Projection::ffn3: return ffn3_profile;
    }
    throw std::invalid_argument("unknown projection");
}
} // namespace

PreparedJob::PreparedJob(Projection projection, const MatrixInputs &inputs)
    : works_(nullptr), count_(0), rx_bytes_(0), output_bytes_(0), cols_(0), schedule_sha256_(nullptr),
      projection_(projection) {
    const Profile &p = get_profile(projection);
    if (inputs.rows != p.m || inputs.k != p.k || inputs.cols != p.n ||
        !inputs.a || !inputs.b || inputs.a_bytes != p.a_bytes || inputs.b_bytes != p.b_bytes) {
        throw std::invalid_argument("matrix shape, pointer or byte length mismatch");
    }
    tx_.assign(p.tx_bytes, 0);
    for (std::size_t wi = 0; wi < p.work_count; ++wi) {
        const Work &w = p.works[wi];
        tx_[w.tx_offset + p.za_offset] = inputs.za;
        for (std::size_t pi = 0; pi < p.phase_count; ++pi) {
            const Phase &phase = p.phases[pi];
            const std::size_t base = static_cast<std::size_t>(w.tx_offset) + phase.offset;
            if (phase.is_a) {
                std::fill(tx_.begin() + base, tx_.begin() + base + phase.payload, inputs.za);
                for (std::uint32_t row = 0; row < w.m_valid; ++row)
                    for (std::uint32_t k = 0; k < phase.k_valid; ++k)
                        tx_[base + row * p.tile_k + k] = inputs.a[(w.m0 + row) * p.k + phase.k0 + k];
            } else {
                for (std::uint32_t k = 0; k < phase.k_valid; ++k)
                    for (std::uint32_t col = 0; col < w.n_valid; ++col)
                        tx_[base + k * p.tile_n + col] = static_cast<std::uint8_t>(inputs.b[(phase.k0 + k) * p.n + w.n0 + col]);
            }
        }
    }
    works_ = p.works;
    count_ = p.work_count;
    rx_bytes_ = p.rx_bytes;
    output_bytes_ = p.output_bytes;
    cols_ = p.n;
    schedule_sha256_ = p.schedule_sha256;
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
