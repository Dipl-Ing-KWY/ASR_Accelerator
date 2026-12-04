#include "linux_ffn3_matrix_port.h"
#include "asr_w0_ffn3_uapi.h"

#include <cerrno>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <system_error>
#include <unistd.h>

namespace asr {
namespace hal {
namespace {

static_assert(sizeof(asr_w0_ffn3_caps_v1) == 60, "W0 caps v1 layout");
static_assert(sizeof(asr_w0_ffn3_handles_v1) == 12, "W0 handles v1 layout");
static_assert(sizeof(asr_w0_ffn3_completion_v1) == 72, "W0 completion v1 layout");

std::uint64_t join(std::uint32_t low, std::uint32_t high)
{
    return (std::uint64_t(high) << 32) | low;
}

class FdSession final : public W0KernelSession {
public:
    FdSession()
    {
        fd_ = open(ASR_W0_FFN3_DEVICE, O_RDWR | O_CLOEXEC | O_NOFOLLOW);
        if (fd_ < 0)
            throw std::system_error(errno, std::generic_category(), "open W0 FFN3 device");
        struct stat st{};
        const int ret = fstat(fd_, &st);
        if (ret || !S_ISCHR(st.st_mode)) {
            const int error = ret ? errno : ENODEV;
            close(fd_);
            throw std::system_error(error, std::generic_category(), "W0 FFN3 character device");
        }
    }

    ~FdSession() override { close(fd_); }

    bool query(W0KernelAttestation* result) override
    {
        asr_w0_ffn3_caps_v1 q{};
        if (ioctl(fd_, ASR_W0_FFN3_QUERY, &q) != 0)
            return false;
        const auto has = [&](std::uint32_t flag) { return (q.flags & flag) != 0; };
        result->contract_version = q.version;
        result->identity = q.id;
        result->build = q.build;
        result->config = q.config;
        result->abi = q.abi;
        result->clock = {q.fclk0_ctrl, q.fclk0_gate, q.iopll_ctrl, q.boot_mode,
                         q.pll_status, q.ps_hz, join(q.ccf_hz_lo, q.ccf_hz_hi),
                         q.ccf_enabled == 1};
        result->exclusive_irq = has(ASR_W0_CAP_EXCLUSIVE_IRQ);
        result->owner_idle = has(ASR_W0_CAP_IDLE);
        result->irq_disabled = has(ASR_W0_CAP_IRQ_DISABLED);
        result->permanently_owned_backing = has(ASR_W0_CAP_PERMANENT);
        result->no_userspace_mmap = has(ASR_W0_CAP_NO_MMAP);
        result->no_release_on_close = has(ASR_W0_CAP_NO_CLOSE_FREE);
        result->no_unbind_or_reprobe = has(ASR_W0_CAP_NO_UNBIND);
        result->verified_fixed_pool = has(ASR_W0_CAP_FIXED_POOL);
        return true;
    }

    bool allocate_fixed_ffn3(W0KernelFfn3Buffers* result) override
    {
        if (ioctl(fd_, ASR_W0_FFN3_ALLOC, &handles_) != 0)
            return false;
        *result = {{handles_.a, ASR_W0_FFN3_A_SIZE}, {handles_.b, ASR_W0_FFN3_B_SIZE},
                   {handles_.c, ASR_W0_FFN3_C_SIZE}};
        return true;
    }

    bool seal_fixed_ffn3_b(std::uint32_t handle, const std::uint8_t* data,
                          std::size_t n) override
    {
        return handle == handles_.b && n == ASR_W0_FFN3_B_SIZE &&
            write(fd_, data, n) == static_cast<ssize_t>(n);
    }

    bool stage_ffn3_a(std::uint32_t handle, const std::uint8_t* data, std::size_t n) override
    {
        return handle == handles_.a && n == ASR_W0_FFN3_A_SIZE &&
            write(fd_, data, n) == static_cast<ssize_t>(n);
    }

    bool discard_staged_a(std::uint32_t handle) noexcept override
    {
        return handle == handles_.a && ioctl(fd_, ASR_W0_FFN3_DISCARD_A, 0) == 0;
    }

    bool submit(const asr_matrix_job_v1& descriptor, W0KernelCompletion* result) override
    {
        asr_w0_ffn3_completion_v1 done{};
        if (ioctl(fd_, ASR_MATRIX_SUBMIT_V1, &descriptor) != 0 ||
            ioctl(fd_, ASR_W0_FFN3_COMPLETION, &done) != 0)
            return false;
        readable_generation_ = join(done.generation_lo, done.generation_hi);
        result->descriptor = done.descriptor;
        result->terminal = {readable_generation_, done.status, done.error, done.node,
                            done.rd_bytes, done.wr_bytes, done.rd_pending, done.wr_pending};
        result->irq_quiesced = (done.flags & ASR_W0_DONE_IRQ_QUIESCED) != 0;
        result->c_acquired_for_cpu = (done.flags & ASR_W0_DONE_CPU_ACQUIRED) != 0;
        return true;
    }

    std::size_t read_retired_ffn3_c(std::uint32_t handle, std::uint64_t generation,
                                    std::uint8_t* data, std::size_t n) override
    {
        if (handle != handles_.c || !generation || generation != readable_generation_ ||
            n != ASR_W0_FFN3_C_SIZE)
            return 0;
        if (read(fd_, data, n) != static_cast<ssize_t>(n))
            return 0;
        readable_generation_ = 0;
        return n;
    }

    void quarantine_permanently() noexcept override
    {
        (void)ioctl(fd_, ASR_W0_FFN3_QUARANTINE, 0);
    }

private:
    int fd_ = -1;
    asr_w0_ffn3_handles_v1 handles_{};
    std::uint64_t readable_generation_ = 0;
};
} // namespace

std::unique_ptr<MatrixPort> make_linux_ffn3_fd_port(bool explicit_enable)
{
    if (!explicit_enable)
        throw std::invalid_argument("W0 FFN3 device requires explicit enablement");
    return make_linux_ffn3_matrix_port(std::make_unique<FdSession>(), true);
}
} // namespace hal
} // namespace asr
