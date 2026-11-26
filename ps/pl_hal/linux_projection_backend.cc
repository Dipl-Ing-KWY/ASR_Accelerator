#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif

#include "linux_projection_backend.h"

#include "asr_projection_exec_uapi.h"
#include "job_planner.h"

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <system_error>
#include <vector>

#include <fcntl.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

namespace asr {
namespace hal {
namespace {

const char kDevicePath[] = "/dev/asr-projection-exec";
const std::size_t kExpectedWorks = ASR_PROJECTION_EXEC_WORK_COUNT;
const std::size_t kExpectedTileBytes = ASR_PROJECTION_EXEC_TILE_BYTES;
const std::size_t kOutPacketBytes = 38920;
const std::size_t kFfn3PacketBytes = 10248;

std::uint64_t monotonic_ns() noexcept
{
    struct timespec value;
    if (clock_gettime(CLOCK_MONOTONIC, &value) != 0)
        return 0;
    return static_cast<std::uint64_t>(value.tv_sec) * 1000000000ULL +
           static_cast<std::uint64_t>(value.tv_nsec);
}

std::uint32_t projection_id(Projection projection)
{
    switch (projection) {
    case Projection::out: return ASR_PROJECTION_EXEC_OUT;
    case Projection::ffn3: return ASR_PROJECTION_EXEC_FFN3;
    case Projection::ffn3_next: break;
    }
    throw std::invalid_argument("invalid fixed projection");
}

bool same_run(const fixed::RunIdentity &left, const fixed::RunIdentity &right)
{
    return left.capture_epoch == right.capture_epoch &&
           left.stream_generation == right.stream_generation &&
           left.chunk_sequence == right.chunk_sequence;
}

fixed::BackendStatus status_for_errno(int error, bool cancelled)
{
    if ((error == ECANCELED || error == EINTR) && cancelled)
        return fixed::BackendStatus::cancelled;
    if (error == ETIMEDOUT)
        return fixed::BackendStatus::timeout;
    if (error == ENODEV || error == ESHUTDOWN)
        return fixed::BackendStatus::offline;
    return fixed::BackendStatus::error;
}

class LinuxProjectionBackend final : public fixed::Backend {
public:
    LinuxProjectionBackend()
        : fd_(open(kDevicePath, O_RDWR | O_CLOEXEC)),
          profile_(std::getenv("ASR_PROFILE_PROJECTION") != nullptr)
    {
        if (fd_ < 0)
            throw std::system_error(errno, std::generic_category(), "open /dev/asr-projection-exec");
    }

    ~LinuxProjectionBackend() override
    {
        if (fd_ >= 0)
            close(fd_);
    }

    LinuxProjectionBackend(const LinuxProjectionBackend &) = delete;
    LinuxProjectionBackend &operator=(const LinuxProjectionBackend &) = delete;

