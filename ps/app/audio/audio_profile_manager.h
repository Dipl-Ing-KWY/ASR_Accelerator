#ifndef ASR_ACCELERATOR_PS_APP_AUDIO_AUDIO_PROFILE_MANAGER_H_
#define ASR_ACCELERATOR_PS_APP_AUDIO_AUDIO_PROFILE_MANAGER_H_

#include "audio_types.h"

#include <string>

namespace asr {
namespace audio {

struct AudioBoardProfile {
  std::uint32_t profile_id = 0;
  std::uint32_t sample_rate_hz = 0;
  std::uint32_t period_samples = 0;
  std::uint8_t valid_bits = 0;
  std::string board_revision;
  std::string evidence_id;
  bool synthetic = false;
};

// The adapter owns the hardware endpoints and bounds its own calls using the
// control-operation deadlines. Start succeeds after RUNNING for the same epoch.
class AudioHardwareAdapter {
 public:
  virtual ~AudioHardwareAdapter() = default;
  virtual AudioStatus StopAndIsolate() = 0;
  virtual AudioStatus ConfigureCodec(const AudioBoardProfile& profile) = 0;
  virtual AudioStatus VerifyCodec(const AudioBoardProfile& profile) = 0;
  virtual AudioStatus ConfigurePl(const AudioBoardProfile& profile,
                                  std::uint64_t epoch) = 0;
  virtual AudioStatus PreparePeriods(std::uint64_t epoch) = 0;
  virtual AudioStatus StartAndWaitRunning(std::uint64_t epoch) = 0;
};

// Used by one control thread. This object serializes configuration and stream
// start/stop with the adapter's actual isolation and readiness evidence.
class AudioProfileManager {
 public:
  enum class State { kStopped, kConfigured, kRunning, kFault };

  explicit AudioProfileManager(AudioHardwareAdapter& adapter) : adapter_(adapter) {}
  AudioProfileManager(const AudioProfileManager&) = delete;
  AudioProfileManager& operator=(const AudioProfileManager&) = delete;

  AudioStatus Configure(const AudioBoardProfile& profile, std::uint64_t epoch);
  AudioStatus Start();
  AudioStatus Stop();
  State state() const noexcept { return state_; }

 private:
  AudioStatus RollBack(AudioStatus cause);
  AudioHardwareAdapter& adapter_;
  State state_ = State::kStopped;
  std::uint64_t epoch_ = 0;
  bool isolation_confirmed_ = false;
};

}  // namespace audio
}  // namespace asr

#endif
