#include "host_projection_backend.h"
#include "job_planner.h"
#include <algorithm>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <vector>

namespace asr {
namespace hal {
namespace {
struct CodecSlice { std::uint32_t a_offset, b_offset, k_valid; };
struct CodecProfile {
    std::uint32_t tile_m, tile_k, tile_n, za_offset, packet_bytes;
    const CodecSlice *slices;
    std::size_t slice_count;
    const char *schedule_sha256;
};
#ifdef ASR_FFN_BATCH
#include "ffn_batch_codecs.inc"
#else
#include "host_projection_codec.inc"
#endif

class HostBackend final : public fixed::Backend {
public:
    fixed::BackendResult execute(const PreparedJob &job, const fixed::CallIdentity &identity,
                                 const fixed::RunContext &run) override {
        const fixed::RunIdentity actual = run.identity();
        if (!identity.run.capture_epoch || !identity.run.stream_generation ||
            !identity.invocation_sequence || identity.run.capture_epoch != actual.capture_epoch ||
            identity.run.stream_generation != actual.stream_generation ||
            identity.run.chunk_sequence != actual.chunk_sequence)
            throw std::invalid_argument("host backend call identity mismatch");
        fixed::BackendResult result{};
        result.identity = identity;
        result.status = fixed::BackendStatus::error;
        result.schedule_sha256 = job.schedule_sha256();
        if (run.cancelled()) {
            result.status = fixed::BackendStatus::cancelled;
            return result;
        }
        const CodecProfile *profile;
#ifdef ASR_FFN_BATCH
        const auto index = static_cast<std::size_t>(job.projection());
        if (index >= sizeof(kBatchCodecs)/sizeof(kBatchCodecs[0]))
            throw std::invalid_argument("unknown projection");
        profile = kBatchCodecs[index];
#else
        switch (job.projection()) {
        case Projection::out: profile = &out_codec; break;
        case Projection::ffn3_next:
        case Projection::ffn3: profile = &ffn3_codec; break;
        default: throw std::invalid_argument("unknown projection");
        }
#endif
        if (result.schedule_sha256 != profile->schedule_sha256)
            throw std::runtime_error("codec schedule identity mismatch");
        std::vector<std::uint8_t> aggregate(job.aggregate_bytes(), 0);
        const auto &tx = job.tx();
        for (std::size_t wi=0; wi<job.work_count(); ++wi) {
            if (run.cancelled()) {
                result.status = fixed::BackendStatus::cancelled;
                return result;
            }
            const Work &work = job.work(wi);
            const std::size_t base = work.tx_offset;
            if (work.tx_bytes != profile->packet_bytes || base > tx.size() ||
                work.tx_bytes > tx.size()-base || profile->za_offset >= work.tx_bytes ||
                work.m_valid > profile->tile_m || work.n_valid > profile->tile_n ||
                static_cast<std::size_t>(work.m_valid)*work.n_valid*4 > work.rx_bytes ||
                work.rx_bytes > job.rx_bytes())
                throw std::runtime_error("invalid work packet bounds");
            const int za = tx[base+profile->za_offset];
            std::vector<std::uint8_t> rx(work.rx_bytes, 0);
            for (std::size_t row=0; row<work.m_valid; ++row) {
                for (std::size_t col=0; col<work.n_valid; ++col) {
                    std::int64_t sum=0;
                    for (std::size_t si=0; si<profile->slice_count; ++si) {
                        const CodecSlice &slice=profile->slices[si];
                        if (slice.k_valid > profile->tile_k ||
                            static_cast<std::size_t>(slice.a_offset)+row*profile->tile_k+slice.k_valid > work.tx_bytes ||
                            static_cast<std::size_t>(slice.b_offset)+(slice.k_valid ? (slice.k_valid-1)*profile->tile_n+col+1 : 0) > work.tx_bytes)
                            throw std::runtime_error("invalid codec slice bounds");
                        for (std::size_t k=0; k<slice.k_valid; ++k) {
                            const int a = tx[base+slice.a_offset+row*profile->tile_k+k];
                            const unsigned raw = tx[base+slice.b_offset+k*profile->tile_n+col];
                            const int b = raw < 128 ? static_cast<int>(raw) : static_cast<int>(raw)-256;
                            sum += static_cast<std::int64_t>(a-za)*b;
                        }
                    }
                    if (sum < (std::numeric_limits<std::int32_t>::min)() ||
                        sum > (std::numeric_limits<std::int32_t>::max)())
                        throw std::overflow_error("host projection int32 overflow");
                    const std::uint32_t bits=static_cast<std::uint32_t>(static_cast<std::int32_t>(sum));
                    const std::size_t at=(row*work.n_valid+col)*4;
                    for (unsigned byte=0; byte<4; ++byte)
                        rx[at+byte]=static_cast<std::uint8_t>(bits>>(8*byte));
                }
            }
            for (std::size_t row=0; row<work.m_valid; ++row) {
                const OutputRowCopy copy=job.copy_row(wi,row);
                if (copy.src_offset>rx.size() || copy.length>rx.size()-copy.src_offset ||
                    copy.dst_offset>aggregate.size() || copy.length>aggregate.size()-copy.dst_offset)
                    throw std::runtime_error("invalid output copy plan");
                std::copy(rx.begin()+copy.src_offset,rx.begin()+copy.src_offset+copy.length,
                          aggregate.begin()+copy.dst_offset);
            }
            ++result.completed_works;
        }
        if (run.cancelled()) {
            result.status = fixed::BackendStatus::cancelled;
            return result;
        }
        result.status = fixed::BackendStatus::success;
        result.output_le = std::move(aggregate);
        return result;
    }
};
} // namespace
std::shared_ptr<fixed::Backend> make_host_projection_backend() {
    return std::shared_ptr<fixed::Backend>(new HostBackend());
}
} // namespace hal
} // namespace asr
