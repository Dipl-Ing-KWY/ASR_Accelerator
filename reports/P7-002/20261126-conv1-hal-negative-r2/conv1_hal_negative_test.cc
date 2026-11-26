#include "job_planner.h"
#include "linux_projection_backend.h"
#include "asr_fixed_projection_backend.h"
#include "asr_projection_exec_uapi.h"
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <memory>
#include <cstdarg>
#include <string>
#include <sys/ioctl.h>
#include <unistd.h>

using namespace asr;
using namespace asr::hal;
static int mode = 0; // 0 success, 1 fail second, 2 fail final, 3 cancel after final return
static unsigned calls = 0;
static fixed::RunContext *active_run = nullptr;
extern "C" int __wrap_open(const char *, int, ...) { return 77; }
extern "C" int __wrap_close(int) { return 0; }
extern "C" int __wrap_ioctl(int, unsigned long request_id, ...) {
    va_list ap; va_start(ap, request_id);
    auto *r = va_arg(ap, asr_projection_exec_request *); va_end(ap);
    if (request_id != ASR_PROJECTION_EXEC_RUN || !r) { errno = EINVAL; return -1; }
    const unsigned call = calls++;
    if ((mode == 1 && call == 1) || (mode == 2 && call == 37)) { errno = EIO; return -1; }
    auto *rx = reinterpret_cast<std::uint8_t *>(static_cast<std::uintptr_t>(r->rx_ptr));
    for (unsigned local = 0; local < 24; ++local) {
        const unsigned m = call * 16;
        const unsigned n = local * 16;
        for (unsigned row = 0; row < 16; ++row)
            for (unsigned col = 0; col < 16; ++col) {
                const std::uint32_t value = (m + row) * 1000u + n + col;
                std::memcpy(rx + local * 1024 + row * 64 + col * 4, &value, 4);
            }
    }
    r->completed_works = 24; r->job_id = call + 1;
    if (mode == 3 && call == 37) active_run->cancel();
    return 0;
}

int main() {
    std::vector<std::uint8_t> a(608u * 128u, 0);
    std::vector<std::int8_t> b(128u * 384u, 0);
    MatrixInputs inputs{608, 128, 384, a.data(), a.size(), b.data(), b.size(), 128};
    PreparedJob job(Projection::conv1, inputs);
    const fixed::RunIdentity rid{1, 1, 9};
    fixed::CallIdentity cid{rid, 1};
    auto backend = hal::make_linux_projection_backend();
    for (mode = 0; mode != 4; ++mode) {
        calls = 0;
        fixed::RunContext run(rid); active_run = &run;
        const fixed::BackendResult r = backend->execute(job, cid, run);
        const unsigned expected_calls = mode == 1 ? 2 : (mode == 2 ? 38 : 38);
        if (calls != expected_calls) { std::fprintf(stderr, "FAIL mode=%d calls=%u expected=%u\n", mode, calls, expected_calls); return 10 + mode; }
        if (mode == 0) {
            if (r.status != fixed::BackendStatus::success || r.completed_works != 912 || r.output_le.size() != 933888) return 20;
            for (unsigned m = 0; m < 608; ++m) for (unsigned n = 0; n < 384; ++n) {
                std::uint32_t got = 0; std::memcpy(&got, r.output_le.data() + (m * 384u + n) * 4u, 4);
                if (got != m * 1000u + n) { std::fprintf(stderr, "FAIL layout m=%u n=%u got=%u\n", m,n,got); return 21; }
            }
            std::puts("PASS success: 38 calls; 608x384 global row-major values verified");
        } else if (mode == 1 || mode == 2) {
            const unsigned completed = mode == 1 ? 24 : 888;
            if (r.status != fixed::BackendStatus::error || r.raw_status != EIO || r.completed_works != completed || !r.output_le.empty()) return 30 + mode;
            std::printf("PASS failure-%s: calls=%u completed=%zu no aggregate\n", mode == 1 ? "second-band" : "final-band", calls, r.completed_works);
        } else {
            if (r.status != fixed::BackendStatus::cancelled || r.completed_works != 912 || !r.output_le.empty()) return 40;
            std::printf("PASS cancel-after-final-return: calls=%u completed=%zu no aggregate\n", calls, r.completed_works);
        }
    }
    return 0;
}


extern "C" int __wrap_open64(const char *, int, ...) { return 77; }
