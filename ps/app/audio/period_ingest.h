#ifndef ASR_ACCELERATOR_PS_APP_AUDIO_PERIOD_INGEST_H_
#define ASR_ACCELERATOR_PS_APP_AUDIO_PERIOD_INGEST_H_

#include "audio_types.h"

namespace asr {
namespace audio {

// Validates period identity and copies DMA-owned bytes into software-owned
// memory. A failed Consume invalidates this instance until Configure succeeds.
class PeriodIngest {
 public:
  PeriodIngest() noexcept;

  AudioStatus Configure(std::uint64_t epoch, std::uint32_t sample_rate_hz,
                        std::uint8_t valid_bits) noexcept;

  // Takes ownership of the lease. On success, bytes are copied before the
  // lease is released; on every return path the lease is released exactly once.
  // `output` is unchanged on failure.
  AudioStatus Consume(PeriodLease lease, OwnedPcm* output) noexcept;

  void Invalidate() noexcept;
  std::uint64_t source_samples() const noexcept;

 private:
  AudioStatus Reject(PeriodLease* lease, AudioStatus status) noexcept;

  std::uint64_t epoch_;
  std::uint64_t expected_sequence_;
  std::uint64_t expected_source_index_;
  std::uint32_t sample_rate_hz_;
  std::uint8_t valid_bits_;
  bool configured_;
  bool valid_;
};

}  // namespace audio
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_APP_AUDIO_PERIOD_INGEST_H_