    fixed::BackendResult execute(const PreparedJob &job, const fixed::CallIdentity &identity,
                                 const fixed::RunContext &run) override
    {
        const auto enter_ns = profile_ ? monotonic_ns() : 0;
        if (!identity.run.capture_epoch || !identity.run.stream_generation ||
            !identity.invocation_sequence || !same_run(identity.run, run.identity()))
            throw std::invalid_argument("projection backend call identity mismatch");

        fixed::BackendResult result{};
        result.identity = identity;
        result.status = fixed::BackendStatus::error;
        result.schedule_sha256 = job.schedule_sha256();

        const std::uint32_t projection = projection_id(job.projection());
        if (job.work_count() != kExpectedWorks || job.rx_bytes() != kExpectedTileBytes ||
            job.tx().empty())
            throw std::invalid_argument("projection job dimensions do not match executor profile");
        const std::size_t packet_bytes = job.projection() == Projection::out ?
                                        kOutPacketBytes : kFfn3PacketBytes;
        if (packet_bytes > (std::numeric_limits<std::size_t>::max)() / kExpectedWorks)
            throw std::length_error("projection TX byte count overflow");
        const std::size_t packed_tx_bytes = packet_bytes * kExpectedWorks;
        if (packed_tx_bytes > (std::numeric_limits<std::uint32_t>::max)())
            throw std::length_error("projection TX byte count exceeds UAPI");
        const auto pack_start_ns = profile_ ? monotonic_ns() : 0;
        std::vector<std::uint8_t> packed_tx;
        packed_tx.reserve(packed_tx_bytes);
        for (std::size_t index = 0; index < job.work_count(); ++index) {
            const Work &work = job.work(index);
            if (work.rx_bytes != kExpectedTileBytes || work.tx_bytes != packet_bytes ||
                work.tx_offset > job.tx().size() ||
                work.tx_bytes > job.tx().size() - work.tx_offset)
                throw std::invalid_argument("projection work packet bounds do not match executor profile");
            packed_tx.insert(packed_tx.end(), job.tx().begin() + work.tx_offset,
                             job.tx().begin() + work.tx_offset + work.tx_bytes);
        }
        if (packed_tx.size() != packed_tx_bytes)
            throw std::runtime_error("projection packed TX byte count mismatch");
        const auto pack_end_ns = profile_ ? monotonic_ns() : 0;

        if (run.cancelled()) {
            result.status = fixed::BackendStatus::cancelled;
            return result;
        }

        if (job.work_count() > (std::numeric_limits<std::size_t>::max)() / job.rx_bytes())
            throw std::length_error("projection RX byte count overflow");
        const std::size_t rx_bytes = job.work_count() * job.rx_bytes();
        if (rx_bytes > (std::numeric_limits<std::uint32_t>::max)())
            throw std::length_error("projection RX byte count exceeds UAPI");
        std::vector<std::uint8_t> rx(rx_bytes, 0);

        asr_projection_exec_request request{};
        request.tx_ptr = static_cast<__u64>(reinterpret_cast<std::uintptr_t>(packed_tx.data()));
        request.rx_ptr = static_cast<__u64>(reinterpret_cast<std::uintptr_t>(rx.data()));
        request.projection = projection;
        request.tx_bytes = static_cast<__u32>(packed_tx.size());
        request.rx_bytes = static_cast<__u32>(rx.size());

        std::uint64_t submit_ns = 0;
        std::uint64_t ioctl_end_ns = 0;
        {
            std::lock_guard<std::mutex> guard(execute_mutex_);
            if (run.cancelled()) {
                result.status = fixed::BackendStatus::cancelled;
                return result;
            }
            submit_ns = monotonic_ns();
            if (ioctl(fd_, ASR_PROJECTION_EXEC_RUN, &request) < 0) {
                const int error = errno;
                result.status = status_for_errno(error, run.cancelled());
                result.raw_status = static_cast<std::uint32_t>(error);
                result.completed_works = request.completed_works;
                return result;
            }
            if (profile_) ioctl_end_ns = monotonic_ns();
        }

        result.raw_status = 0;
        result.completed_works = request.completed_works;
        if (!request.job_id || request.projection != projection ||
            request.tx_bytes != packed_tx.size() || request.rx_bytes != rx.size() ||
            request.completed_works != kExpectedWorks)
            throw std::runtime_error("projection executor returned an invalid completion record");

        if (run.cancelled()) {
            result.status = fixed::BackendStatus::cancelled;
            return result;
        }

        std::vector<std::uint8_t> aggregate(job.aggregate_bytes(), 0);
        for (std::size_t wi = 0; wi < job.work_count(); ++wi) {
            const std::size_t tile_base = wi * kExpectedTileBytes;
            for (std::size_t row = 0; row < job.work(wi).m_valid; ++row) {
                const OutputRowCopy copy = job.copy_row(wi, row);
                if (copy.src_offset > kExpectedTileBytes ||
                    copy.length > kExpectedTileBytes - copy.src_offset ||
                    copy.dst_offset > aggregate.size() ||
                    copy.length > aggregate.size() - copy.dst_offset ||
                    tile_base > rx.size() || kExpectedTileBytes > rx.size() - tile_base)
                    throw std::runtime_error("projection output copy plan exceeds returned buffer");
                std::memcpy(aggregate.data() + copy.dst_offset,
                            rx.data() + tile_base + copy.src_offset, copy.length);
            }
        }

        if (run.cancelled()) {
            result.status = fixed::BackendStatus::cancelled;
            return result;
        }
        result.status = fixed::BackendStatus::success;
        result.output_le = std::move(aggregate);
        const std::uint64_t complete_ns = monotonic_ns();
        std::fprintf(stderr,
                     "ASR_HYBRID_HAL job_id=%llu projection=%u works=%u chunk=%llu invocation=%llu\n",
                     static_cast<unsigned long long>(request.job_id), projection,
                     static_cast<unsigned>(request.completed_works),
                     static_cast<unsigned long long>(identity.run.chunk_sequence),
                     static_cast<unsigned long long>(identity.invocation_sequence));
        std::fprintf(stderr,
                     "ASR_HYBRID_HAL_TIMING job_id=%llu projection=%u submit_ns=%llu complete_ns=%llu elapsed_ns=%llu\n",
                     static_cast<unsigned long long>(request.job_id), projection,
                     static_cast<unsigned long long>(submit_ns),
                     static_cast<unsigned long long>(complete_ns),
                     static_cast<unsigned long long>(complete_ns >= submit_ns ?
                                                      complete_ns - submit_ns : 0));
        if (profile_) {
            std::fprintf(stderr,
                         "ASR_HYBRID_HAL_PROFILE job_id=%llu projection=%u total_ns=%llu pack_ns=%llu ioctl_ns=%llu assemble_ns=%llu\n",
                         static_cast<unsigned long long>(request.job_id), projection,
                         static_cast<unsigned long long>(complete_ns - enter_ns),
                         static_cast<unsigned long long>(pack_end_ns - pack_start_ns),
                         static_cast<unsigned long long>(ioctl_end_ns - submit_ns),
                         static_cast<unsigned long long>(complete_ns - ioctl_end_ns));
        }
        return result;
    }

private:
    int fd_;
    const bool profile_;
    std::mutex execute_mutex_;
};

} // namespace

std::shared_ptr<fixed::Backend> make_linux_projection_backend()
{
    return std::shared_ptr<fixed::Backend>(new LinuxProjectionBackend());
}

} // namespace hal
} // namespace asr
