#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif

#include "linux_staging.h"
#include "asr_uapi.h"

#include <cerrno>
#include <cstddef>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <system_error>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

namespace asr {
namespace hal {
namespace {

static_assert(sizeof(off_t) >= 8, "staging cookies require 64-bit mmap offsets");

template <class Request>
Request make_request()
{
    Request request{};
    request.header.size = sizeof(request);
    request.header.version = ASR_STAGING_ABI_VERSION;
    return request;
}

template <class Request>
bool valid_header(const Request &request)
{
    return request.header.size == sizeof(request) &&
           request.header.version == ASR_STAGING_ABI_VERSION && !request.header.flags;
}

void checked_ioctl(int fd, unsigned long command, void *request, const char *operation)
{
    if (ioctl(fd, command, request) < 0)
        throw std::system_error(errno, std::generic_category(), operation);
}

std::uint64_t preflight(const asr_staging_caps &caps, const std::size_t (&lengths)[3],
                        std::size_t (&rounded)[3])
{
    const auto required = ASR_STAGING_CAP_COHERENT | ASR_STAGING_CAP_TX_MMAP;
    const long host_page = sysconf(_SC_PAGESIZE);
    if (!valid_header(caps) || caps.reserved || (caps.capabilities & required) != required ||
        caps.page_shift >= std::numeric_limits<std::size_t>::digits || host_page <= 0 ||
        caps.used_bytes > caps.pool_bytes || caps.max_buffer_bytes > caps.pool_bytes)
        throw std::system_error(EPROTO, std::generic_category(), "staging capabilities");

    const std::size_t page = std::size_t{1} << caps.page_shift;
    if (page != static_cast<std::size_t>(host_page) || caps.max_buffer_bytes < page)
        throw std::system_error(EPROTO, std::generic_category(), "staging page size");

    std::uint64_t available = caps.pool_bytes - caps.used_bytes;
    for (std::size_t index = 0; index < 3; ++index) {
        const auto length = lengths[index];
        if (!length || length > std::numeric_limits<std::size_t>::max() - (page - 1))
            throw std::invalid_argument("invalid staging buffer length");
        rounded[index] = (length + page - 1) & ~(page - 1);
        if (rounded[index] > caps.max_buffer_bytes || rounded[index] > available)
            throw std::system_error(ENOSPC, std::generic_category(), "staging capacity");
        available -= rounded[index];
    }
    return page;
}

std::uint8_t hex_digit(char value)
{
    if (value >= '0' && value <= '9')
        return static_cast<std::uint8_t>(value - '0');
    if (value >= 'a' && value <= 'f')
        return static_cast<std::uint8_t>(value - 'a' + 10);
    throw std::invalid_argument("invalid fixed schedule identity");
}

std::array<std::uint8_t, 32> schedule_digest(const char *hash)
{
    std::array<std::uint8_t, 32> digest{};
    if (!hash || std::strlen(hash) != digest.size() * 2)
        throw std::invalid_argument("invalid fixed schedule identity length");
    for (std::size_t i = 0; i < digest.size(); ++i)
        digest[i] = static_cast<std::uint8_t>((hex_digit(hash[2 * i]) << 4) |
                                              hex_digit(hash[2 * i + 1]));
    return digest;
}

std::uint32_t projection_id(Projection projection)
{
    switch (projection) {
    case Projection::out: return ASR_STAGING_PROJECTION_OUT;
    case Projection::ffn3: return ASR_STAGING_PROJECTION_FFN3;
    case Projection::ffn3_next: break;
    }
    throw std::invalid_argument("invalid fixed projection");
}

} // namespace

LinuxStagedJob::LinuxStagedJob(const PreparedJob &job, const char *device)
    : schedule_digest_(schedule_digest(job.schedule_sha256())), projection_id_(projection_id(job.projection()))
{
    if (!device || !*device)
        throw std::invalid_argument("staging device path is empty");

    fd_ = open(device, O_RDWR | O_CLOEXEC);
    if (fd_ < 0)
        throw std::system_error(errno, std::generic_category(), "open staging device");

    try {
        auto caps = make_request<asr_staging_caps>();
        checked_ioctl(fd_, ASR_STAGING_QUERY, &caps, "query staging device");
        const std::size_t lengths[] = {job.tx().size(), job.rx_bytes(), job.aggregate_bytes()};
        std::size_t rounded[3];
        const std::uint64_t page = preflight(caps, lengths, rounded);
        supports_submit_ = (caps.capabilities & ASR_STAGING_CAP_FIXED_SUBMIT) != 0;
        const std::uint32_t roles[] = {ASR_STAGING_ROLE_TX, ASR_STAGING_ROLE_RX,
                                       ASR_STAGING_ROLE_AGGREGATE};
        off_t tx_offset = 0;
        for (std::size_t index = 0; index < 3; ++index) {
            auto request = make_request<asr_staging_alloc>();
            request.role = roles[index];
            request.length_bytes = lengths[index];
            checked_ioctl(fd_, ASR_STAGING_ALLOC, &request, "allocate staging buffer");
            for (std::size_t previous = 0; previous < index; ++previous) {
                if (request.handle == buffers_[previous].handle)
                    throw std::system_error(EPROTO, std::generic_category(), "duplicate staging handle");
            }
            buffers_[index] = {request.handle, request.generation, request.mapped_bytes};
            if (!valid_header(request) || request.reserved || request.role != roles[index] ||
                request.length_bytes != lengths[index] || !request.handle || !request.generation ||
                request.mapped_bytes != rounded[index])
                throw std::system_error(EPROTO, std::generic_category(), "staging allocation reply");

            const auto offset = static_cast<std::uint64_t>(request.mmap_offset);
            if (index == 0) {
                if (!offset || offset % page ||
                    offset > static_cast<std::uint64_t>(std::numeric_limits<off_t>::max()))
                    throw std::system_error(EPROTO, std::generic_category(), "TX mapping offset");
                tx_offset = static_cast<off_t>(offset);
            } else if (offset) {
                throw std::system_error(EPROTO, std::generic_category(), "private buffer mapping offset");
            }
        }

        void *mapping = mmap(nullptr, rounded[0], PROT_READ | PROT_WRITE, MAP_SHARED, fd_, tx_offset);
        if (mapping == MAP_FAILED)
            throw std::system_error(errno, std::generic_category(), "map staging TX");
        mapping_ = mapping;
        mapping_bytes_ = rounded[0];
        if (!mapping_)
            throw std::system_error(EPROTO, std::generic_category(), "null staging mapping");
        std::memcpy(mapping_, job.tx().data(), lengths[0]);
        auto *tail = static_cast<std::uint8_t *>(mapping_) + lengths[0];
        std::memset(tail, 0, rounded[0] - lengths[0]);
        if (munmap(mapping_, mapping_bytes_) < 0)
            throw std::system_error(errno, std::generic_category(), "unmap staging TX");
        mapping_bytes_ = 0;
        mapping_ = nullptr;
    } catch (...) {
        cleanup();
        throw;
    }
}

LinuxStagedJob::~LinuxStagedJob()
{
    cleanup();
}

StagedBuffer LinuxStagedJob::buffer(BufferRole role) const
{
    if (fd_ < 0)
        throw std::system_error(EBADF, std::generic_category(), "staging file closed");
    switch (role) {
    case BufferRole::tx: return buffers_[0];
    case BufferRole::rx: return buffers_[1];
    case BufferRole::aggregate: return buffers_[2];
    }
    throw std::invalid_argument("invalid staging buffer role");
}

std::uint64_t LinuxStagedJob::submit_fixed()
{
    if (fd_ < 0)
        throw std::system_error(EBADF, std::generic_category(), "staging file closed");
    if (!supports_submit_)
        throw std::system_error(EOPNOTSUPP, std::generic_category(), "fixed staging submit unavailable");
    if (token_)
        throw std::system_error(EBUSY, std::generic_category(), "fixed staging job already accepted");
    auto request = make_request<asr_staging_submit>();
    request.projection_id = projection_id_;
    std::memcpy(request.schedule_sha256, schedule_digest_.data(), schedule_digest_.size());
    request.tx = {buffers_[0].handle, buffers_[0].generation};
    request.rx = {buffers_[1].handle, buffers_[1].generation};
    request.aggregate = {buffers_[2].handle, buffers_[2].generation};
    const auto sent = request;
    checked_ioctl(fd_, ASR_STAGING_SUBMIT_FIXED, &request, "submit fixed staging job");
    token_ = request.token;
    if (!token_ || std::memcmp(&sent, &request, offsetof(asr_staging_submit, token)) != 0) {
        cleanup();
        throw std::system_error(EPROTO, std::generic_category(), "invalid fixed submit reply");
    }
    return token_;
}

void LinuxStagedJob::discard_fixed()
{
    if (!token_)
        return;
    auto request = make_request<asr_staging_discard>();
    request.token = token_;
    checked_ioctl(fd_, ASR_STAGING_DISCARD_FIXED, &request, "discard fixed staging job");
    token_ = 0;
}

void LinuxStagedJob::cleanup() noexcept
{
    if (fd_ < 0)
        return;
    if (mapping_bytes_)
        munmap(mapping_, mapping_bytes_);
    if (token_) {
        auto request = make_request<asr_staging_discard>();
        request.token = token_;
        ioctl(fd_, ASR_STAGING_DISCARD_FIXED, &request);
        token_ = 0;
    }
    for (std::size_t index = 3; index > 0; --index) {
        const auto &buffer = buffers_[index - 1];
        if (buffer.handle && buffer.generation) {
            auto request = make_request<asr_staging_release>();
            request.handle = buffer.handle;
            request.generation = buffer.generation;
            ioctl(fd_, ASR_STAGING_RELEASE, &request);
        }
    }
    close(fd_);
    fd_ = -1;
}

} // namespace hal
} // namespace asr
