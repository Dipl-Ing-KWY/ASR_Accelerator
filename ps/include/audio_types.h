#ifndef ASR_ACCELERATOR_PS_INCLUDE_AUDIO_TYPES_H_
#define ASR_ACCELERATOR_PS_INCLUDE_AUDIO_TYPES_H_

#include <cstddef>
#include <cstdint>
#include <functional>
#include <utility>
#include <vector>

namespace asr {
namespace audio {

enum class AudioStatus {
  kOk,
  kEmpty,
  kFull,
  kInvalidArgument,
  kInvalidState,
  kDiscontinuity,
  kStale,
  kClosed,
  kNoMemory,
  kUnsupported,
  kIoError,
  kTimeout
};

// Semantic metadata for one complete audio period. This is not a serialized
// ABI record; producers and consumers must not memcpy the struct itself.
struct PeriodMetadata {
  std::uint64_t epoch;
  std::uint64_t sequence;
  std::uint64_t first_sample_index;
  std::uint32_t sample_count;
  std::uint32_t sample_rate_hz;
  std::uint32_t flags;
  std::uint8_t valid_bits;
};

struct OwnedPcm {
  PeriodMetadata metadata;
  std::vector<std::uint8_t> bytes;
};

struct WaveBlock {
  std::uint64_t epoch;
  std::uint64_t first_model_sample_index;
  std::uint32_t sample_rate_hz;
  std::vector<float> samples;
};

struct EndOfInput {
  std::uint64_t epoch;
  std::uint64_t total_source_samples;
  std::uint64_t total_output_samples;
};

struct ResetRequest {
  std::uint64_t old_epoch;
  std::uint64_t request_id;
  std::uint32_t reason;
  std::uint32_t auxiliary_reasons;
  bool abort;
};

struct ResetAck {
  std::uint64_t old_epoch;
  std::uint64_t request_id;
  std::uint64_t stream_generation;
  bool success;
};

enum class EventKind { kData, kEof, kReset, kAbort };

// Move-only ownership of a period buffer. The release callback is invoked at
// most once, including when construction or downstream processing fails. The
// provider contract requires that callback to be non-throwing.
class PeriodLease {
 public:
  PeriodLease() noexcept;
  PeriodLease(PeriodMetadata metadata, const std::uint8_t* data,
              std::size_t bytes, std::function<void()> release);
  ~PeriodLease() noexcept;

  PeriodLease(PeriodLease&& other) noexcept;
  PeriodLease& operator=(PeriodLease&& other) noexcept;

  PeriodLease(const PeriodLease&) = delete;
  PeriodLease& operator=(const PeriodLease&) = delete;

  const PeriodMetadata& metadata() const noexcept { return metadata_; }
  const std::uint8_t* data() const noexcept { return data_; }
  std::size_t bytes() const noexcept { return size_bytes_; }
  bool valid() const noexcept;
  void Release() noexcept;

 private:
  void ResetMovedFrom() noexcept;

  PeriodMetadata metadata_;
  const std::uint8_t* data_;
  std::size_t size_bytes_;
  std::function<void()> release_;
  bool active_;
};

}  // namespace audio
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_INCLUDE_AUDIO_TYPES_H_
