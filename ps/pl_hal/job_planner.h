#ifndef ASR_JOB_PLANNER_H
#define ASR_JOB_PLANNER_H

#include <cstddef>
#include <cstdint>
#include <atomic>
#include <memory>
#include <stdexcept>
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
    class WeightValidation {
    public:
        WeightValidation() : data_(nullptr), bytes_(0) {}
    private:
        std::shared_ptr<const std::uint64_t> identity_;
        const std::int8_t *data_;
        std::size_t bytes_;
        friend class PacketTemplate;
        friend class PreparedJob;
    };
    Projection projection() const noexcept { return projection_; }
    std::size_t size() const noexcept { return bytes_.size(); }
    const char *schedule_sha256() const noexcept { return schedule_sha256_; }
    bool matches_weights(const std::int8_t *b, std::size_t bytes) const noexcept;
    bool validate_weights(const std::int8_t *b, std::size_t bytes,
                          WeightValidation *validation) const noexcept {
        if (!matches_weights(b, bytes)) return false;
        if (validation) {
            validation->identity_ = identity_;
            validation->data_ = b;
            validation->bytes_ = bytes;
        }
        return true;
    }
private:
    PacketTemplate(Projection projection, std::vector<std::uint8_t> bytes,
                   std::vector<std::int8_t> weights, const char *schedule_sha256)
        : projection_(projection), bytes_(std::move(bytes)), weights_(std::move(weights)),
          schedule_sha256_(schedule_sha256), identity_(std::make_shared<const std::uint64_t>(0)) {}
    Projection projection_;
    std::vector<std::uint8_t> bytes_;
    std::vector<std::int8_t> weights_;
    const char *schedule_sha256_;
    std::shared_ptr<const std::uint64_t> identity_;
    friend PacketTemplate BuildPacketTemplate(Projection, const std::int8_t *, std::size_t, PackTiming *);
    friend class PreparedJob;
    friend class ReusablePacketBuffer;
};

// Builds an owned immutable template containing fixed B tiles. Dynamic A and Za
// regions and all padding are initialized to neutral zero.
PacketTemplate BuildPacketTemplate(Projection projection, const std::int8_t *b,
                                   std::size_t b_bytes, PackTiming *timing = nullptr);

// Reusable TX storage is PS-private. The caller must exclusively lease it for
// the complete lifetime of any PreparedJob borrowing it. Template identity is
// immutable for this object's lifetime; replace the buffer to bind a new
// template. No DMA or mmap alias exists.
class ReusablePacketBuffer {
public:
    ReusablePacketBuffer() {}
    bool initialized_for(const PacketTemplate &packet_template) {
        bool expected = false;
        if (!leased_.compare_exchange_strong(expected, true))
            throw std::logic_error("cannot inspect a leased reusable packet buffer");
        const bool result = template_identity_ == packet_template.identity_;
        leased_.store(false);
        return result;
    }
    std::size_t capacity() {
        bool expected = false;
        if (!leased_.compare_exchange_strong(expected, true))
            throw std::logic_error("cannot inspect a leased reusable packet buffer");
        const std::size_t result = bytes_.capacity();
        leased_.store(false);
        return result;
    }
private:
    std::vector<std::uint8_t> bytes_;
    std::shared_ptr<const std::uint64_t> template_identity_;
    std::atomic<bool> leased_{false};
    friend class PreparedJob;
};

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
    PreparedJob(Projection projection, const MatrixInputs &inputs,
                const PacketTemplate &packet_template,
                const PacketTemplate::WeightValidation &validation,
                PackTiming *timing = nullptr);
    // Reuses a caller-leased PS buffer initialized from this exact immutable
    // template object. The lease must outlive this PreparedJob and execute().
    PreparedJob(Projection projection, const MatrixInputs &inputs,
                const PacketTemplate &packet_template,
                std::shared_ptr<ReusablePacketBuffer> buffer, PackTiming *timing = nullptr);
    PreparedJob(Projection projection, const MatrixInputs &inputs,
                const PacketTemplate &packet_template,
                std::shared_ptr<ReusablePacketBuffer> buffer,
                const PacketTemplate::WeightValidation &validation,
                PackTiming *timing = nullptr);
    PreparedJob(const PreparedJob &) = delete;
    PreparedJob &operator=(const PreparedJob &) = delete;
    PreparedJob(PreparedJob &&) = delete;
    PreparedJob &operator=(PreparedJob &&) = delete;
    ~PreparedJob();

    const std::vector<std::uint8_t> &tx() const noexcept {
        return borrowed_buffer_ ? borrowed_buffer_->bytes_ : tx_;
    }
    const Work &work(std::size_t index) const;
    OutputRowCopy copy_row(std::size_t work_index, std::size_t local_row) const;
    std::size_t work_count() const noexcept { return count_; }
    std::size_t rx_bytes() const noexcept { return rx_bytes_; }
    std::size_t aggregate_bytes() const noexcept { return output_bytes_; }
    std::size_t dynamic_bytes() const noexcept { return dynamic_bytes_; }
    Projection projection() const noexcept { return projection_; }
    bool variable_packets() const noexcept { return variable_packets_; }
    // SHA-256 hex identity of the corresponding M3 schedule.
    const char *schedule_sha256() const noexcept { return schedule_sha256_; }

private:
    std::vector<std::uint8_t> tx_;
    std::shared_ptr<ReusablePacketBuffer> borrowed_buffer_;
    bool borrowed_lease_ = false;
    const Work *works_;
    std::size_t count_, rx_bytes_, output_bytes_, cols_;
    std::size_t dynamic_bytes_ = 0;
    const char *schedule_sha256_;
    Projection projection_;
    bool variable_packets_ = false;
};

} // namespace hal
} // namespace asr
#endif
