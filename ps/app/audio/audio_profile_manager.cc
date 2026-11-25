#include "audio_profile_manager.h"

namespace asr {
namespace audio {

AudioStatus AudioProfileManager::Configure(const AudioBoardProfile& profile,
                                            std::uint64_t epoch) {
  if (state_ != State::kStopped && state_ != State::kFault)
    return AudioStatus::kInvalidState;
  if (!profile.sample_rate_hz || !profile.period_samples ||
      !profile.valid_bits || profile.valid_bits > 32 ||
      (!profile.synthetic && (profile.board_revision.empty() || profile.evidence_id.empty())))
    return AudioStatus::kInvalidArgument;

  AudioStatus status = adapter_.StopAndIsolate();
  isolation_confirmed_ = false;
  if (status != AudioStatus::kOk) {
    state_ = State::kFault;
    return status;
  }
  status = adapter_.ConfigureCodec(profile);
  if (status != AudioStatus::kOk) return RollBack(status);
  status = adapter_.VerifyCodec(profile);
  if (status != AudioStatus::kOk) return RollBack(status);
  status = adapter_.ConfigurePl(profile, epoch);
  if (status != AudioStatus::kOk) return RollBack(status);

  epoch_ = epoch;
  state_ = State::kConfigured;
  return AudioStatus::kOk;
}

AudioStatus AudioProfileManager::Start() {
  if (state_ != State::kConfigured) return AudioStatus::kInvalidState;
  AudioStatus status = adapter_.PreparePeriods(epoch_);
  if (status != AudioStatus::kOk) return RollBack(status);
  status = adapter_.StartAndWaitRunning(epoch_);
  if (status != AudioStatus::kOk) return RollBack(status);
  state_ = State::kRunning;
  return AudioStatus::kOk;
}

AudioStatus AudioProfileManager::Stop() {
  if (state_ == State::kStopped && isolation_confirmed_) return AudioStatus::kOk;
  AudioStatus status = adapter_.StopAndIsolate();
  isolation_confirmed_ = status == AudioStatus::kOk;
  state_ = status == AudioStatus::kOk ? State::kStopped : State::kFault;
  return status;
}

AudioStatus AudioProfileManager::RollBack(AudioStatus cause) {
  state_ = State::kFault;
  adapter_.StopAndIsolate();
  return cause;
}

}  // namespace audio
}  // namespace asr
