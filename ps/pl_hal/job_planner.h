#ifndef ASR_JOB_PLANNER_H
#define ASR_JOB_PLANNER_H

#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace asr {
namespace hal {

enum class Projection { out, ffn3, ffn3_next
#ifdef ASR_POINTWISE_CONV1
    , conv1
#endif
};

struct MatrixInputs {
    std::uint32_t rows, k, cols;
    const std::uint8_t *a;
    std::size_t a_bytes;
    const std::int8_t *b;
    std::size_t b_bytes;
    std::uint8_t za;
};

struct Work {
    std::uint32_t tx_offset, tx_bytes, rx_bytes;
    std::uint32_t m0, n0, m_valid, n_valid;
};

struct OutputRowCopy {
    std::size_t src_offset, dst_offset, length;
};

// Optional phase measurements for packet preparation. Times are nanoseconds.
struct PackTiming {
    std::uint64_t init_ns = 0;
    std::uint64_t weight_ns = 0;
    std::uint64_t dynamic_ns = 0;
};

class PacketTemplate {
public:
    Projection projection() const noexcept { return projection_; }
    std::size_t size() const noexcept { return bytes_.size(); }
private:
    PacketTemplate(Projection projection, std::vector<std::uint8_t> bytes)
        : projection_(projection), bytes_(std::move(bytes)) {}
    Projection projection_;
    std::vector<std::uint8_t> bytes_;
    friend PacketTemplate BuildPacketTemplate(Projection, const std::int8_t *, std::size_t, PackTiming *);
    friend class PreparedJob;
};

// Builds an owned immutable template containing fixed B tiles. Dynamic A and Za
// regions and all padding are initialized to neutral zero.
PacketTemplate BuildPacketTemplate(Projection projection, const std::int8_t *b,
                                   std::size_t b_bytes, PackTiming *timing = nullptr);

class PreparedJob {
public:
    // Prepares an owned packet snapshot for one validated fixed projection.
    explicit PreparedJob(Projection projection, const MatrixInputs &inputs);
    // Timed variant of the legacy direct pack path; its packing order is unchanged.
    PreparedJob(Projection projection, const MatrixInputs &inputs, PackTiming *timing);
    // Copies an owned or shared immutable template, then inserts this call's A and Za.
    PreparedJob(Projection projection, const MatrixInputs &inputs,
                const PacketTemplate &packet_template,
                PackTiming *timing = nullptr);

    const std::vector<std::uint8_t> &tx() const noexcept { return tx_; }
    const Work &work(std::size_t index) const;
    OutputRowCopy copy_row(std::size_t work_index, std::size_t local_row) const;
    std::size_t work_count() const noexcept { return count_; }
    std::size_t rx_bytes() const noexcept { return rx_bytes_; }
    std::size_t aggregate_bytes() const noexcept { return output_bytes_; }
    Projection projection() const noexcept { return projection_; }
    bool variable_packets() const noexcept { return variable_packets_; }
    // SHA-256 hex identity of the corresponding M3 schedule.
    const char *schedule_sha256() const noexcept { return schedule_sha256_; }

private:
    std::vector<std::uint8_t> tx_;
    const Work *works_;
    std::size_t count_, rx_bytes_, output_bytes_, cols_;
    const char *schedule_sha256_;
    Projection projection_;
    bool variable_packets_ = false;
};

} // namespace hal
} // namespace asr
#endif
