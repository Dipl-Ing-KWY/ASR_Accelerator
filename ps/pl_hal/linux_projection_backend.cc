#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif

#include "linux_projection_backend.h"

#include "asr_projection_exec_uapi.h"
#include "job_planner.h"
#ifdef ASR_BTT19_GROUP_EXEC
#include "asr_btt19_groups_generated.h"
#endif

#include <cstddef>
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

#ifdef ASR_BTT19_GROUP_EXEC
#ifdef ASR_POINTWISE_CONV1
#error "BTT19 supports only the fixed OUT and FFN3 projections"
#endif
static_assert(sizeof(asr_projection_exec_request) == 40);
static_assert(offsetof(asr_projection_exec_request, tx_ptr) == 0);
static_assert(offsetof(asr_projection_exec_request, rx_ptr) == 8);
static_assert(offsetof(asr_projection_exec_request, projection) == 16);
static_assert(offsetof(asr_projection_exec_request, tx_bytes) == 20);
static_assert(offsetof(asr_projection_exec_request, rx_bytes) == 24);
static_assert(offsetof(asr_projection_exec_request, completed_works) == 28);
static_assert(offsetof(asr_projection_exec_request, job_id) == 32);
static_assert(sizeof(asr_projection_exec_u3_request) == 48);
static_assert(offsetof(asr_projection_exec_u3_request, run) == 0);
static_assert(offsetof(asr_projection_exec_u3_request, cancel_ptr) == 40);
static_assert(sizeof(std::atomic<bool>) == 1 && std::atomic<bool>::is_always_lock_free);
#endif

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
#ifdef ASR_POINTWISE_CONV1
    case Projection::conv1: return ASR_PROJECTION_EXEC_CONV1;
#endif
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
#ifdef ASR_POINTWISE_CONV1
        if (job.projection() == Projection::conv1)
            return execute_conv1(job, identity, run, result, projection, enter_ns);
#endif
        const std::size_t works = job.work_count();
        const std::size_t tile_bytes = job.rx_bytes();
#ifdef ASR_BTT19_GROUP_EXEC
        const auto *groups = &asr_btt19_groups[projection == ASR_PROJECTION_EXEC_OUT ? 0 : 2];
        if (!job.variable_packets() || works != 2 * ASR_BTT19_LEAF_COUNT ||
            tile_bytes != ASR_BTT19_MAX_GROUP_RX_BYTES / ASR_BTT19_LEAF_COUNT ||
            job.tx().size() != groups[0].tx_bytes + groups[1].tx_bytes)
            throw std::invalid_argument("BTT19 requires the frozen compact 16x16 projection schedule");
#endif
        if (!works || !tile_bytes || job.tx().empty() ||
            ASR_PROJECTION_EXEC_RX_BYTES % tile_bytes ||
            works != ASR_PROJECTION_EXEC_RX_BYTES / tile_bytes ||
            job.aggregate_bytes() != ASR_PROJECTION_EXEC_RX_BYTES)
            throw std::invalid_argument("projection job dimensions do not match executor profile");
        // One build uses one frozen M3 table. The executor also checks the
        // profile-specific TX length before any DMA programming.
        const std::size_t packet_bytes = job.work(0).tx_bytes;
        if (!packet_bytes || (!job.variable_packets() &&
            packet_bytes > (std::numeric_limits<std::size_t>::max)() / works))
            throw std::length_error("projection TX byte count overflow");
        const std::size_t packed_tx_bytes = job.variable_packets()
            ? job.tx().size() : packet_bytes * works;
        if (packed_tx_bytes > (std::numeric_limits<__u32>::max)())
            throw std::length_error("projection TX byte count exceeds UAPI");
        const auto pack_start_ns = profile_ ? monotonic_ns() : 0;
        std::vector<std::uint8_t> packed_tx;
        const std::uint8_t *tx_data = job.tx().data();
        if (!job.variable_packets()) packed_tx.reserve(packed_tx_bytes);
        std::size_t expected_tx_offset = 0;
        for (std::size_t index = 0; index < job.work_count(); ++index) {
            const Work &work = job.work(index);
            if (work.rx_bytes != tile_bytes || !work.tx_bytes ||
                (!job.variable_packets() && work.tx_bytes != packet_bytes) ||
                work.tx_offset > job.tx().size() ||
                work.tx_bytes > job.tx().size() - work.tx_offset ||
                (job.variable_packets() && work.tx_offset != expected_tx_offset))
                throw std::invalid_argument("projection work packet bounds do not match executor profile");
            if (!job.variable_packets()) {
                packed_tx.insert(packed_tx.end(), job.tx().begin() + work.tx_offset,
                                 job.tx().begin() + work.tx_offset + work.tx_bytes);
            }
            expected_tx_offset += work.tx_bytes;
        }
        if ((job.variable_packets() && expected_tx_offset != packed_tx_bytes) ||
            (!job.variable_packets() && packed_tx.size() != packed_tx_bytes))
            throw std::runtime_error("projection packed TX byte count mismatch");
        if (!job.variable_packets()) tx_data = packed_tx.data();
        const auto pack_end_ns = profile_ ? monotonic_ns() : 0;

        if (run.cancelled()) {
            result.status = fixed::BackendStatus::cancelled;
            return result;
        }

        std::vector<std::uint8_t> rx(ASR_PROJECTION_EXEC_RX_BYTES, 0);

