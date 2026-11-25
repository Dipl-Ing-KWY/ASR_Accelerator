#define _FILE_OFFSET_BITS 64
#include "linux_staging.h"
#include "asr_uapi.h"
#include "fixture.h"
#include <algorithm>
#include <cerrno>
#include <cstdarg>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <system_error>
#include <fcntl.h>
#include <unistd.h>
#include <stdexcept>
#include <vector>
#include <sys/mman.h>
#include <sys/types.h>

using namespace asr::hal;
namespace {
struct Fake {
    int allocs = 0, releases = 0, closes = 0, maps = 0, unmaps = 0;
    int fail_alloc = 0, submits = 0, discards = 0;
    bool no_fixed = false, fail_submit = false, fail_discard = false, active = false, corrupt_submit_reply = false;
    unsigned projection = 0; std::uint8_t hash[32] = {};
    bool bad_caps = false, bad_reply = false, duplicate = false, fail_map = false, fail_unmap = false;
    std::vector<unsigned> roles;
    std::vector<std::uint64_t> released;
    std::vector<std::uint8_t> mapping;
    const std::vector<std::uint8_t> *expected = nullptr;
    bool copy_ok = false, params_ok = true;
    bool pool_small = false, buffer_small = false;
    int bad_cookie = 0;
    std::size_t page = 0, lengths[3] = {};
} f;
void require(bool b, const char *m) { if (!b) throw std::runtime_error(m); }
void reset(const PreparedJob &job) {
    require(f.params_ok, "syscall parameter mismatch");
    f = Fake(); f.expected = &job.tx();
    const long page = sysconf(_SC_PAGESIZE);
    require(page > 0 && (page & (page - 1)) == 0, "invalid host page");
    f.page = static_cast<std::size_t>(page);
    f.lengths[0] = job.tx().size(); f.lengths[1] = job.rx_bytes(); f.lengths[2] = job.aggregate_bytes();
}
template<class T> bool header_ok(const T &x) {
    return x.header.size == sizeof(x) && x.header.version == ASR_STAGING_ABI_VERSION && x.header.flags == 0;
}
template<class F> void rejects_code(F call, int code) {
    bool failed = false;
    try { call(); } catch (const std::system_error &e) { failed = e.code().value() == code; }
    require(failed, "expected system error code");
}
template<class F> void rejects(F call) {
    bool failed = false;
    try { call(); } catch (const std::exception &) { failed = true; }
    require(failed, "expected exception");
}
}
extern "C" int __wrap_open64(const char *path, int flags, ...) {
    f.params_ok = f.params_ok && path && std::strcmp(path, "/fake") == 0 && flags == (O_RDWR | O_CLOEXEC);
    return 42;
}
extern "C" int __wrap_close(int fd) { if (fd == 42) ++f.closes; return 0; }
extern "C" int __wrap_ioctl(int fd, unsigned long command, ...) {
    if (fd != 42) { errno = EBADF; return -1; }
    va_list args; va_start(args, command); void *ptr = va_arg(args, void *); va_end(args);
    if (command == ASR_STAGING_QUERY) {
        auto *x = static_cast<asr_staging_caps *>(ptr);
        f.params_ok = f.params_ok && header_ok(*x) && !x->capabilities && !x->page_shift &&
            !x->pool_bytes && !x->used_bytes && !x->max_buffer_bytes && !x->reserved;
        x->capabilities = f.bad_caps ? 0 : ASR_STAGING_CAP_COHERENT | ASR_STAGING_CAP_TX_MMAP | (f.no_fixed ? 0 : ASR_STAGING_CAP_FIXED_SUBMIT);
        x->page_shift = 0;
        while ((std::size_t(1) << x->page_shift) < f.page) ++x->page_shift;
        x->pool_bytes = 16U * 1024U * 1024U; x->max_buffer_bytes = 8U * 1024U * 1024U;
        if (f.pool_small) x->used_bytes = x->pool_bytes - f.page;
        if (f.buffer_small) x->max_buffer_bytes = f.page;
        return 0;
    }
    if (command == ASR_STAGING_ALLOC) {
        auto *x = static_cast<asr_staging_alloc *>(ptr);
        ++f.allocs; f.roles.push_back(x->role);
        const std::size_t index = static_cast<std::size_t>(f.allocs - 1);
        f.params_ok = f.params_ok && index < 3 && header_ok(*x) && x->role == index + 1 &&
            x->length_bytes == f.lengths[index] && !x->reserved && !x->mapped_bytes &&
            !x->handle && !x->generation && !x->mmap_offset;
        if (f.allocs == f.fail_alloc) { errno = ENOMEM; return -1; }
        x->mapped_bytes = (x->length_bytes + f.page - 1) & ~std::uint64_t(f.page - 1);
        x->handle = static_cast<unsigned>(f.allocs); x->generation = 10U + x->handle;
        x->mmap_offset = x->role == ASR_STAGING_ROLE_TX ? f.page : 0U;
        if (f.allocs == 1 && f.bad_cookie == 1) x->mmap_offset = f.page + 1;
        if (f.allocs == 1 && f.bad_cookie == 2) x->mmap_offset = std::uint64_t(1) << 63;
        if (f.bad_reply) x->reserved = 1;
        if (f.duplicate && f.allocs == 2) { x->handle = 1; x->generation = 11; }
        return 0;
    }
    if (command == ASR_STAGING_SUBMIT_FIXED) {
        auto *x = static_cast<asr_staging_submit *>(ptr); ++f.submits;
        f.params_ok = f.params_ok && header_ok(*x) && !x->reserved && !x->token &&
            x->projection_id == f.projection && !std::memcmp(x->schedule_sha256, f.hash, 32) &&
            x->tx.handle == 1 && x->tx.generation == 11 && x->rx.handle == 2 && x->rx.generation == 12 &&
            x->aggregate.handle == 3 && x->aggregate.generation == 13 && f.unmaps == 1 && f.copy_ok && !f.active;
        if (f.fail_submit) { errno = EIO; return -1; }
        f.active = true; x->token = 0x1234; if (f.corrupt_submit_reply) x->schedule_sha256[0] ^= 1; return 0;
    }
    if (command == ASR_STAGING_DISCARD_FIXED) {
        auto *x = static_cast<asr_staging_discard *>(ptr); ++f.discards;
        f.params_ok = f.params_ok && header_ok(*x) && !x->reserved && x->token == 0x1234 && f.active;
        if (f.fail_discard) { errno = EIO; return -1; }
        f.active = false; return 0;
    }
    if (command == ASR_STAGING_RELEASE) {
        auto *x = static_cast<asr_staging_release *>(ptr);
        f.params_ok = f.params_ok && header_ok(*x) && !x->reserved && x->handle >= 1 &&
            x->handle <= 3 && x->generation == x->handle + 10;
        ++f.releases; f.released.push_back(x->handle);
        return 0;
    }
    errno = EINVAL; return -1;
}
extern "C" void *__wrap_mmap64(void *address, std::size_t length, int prot, int flags, int fd, off64_t offset) {
    ++f.maps;
    const std::size_t rounded = (f.lengths[0] + f.page - 1) & ~(f.page - 1);
    f.params_ok = f.params_ok && !address && length == rounded && prot == (PROT_READ | PROT_WRITE) &&
        flags == MAP_SHARED && fd == 42 && offset == static_cast<off64_t>(f.page);
    if (f.fail_map || !f.params_ok) { errno = ENOMEM; return MAP_FAILED; }
    f.mapping.assign(length, 0xcd);
    return f.mapping.data();
}
extern "C" int __wrap_munmap(void *addr, std::size_t length) {
    ++f.unmaps;
    if (addr != f.mapping.data() || length != f.mapping.size()) { errno = EINVAL; return -1; }
    f.copy_ok = length >= f.expected->size() &&
        std::equal(f.expected->begin(), f.expected->end(), f.mapping.begin()) &&
        std::all_of(f.mapping.begin() + f.expected->size(), f.mapping.end(), [](std::uint8_t v) { return v == 0; });
    if (f.fail_unmap && f.unmaps == 1) { errno = EIO; return -1; }
    return 0;
}
static unsigned hex(char c) { return c >= '0' && c <= '9' ? c - '0' : c - 'a' + 10; }
static void run(const Fixture &fixture, unsigned projection) {
    std::vector<std::uint8_t> a(std::size_t(fixture.rows)*fixture.k, 0x7a);
    std::vector<std::int8_t> b(std::size_t(fixture.k)*fixture.cols, 3);
    MatrixInputs in = {fixture.rows, fixture.k, fixture.cols, a.data(), a.size(), b.data(), b.size(), fixture.za};
    PreparedJob job(fixture.projection, in);
    auto setup = [&] {
        reset(job); f.projection = projection;
        for (unsigned i=0; i<32; ++i) f.hash[i] = static_cast<std::uint8_t>((hex(fixture.sha[2*i]) << 4) | hex(fixture.sha[2*i+1]));
    };
    setup();
    {
        LinuxStagedJob staged(job, "/fake");
        require(staged.submit_fixed() == 0x1234 && f.submits == 1, "token or submit");
        rejects([&] { (void)staged.submit_fixed(); });
        require(f.submits == 1, "duplicate submitted to kernel");
        staged.discard_fixed(); require(f.discards == 1 && !f.active, "discard");
    }
    require(f.params_ok && f.released == std::vector<std::uint64_t>({3,2,1}) && f.closes == 1, "normal cleanup");
    setup(); f.fail_submit = true;
    { LinuxStagedJob staged(job, "/fake"); rejects_code([&] { (void)staged.submit_fixed(); }, EIO); }
    require(f.params_ok && f.submits == 1 && f.discards == 0 && f.releases == 3 && f.closes == 1, "submit failure cleanup");
    setup(); f.corrupt_submit_reply = true;
    { LinuxStagedJob staged(job, "/fake"); rejects_code([&] { (void)staged.submit_fixed(); }, EPROTO); }
    require(f.params_ok && f.submits == 1 && f.discards == 1 && !f.active && f.closes == 1,
            "corrupt submit response discards accepted job and closes");
    setup(); f.fail_discard = true;
    { LinuxStagedJob staged(job, "/fake"); (void)staged.submit_fixed(); rejects_code([&] { staged.discard_fixed(); }, EIO); }
    require(f.params_ok && f.closes == 1, "discard failure closes owner");
    setup(); f.no_fixed = true;
    rejects([&] { LinuxStagedJob staged(job, "/fake"); (void)staged.submit_fixed(); });
    require(f.params_ok && f.submits == 0 && f.closes == 1, "missing fixed capability rejected");
}
int main() {
    try {
        run(fixture_out, ASR_STAGING_PROJECTION_OUT);
        run(fixture_ffn3, ASR_STAGING_PROJECTION_FFN3);
        std::cout << "PASS fixed submit syscall fake: both projections, identity, ownership and failures\n";
        return 0;
    } catch (const std::exception &e) { std::cerr << "FAIL: " << e.what() << '\n'; return 1; }
}
