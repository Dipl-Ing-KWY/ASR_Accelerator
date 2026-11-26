#ifndef ASR_FIXED_PROJECTION_BACKEND_H
#define ASR_FIXED_PROJECTION_BACKEND_H
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <mutex>
#include <string>
#include <vector>
#include <stdexcept>

namespace asr {
namespace hal { class PreparedJob; }
namespace fixed {
struct RunIdentity {
    std::uint64_t capture_epoch, stream_generation, chunk_sequence;
};
struct CallIdentity {
    RunIdentity run;
    std::uint64_t invocation_sequence;
};
class RunContext {
public:
    explicit RunContext(RunIdentity identity)
        : identity_(identity), cancelled_(false) {
        if (!identity.capture_epoch || !identity.stream_generation)
            throw std::invalid_argument("run identity must be nonzero");
    }
    RunIdentity identity() const noexcept { return identity_; }
    void cancel() noexcept {
        bool changed = false;
        {
            std::lock_guard<std::mutex> guard(commit_mutex_);
            if (!cancelled_.load(std::memory_order_relaxed)) {
                cancelled_.store(true, std::memory_order_release);
                changed = true;
            }
        }
        if (changed) cancelled_cv_.notify_all();
    }
    bool cancelled() const noexcept {
        return cancelled_.load(std::memory_order_acquire);
    }
    bool wait_cancelled_until(std::chrono::steady_clock::time_point deadline) const {
        std::unique_lock<std::mutex> lock(commit_mutex_);
        return cancelled_cv_.wait_until(lock, deadline, [this] {
            return cancelled_.load(std::memory_order_acquire);
        });
    }
private:
    friend struct FixedProjectionKernel;
    bool commit_allowed() const noexcept {
        std::lock_guard<std::mutex> guard(commit_mutex_);
        return !cancelled_.load(std::memory_order_acquire);
    }
    const RunIdentity identity_;
    std::atomic<bool> cancelled_;
    mutable std::mutex commit_mutex_;
    mutable std::condition_variable cancelled_cv_;
};
// The caller retains the RunContext until the synchronous batch ioctl returns.
const std::atomic<bool> &cancellation_flag(const RunContext &run) noexcept;
enum class BackendStatus { success=0, error=1, cancelled=2, timeout=3, offline=4 };
struct BackendResult {
    CallIdentity identity;
    BackendStatus status;
    std::uint32_t raw_status;
    std::size_t completed_works;
    std::string schedule_sha256;
    std::vector<std::uint8_t> output_le;
};
class Backend {
public:
    virtual ~Backend() {}
    virtual BackendResult execute(const hal::PreparedJob &, const CallIdentity &,
                                  const RunContext &) = 0;
};
} // namespace fixed
} // namespace asr
#endif