#ifdef ASR_BTT19_GROUP_EXEC
        asr_projection_exec_u3_request group_request{};
        auto &request = group_request.run;
        group_request.cancel_ptr = static_cast<__u64>(reinterpret_cast<std::uintptr_t>(
            &fixed::cancellation_flag(run)));
#else
        asr_projection_exec_request request{};
#endif
        request.tx_ptr = static_cast<__u64>(reinterpret_cast<std::uintptr_t>(tx_data));
        request.rx_ptr = static_cast<__u64>(reinterpret_cast<std::uintptr_t>(rx.data()));
        request.projection = projection;
        request.tx_bytes = static_cast<__u32>(packed_tx_bytes);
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
#ifdef ASR_BTT19_GROUP_EXEC
            const int rc = ioctl(fd_, ASR_PROJECTION_EXEC_U3_RUN, &group_request);
#else
            const int rc = ioctl(fd_, ASR_PROJECTION_EXEC_RUN, &request);
#endif
            if (rc < 0) {
                const int error = errno;
                result.status = status_for_errno(error, run.cancelled());
                result.raw_status = static_cast<std::uint32_t>(error);
#ifndef ASR_BTT19_GROUP_EXEC
                result.completed_works = request.completed_works;
#endif
                return result;
            }
            if (profile_) ioctl_end_ns = monotonic_ns();
        }

        result.raw_status = 0;
#ifndef ASR_BTT19_GROUP_EXEC
        result.completed_works = request.completed_works;
#endif
        if (!request.job_id || request.projection != projection ||
            request.tx_bytes != packed_tx_bytes || request.rx_bytes != rx.size() ||
            request.completed_works != works)
            throw std::runtime_error("projection executor returned an invalid completion record");

        if (run.cancelled()) {
            result.status = fixed::BackendStatus::cancelled;
            return result;
        }

        std::vector<std::uint8_t> aggregate(job.aggregate_bytes(), 0);
        for (std::size_t wi = 0; wi < job.work_count(); ++wi) {
            const std::size_t tile_base = wi * tile_bytes;
            for (std::size_t row = 0; row < job.work(wi).m_valid; ++row) {
                const OutputRowCopy copy = job.copy_row(wi, row);
                if (copy.src_offset > tile_bytes ||
                    copy.length > tile_bytes - copy.src_offset ||
                    copy.dst_offset > aggregate.size() ||
                    copy.length > aggregate.size() - copy.dst_offset ||
                    tile_base > rx.size() || tile_bytes > rx.size() - tile_base)
                    throw std::runtime_error("projection output copy plan exceeds returned buffer");
                std::memcpy(aggregate.data() + copy.dst_offset,
                            rx.data() + tile_base + copy.src_offset, copy.length);
            }
        }

        if (run.cancelled()) {
            result.status = fixed::BackendStatus::cancelled;
            return result;
        }
#ifdef ASR_BTT19_GROUP_EXEC
        result.completed_works = request.completed_works;
