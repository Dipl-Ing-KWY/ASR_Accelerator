#ifndef ASR_LINUX_STAGING_H
#define ASR_LINUX_STAGING_H

#include "job_planner.h"
#include <array>

namespace asr {
namespace hal {

enum class BufferRole { tx, rx, aggregate };

struct StagedBuffer {
    std::uint64_t handle, generation, mapped_bytes;
};

class LinuxStagedJob {
public:
    // Owns one staging fd. Maps TX only while copying the prepared packet bytes.
    explicit LinuxStagedJob(const PreparedJob &job, const char *device = "/dev/asr-staging");
    ~LinuxStagedJob();
    LinuxStagedJob(const LinuxStagedJob &) = delete;
    LinuxStagedJob &operator=(const LinuxStagedJob &) = delete;

    StagedBuffer buffer(BufferRole role) const;
    // Acquires a kernel snapshot slot. A returned token never starts DMA.
    std::uint64_t submit_fixed();
    void discard_fixed();

private:
    int fd_ = -1;
    StagedBuffer buffers_[3] = {};
    void *mapping_ = nullptr;
    std::size_t mapping_bytes_ = 0;
    std::array<std::uint8_t, 32> schedule_digest_{};
    std::uint32_t projection_id_ = 0;
    std::uint64_t token_ = 0;
    bool supports_submit_ = false;

    void cleanup() noexcept;
};

} // namespace hal
} // namespace asr
#endif
