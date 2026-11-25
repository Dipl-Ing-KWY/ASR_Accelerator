#ifndef ASR_ACCELERATOR_PS_APP_AUDIO_AUDIO_FRONTEND_H_
#define ASR_ACCELERATOR_PS_APP_AUDIO_AUDIO_FRONTEND_H_

#include "audio_epoch_coordinator.h"
#include "period_ingest.h"
#include "stream_resampler.h"
#include "wave_queue.h"

#include <chrono>
#include <cstddef>
#include <cstdint>

namespace asr {
namespace audio {

struct AudioFrontendConfig {
  std::uint32_t capture_sample_rate_hz;
  std::uint8_t valid_bits;
  ResamplerProfile resampler;
  std::uint32_t model_sample_rate_hz;
  std::size_t samples_per_block;
};

// status reports the requested operation; recovery_status reports coordinator /
// queue reset publication when a processing failure initiated recovery.
struct AudioFrontendUpdate {
  AudioStatus status;
  AudioStatus recovery_status;
  std::uint32_t actions;
};

// Serialized Audio Worker helper. It owns no DMA lease after ProcessPeriod
// returns, never computes Fbank, and never starts capture itself. The caller
// supplies a fresh failure_request (including its externally owned request_id)
// for each period/EOF operation; it is used only if this operation fails.
class AudioFrontend {
 public:
  AudioFrontend(PeriodIngest* ingest, StreamResampler* resampler,
                WaveQueue* queue, AudioEpochCoordinator* coordinator,
                const AudioFrontendConfig& config) noexcept;

  AudioFrontendUpdate BindInitial(std::uint64_t epoch,
                                  std::uint64_t generation);
  AudioFrontendUpdate BindReserved(std::uint64_t epoch,
                                   std::uint64_t generation);
  EpochUpdate OnStreamReady(std::uint64_t epoch, std::uint64_t generation,
                            bool success);
  EpochUpdate OnResetAck(const ResetAck& ack);
  EpochUpdate OnDmaStopped(std::uint64_t old_epoch);

  AudioFrontendUpdate ProcessPeriod(PeriodLease lease,
                                   const ResetRequest& failure_request);
  AudioFrontendUpdate ProcessPeriodUntil(
      PeriodLease lease, const ResetRequest& failure_request,
      std::chrono::steady_clock::time_point deadline);
  AudioFrontendUpdate FinishEof(const ResetRequest& failure_request);
  AudioFrontendUpdate FinishEofUntil(
      const ResetRequest& failure_request,
      std::chrono::steady_clock::time_point deadline);
  AudioFrontendUpdate BeginReset(const ResetRequest& request);

 private:
  AudioFrontendUpdate ProcessPeriodImpl(
      PeriodLease lease, const ResetRequest& failure_request, bool wait,
      std::chrono::steady_clock::time_point deadline);
  AudioFrontendUpdate FinishEofImpl(
      const ResetRequest& failure_request, bool wait,
      std::chrono::steady_clock::time_point deadline);
  AudioFrontendUpdate PublishSamples(
      const float* samples, std::size_t count, std::uint64_t first_index,
      const ResetRequest& failure_request, bool wait,
      std::chrono::steady_clock::time_point deadline,
      bool eof_tail);
  AudioFrontendUpdate FailAndReset(AudioStatus cause,
                                   const ResetRequest& request);
  AudioFrontendUpdate Update(AudioStatus status,
                             AudioStatus recovery_status = AudioStatus::kOk,
                             std::uint32_t actions = kNoAction) const noexcept;
  AudioStatus ValidateConfig() const noexcept;

  PeriodIngest* ingest_;
  StreamResampler* resampler_;
  WaveQueue* queue_;
  AudioEpochCoordinator* coordinator_;
  AudioFrontendConfig config_;
  bool eof_completed_;
};

}  // namespace audio
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_APP_AUDIO_AUDIO_FRONTEND_H_