#endif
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
                     "ASR_HYBRID_HAL_PROFILE job_id=%llu projection=%u total_ns=%llu pack_ns=%llu ioctl_ns=%llu assemble_ns=%llu tx_bytes=%u rx_bytes=%u\n",
                         static_cast<unsigned long long>(request.job_id), projection,
                         static_cast<unsigned long long>(complete_ns - enter_ns),
                         static_cast<unsigned long long>(pack_end_ns - pack_start_ns),
                         static_cast<unsigned long long>(ioctl_end_ns - submit_ns),
                         static_cast<unsigned long long>(complete_ns - ioctl_end_ns),
                         request.tx_bytes, request.rx_bytes);
        }
        return result;
    }

private:
#ifdef ASR_POINTWISE_CONV1
    fixed::BackendResult execute_conv1(const PreparedJob &job,
                                       const fixed::CallIdentity &identity,
                                       const fixed::RunContext &run,
                                       fixed::BackendResult result,
                                       std::uint32_t projection,
                                       std::uint64_t enter_ns)
    {
        const std::size_t band_work_count = 24;
        const std::size_t band_count = 38;
        const std::size_t packet_bytes = 4104;
        const std::size_t tile_bytes = 1024;
        const std::size_t total_works = band_work_count * band_count;
        const char *batch_setting = std::getenv("ASR_CONV1_BATCH");
        const bool batch = batch_setting && std::strcmp(batch_setting, "1") == 0;
        const std::size_t submission_works = batch ? total_works : band_work_count;
        static_assert(ATOMIC_BOOL_LOCK_FREE == 2 && sizeof(std::atomic<bool>) == 1,
                      "Conv1 batch cancellation uses the target's atomic byte flag");
        if (job.work_count() != total_works || job.aggregate_bytes() != 933888 ||
            job.rx_bytes() != tile_bytes || job.tx().size() != 3793920)
            throw std::invalid_argument("Conv1 job dimensions do not match native 16x16 profile");

        for (std::size_t index = 0; index < total_works; ++index) {
            const Work &work = job.work(index);
            if (work.tx_bytes != packet_bytes || work.rx_bytes != tile_bytes ||
                work.m0 != (index / band_work_count) * 16 || work.n0 != (index % band_work_count) * 16 ||
                work.m_valid != 16 || work.n_valid != 16 ||
                work.tx_offset > job.tx().size() ||
                work.tx_bytes > job.tx().size() - work.tx_offset)
                throw std::invalid_argument("Conv1 work table is not ordered as 24-work M bands");
        }

        fixed::BackendResult failed = result;
        failed.completed_works = 0;
        std::vector<std::uint8_t> aggregate(job.aggregate_bytes(), 0);
        std::uint64_t total_ioctl_ns = 0;
        std::uint64_t total_tx_bytes = 0;
        std::uint64_t total_rx_bytes = 0;
        std::uint64_t total_pack_ns = 0;
        std::uint64_t total_assemble_ns = 0;
        std::unique_lock<std::mutex> guard(execute_mutex_);
        for (std::size_t first_work = 0; first_work < total_works; first_work += submission_works) {
            if (run.cancelled()) {
                failed.status = fixed::BackendStatus::cancelled;
                return failed;
            }

            const std::uint64_t pack_ns = profile_ ? monotonic_ns() : 0;
            std::vector<std::uint8_t> packed_tx;
            packed_tx.reserve(submission_works * packet_bytes);
            for (std::size_t local = 0; local < submission_works; ++local) {
                const Work &work = job.work(first_work + local);
                packed_tx.insert(packed_tx.end(), job.tx().begin() + work.tx_offset,
                                 job.tx().begin() + work.tx_offset + work.tx_bytes);
            }
            std::vector<std::uint8_t> rx(submission_works * tile_bytes, 0);
            asr_projection_exec_conv1_batch_request batch_request{};
            auto &request = batch_request.run;
            request.tx_ptr = static_cast<__u64>(reinterpret_cast<std::uintptr_t>(packed_tx.data()));
            request.rx_ptr = static_cast<__u64>(reinterpret_cast<std::uintptr_t>(rx.data()));
            request.projection = projection;
            request.tx_bytes = static_cast<__u32>(packed_tx.size());
            request.rx_bytes = static_cast<__u32>(rx.size());
            batch_request.cancel_ptr = static_cast<__u64>(
                reinterpret_cast<std::uintptr_t>(&fixed::cancellation_flag(run)));

            const std::uint64_t submit_ns = monotonic_ns();
            if (profile_) total_pack_ns += submit_ns - pack_ns;
            const int rc = batch ? ioctl(fd_, ASR_PROJECTION_EXEC_CONV1_BATCH, &batch_request)
                                 : ioctl(fd_, ASR_PROJECTION_EXEC_RUN, &request);
            if (rc < 0) {
                const int error = errno;
                failed.status = status_for_errno(error, run.cancelled());
                failed.raw_status = static_cast<std::uint32_t>(error);
                return failed;
            }
            const std::uint64_t ioctl_end_ns = monotonic_ns();
            if (!request.job_id || request.projection != projection ||
                request.tx_bytes != packed_tx.size() || request.rx_bytes != rx.size() ||
                request.completed_works != submission_works)
                throw std::runtime_error("Conv1 band returned an invalid completion record");

            std::fprintf(stderr,
                         "ASR_HYBRID_HAL_%s job_id=%llu projection=%u chunk=%llu invocation=%llu band=%u bands=%u works=%u tx_bytes=%u rx_bytes=%u\n",
                         batch ? "BATCH" : "BAND",
                         static_cast<unsigned long long>(request.job_id), projection,
                         static_cast<unsigned long long>(identity.run.chunk_sequence),
                         static_cast<unsigned long long>(identity.invocation_sequence),
                         static_cast<unsigned>(first_work / band_work_count), static_cast<unsigned>(band_count),
                         static_cast<unsigned>(request.completed_works), request.tx_bytes, request.rx_bytes);
            total_ioctl_ns += ioctl_end_ns >= submit_ns ? ioctl_end_ns - submit_ns : 0;
            total_tx_bytes += packed_tx.size();
            total_rx_bytes += rx.size();
            failed.completed_works += request.completed_works;

            if (run.cancelled()) {
                failed.status = fixed::BackendStatus::cancelled;
                return failed;
            }

            const std::uint64_t assemble_ns = profile_ ? monotonic_ns() : 0;
            for (std::size_t local = 0; local < submission_works; ++local) {
                const std::size_t work_index = first_work + local;
                for (std::size_t row = 0; row < job.work(work_index).m_valid; ++row) {
                    const OutputRowCopy copy = job.copy_row(work_index, row);
                    const std::size_t tile_base = local * tile_bytes;
                    if (copy.src_offset > tile_bytes || copy.length > tile_bytes - copy.src_offset ||
                        copy.dst_offset > aggregate.size() || copy.length > aggregate.size() - copy.dst_offset ||
                        tile_base > rx.size() || tile_bytes > rx.size() - tile_base)
                        throw std::runtime_error("Conv1 output copy plan exceeds returned band buffer");
                    std::memcpy(aggregate.data() + copy.dst_offset,
                                rx.data() + tile_base + copy.src_offset, copy.length);
                }
            }
            if (profile_) total_assemble_ns += monotonic_ns() - assemble_ns;
        }
        guard.unlock();

        if (run.cancelled()) {
            failed.status = fixed::BackendStatus::cancelled;
            return failed;
        }
        failed.status = fixed::BackendStatus::success;
        failed.raw_status = 0;
        failed.completed_works = total_works;
        failed.output_le = std::move(aggregate);
        const std::uint64_t complete_ns = monotonic_ns();
        std::fprintf(stderr,
                     "ASR_HYBRID_HAL_LOGICAL projection=%u chunk=%llu invocation=%llu bands=%u works=%u tx_bytes=%llu rx_bytes=%llu schedule=%s\n",
                     projection,
                     static_cast<unsigned long long>(identity.run.chunk_sequence),
                     static_cast<unsigned long long>(identity.invocation_sequence),
                     static_cast<unsigned>(band_count), static_cast<unsigned>(total_works),
                     static_cast<unsigned long long>(total_tx_bytes),
                     static_cast<unsigned long long>(total_rx_bytes), job.schedule_sha256());
        if (profile_)
            std::fprintf(stderr,
                         "ASR_HYBRID_HAL_LOGICAL_TIMING projection=%u total_ns=%llu ioctl_ns=%llu pack_ns=%llu assemble_ns=%llu\n",
                         projection,
                         static_cast<unsigned long long>(complete_ns - enter_ns),
                         static_cast<unsigned long long>(total_ioctl_ns),
                         static_cast<unsigned long long>(total_pack_ns),
                         static_cast<unsigned long long>(total_assemble_ns));
        return failed;
    }
#endif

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
