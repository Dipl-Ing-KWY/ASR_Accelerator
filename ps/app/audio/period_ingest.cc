#include "period_ingest.h"

#include <cstring>
#include <limits>
#include <new>
#include <stdexcept>
#include <utility>

namespace asr {
namespace audio {

PeriodLease::PeriodLease() noexcept
    : metadata_(), data_(nullptr), size_bytes_(0), release_(), active_(false) {}

PeriodLease::PeriodLease(PeriodMetadata metadata,
                         const std::uint8_t* data,
                         std::size_t bytes,
                         std::function<void()> release)
    : metadata_(metadata),
      data_(data),
      size_bytes_(bytes),
      release_(std::move(release)),
      active_(true) {}

PeriodLease::~PeriodLease() noexcept { Release(); }

PeriodLease::PeriodLease(PeriodLease&& other) noexcept
    : metadata_(other.metadata_),
      data_(other.data_),
      size_bytes_(other.size_bytes_),
      release_(std::move(other.release_)),
      active_(other.active_) {
  other.ResetMovedFrom();
}

PeriodLease& PeriodLease::operator=(PeriodLease&& other) noexcept {
  if (this != &other) {
    Release();
    metadata_ = other.metadata_;
    data_ = other.data_;
    size_bytes_ = other.size_bytes_;
    release_ = std::move(other.release_);
    active_ = other.active_;
    other.ResetMovedFrom();
  }
  return *this;
}

bool PeriodLease::valid() const noexcept {
  return active_ && data_ != nullptr && static_cast<bool>(release_);
}

void PeriodLease::Release() noexcept {
  if (!active_) {
    return;
  }

  active_ = false;
  data_ = nullptr;
  size_bytes_ = 0;

  // Moving the callback out also drops any provider capture as soon as it has
  // run. A throwing callback violates the provider contract and terminates,
  // as required by this noexcept ownership boundary.
  std::function<void()> callback(std::move(release_));
  release_ = std::function<void()>();
  if (callback) {
    callback();
  }
}

void PeriodLease::ResetMovedFrom() noexcept {
  metadata_ = PeriodMetadata();
  data_ = nullptr;
  size_bytes_ = 0;
  release_ = std::function<void()>();
  active_ = false;
}

PeriodIngest::PeriodIngest() noexcept
    : epoch_(0),
      expected_sequence_(0),
      expected_source_index_(0),
      sample_rate_hz_(0),
      valid_bits_(0),
      configured_(false),
      valid_(false) {}

AudioStatus PeriodIngest::Configure(std::uint64_t epoch,
                                    std::uint32_t sample_rate_hz,
                                    std::uint8_t valid_bits) noexcept {
  configured_ = false;
  valid_ = false;
  epoch_ = 0;
  expected_sequence_ = 0;
  expected_source_index_ = 0;
  sample_rate_hz_ = 0;
  valid_bits_ = 0;

  if (sample_rate_hz == 0 || valid_bits == 0 || valid_bits > 32) {
    return AudioStatus::kInvalidArgument;
  }

  epoch_ = epoch;
  sample_rate_hz_ = sample_rate_hz;
  valid_bits_ = valid_bits;
  configured_ = true;
  valid_ = true;
  return AudioStatus::kOk;
}

void PeriodIngest::Invalidate() noexcept { valid_ = false; }

std::uint64_t PeriodIngest::source_samples() const noexcept {
  return expected_source_index_;
}

AudioStatus PeriodIngest::Reject(PeriodLease* lease,
                                 AudioStatus status) noexcept {
  valid_ = false;
  if (lease != nullptr) {
    lease->Release();
  }
  return status;
}

AudioStatus PeriodIngest::Consume(PeriodLease lease,
                                  OwnedPcm* output) noexcept {
  if (!configured_) {
    return Reject(&lease, AudioStatus::kInvalidState);
  }
  if (!valid_) {
    return Reject(&lease, AudioStatus::kInvalidState);
  }
  if (output == nullptr) {
    return Reject(&lease, AudioStatus::kInvalidArgument);
  }
  if (!lease.valid()) {
    return Reject(&lease, AudioStatus::kInvalidArgument);
  }

  const PeriodMetadata metadata = lease.metadata();
  if (metadata.sample_count == 0 || metadata.flags != 0 ||
      metadata.epoch != epoch_ || metadata.sample_rate_hz != sample_rate_hz_ ||
      metadata.valid_bits != valid_bits_ ||
      metadata.sequence != expected_sequence_ ||
      metadata.first_sample_index != expected_source_index_) {
    return Reject(&lease, AudioStatus::kDiscontinuity);
  }

  const std::size_t sample_count =
      static_cast<std::size_t>(metadata.sample_count);
  if (sample_count > (std::numeric_limits<std::size_t>::max)() / 4U) {
    return Reject(&lease, AudioStatus::kDiscontinuity);
  }
  const std::size_t expected_bytes = sample_count * 4U;
  if (lease.bytes() != expected_bytes ||
      lease.data() == nullptr) {
    return Reject(&lease, AudioStatus::kDiscontinuity);
  }

  // u64 identity counters never wrap. Reject the terminal sequence so a later
  // period cannot become indistinguishable from a wrapped old period.
  const std::uint64_t max_u64 =
      (std::numeric_limits<std::uint64_t>::max)();
  if (metadata.sequence == max_u64 ||
      static_cast<std::uint64_t>(metadata.sample_count) >
          max_u64 - metadata.first_sample_index) {
    return Reject(&lease, AudioStatus::kDiscontinuity);
  }

  OwnedPcm staged;
  staged.metadata = metadata;
  try {
    staged.bytes.resize(expected_bytes);
  } catch (const std::bad_alloc&) {
    return Reject(&lease, AudioStatus::kNoMemory);
  } catch (const std::length_error&) {
    return Reject(&lease, AudioStatus::kNoMemory);
  }

  std::memcpy(staged.bytes.data(), lease.data(), expected_bytes);
  lease.Release();

  // These commits cannot throw, so callers see either the prior output or the
  // complete new period and the stream counters advance exactly once.
  output->bytes.swap(staged.bytes);
  output->metadata = metadata;
  expected_sequence_ = metadata.sequence + 1U;
  expected_source_index_ =
      metadata.first_sample_index + metadata.sample_count;
  return AudioStatus::kOk;
}

}  // namespace audio
}  // namespace asr
