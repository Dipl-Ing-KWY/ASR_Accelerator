#ifndef ASR_ACCELERATOR_PS_APP_AUDIO_EPOCH_COORDINATOR_H_
#define ASR_ACCELERATOR_PS_APP_AUDIO_EPOCH_COORDINATOR_H_

#include "audio_types.h"

#include <cstdint>

namespace asr {
namespace audio {

enum class EpochState {
  kStopped,
  kAwaitReady,
  kRunning,
  kDraining,
  kResetting,
  kAwaitEpoch
};

enum AudioAction : std::uint32_t {
  kNoAction = 0,
  kStopCapture = 1,
  kResetStream = 2,
  kReserveEpoch = 4,
  kCreateStream = 8,
  kStartCapture = 16
};

struct EpochUpdate {
  AudioStatus status;
  std::uint32_t actions;
};

// Audio Worker serializes all calls. Methods only update local state; returned
// actions are executed outside this object and completed through callbacks.
class AudioEpochCoordinator {
 public:
  AudioEpochCoordinator() noexcept;

  EpochUpdate BindInitial(std::uint64_t epoch, std::uint64_t generation);
  EpochUpdate OnStreamReady(std::uint64_t epoch, std::uint64_t generation,
                            bool success);
  EpochUpdate BeginReset(const ResetRequest& request);
  EpochUpdate OnResetAck(const ResetAck& ack);
  EpochUpdate OnDmaStopped(std::uint64_t old_epoch);
  EpochUpdate BindReserved(std::uint64_t epoch, std::uint64_t generation);
  EpochUpdate BeginEof();
  EpochUpdate CompleteEof();

  EpochState state() const noexcept { return state_; }
  std::uint64_t epoch() const noexcept { return epoch_; }
  std::uint64_t generation() const noexcept { return generation_; }

 private:
  EpochUpdate MaybeReserveEpoch() noexcept;

  EpochState state_;
  std::uint64_t epoch_;
  std::uint64_t generation_;
  std::uint64_t reset_old_epoch_;
  std::uint64_t reset_request_id_;
  std::uint32_t reset_reason_;
  std::uint32_t reset_auxiliary_reasons_;
  bool reset_abort_;
  bool reset_ack_seen_;
  bool dma_stopped_seen_;
  bool reserve_requested_;
  bool eof_completed_;
  bool ever_bound_;
};

}  // namespace audio
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_APP_AUDIO_EPOCH_COORDINATOR_H_
