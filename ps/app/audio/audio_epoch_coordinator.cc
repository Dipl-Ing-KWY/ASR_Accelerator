#include "audio_epoch_coordinator.h"

namespace asr {
namespace audio {

namespace {

EpochUpdate MakeUpdate(AudioStatus status,
                       std::uint32_t actions = kNoAction) noexcept {
  EpochUpdate update = {status, actions};
  return update;
}

}  // namespace

AudioEpochCoordinator::AudioEpochCoordinator() noexcept
    : state_(EpochState::kStopped),
      epoch_(0),
      generation_(0),
      reset_old_epoch_(0),
      reset_request_id_(0),
      reset_reason_(0),
      reset_auxiliary_reasons_(0),
      reset_abort_(false),
      reset_ack_seen_(false),
      dma_stopped_seen_(false),
      reserve_requested_(false),
      eof_completed_(false),
      ever_bound_(false) {}

EpochUpdate AudioEpochCoordinator::BindInitial(std::uint64_t epoch,
                                                std::uint64_t generation) {
  if (state_ != EpochState::kStopped) {
    return MakeUpdate(AudioStatus::kInvalidState);
  }
  if (ever_bound_ && (epoch <= epoch_ || generation <= generation_)) {
    return MakeUpdate(AudioStatus::kStale);
  }

  epoch_ = epoch;
  generation_ = generation;
  state_ = EpochState::kAwaitReady;
  eof_completed_ = false;
  ever_bound_ = true;
  return MakeUpdate(AudioStatus::kOk, kCreateStream);
}

EpochUpdate AudioEpochCoordinator::OnStreamReady(std::uint64_t epoch,
                                                  std::uint64_t generation,
                                                  bool success) {
  if (epoch != epoch_ || generation != generation_) {
    return MakeUpdate(AudioStatus::kStale);
  }
  if (state_ != EpochState::kAwaitReady) {
    return MakeUpdate(AudioStatus::kInvalidState);
  }

  if (!success) {
    state_ = EpochState::kStopped;
    return MakeUpdate(AudioStatus::kIoError, kStopCapture);
  }

  state_ = EpochState::kRunning;
  return MakeUpdate(AudioStatus::kOk, kStartCapture);
}

EpochUpdate AudioEpochCoordinator::BeginReset(const ResetRequest& request) {
  if (state_ == EpochState::kResetting || state_ == EpochState::kAwaitEpoch) {
    if (request.old_epoch != reset_old_epoch_) {
      return MakeUpdate(AudioStatus::kStale);
    }
    // The first reset owns request identity and primary reason. Later causes
    // are retained as auxiliary bits; abort is an escalation and is sticky.
    reset_auxiliary_reasons_ |= request.auxiliary_reasons | request.reason;
    reset_abort_ = reset_abort_ || request.abort;
    return MakeUpdate(AudioStatus::kOk);
  }

  if (state_ != EpochState::kRunning && state_ != EpochState::kDraining &&
      state_ != EpochState::kAwaitReady) {
    return MakeUpdate(AudioStatus::kInvalidState);
  }
  if (request.old_epoch != epoch_) {
    return MakeUpdate(AudioStatus::kStale);
  }

  reset_old_epoch_ = request.old_epoch;
  reset_request_id_ = request.request_id;
  reset_reason_ = request.reason;
  reset_auxiliary_reasons_ = request.auxiliary_reasons;
  reset_abort_ = request.abort;
  reset_ack_seen_ = false;
  dma_stopped_seen_ = false;
  reserve_requested_ = false;
  eof_completed_ = false;
  state_ = EpochState::kResetting;
  return MakeUpdate(AudioStatus::kOk,
                    kStopCapture | kResetStream);
}

EpochUpdate AudioEpochCoordinator::OnResetAck(const ResetAck& ack) {
  if (state_ != EpochState::kResetting &&
      state_ != EpochState::kAwaitEpoch) {
    return MakeUpdate(AudioStatus::kStale);
  }
  if (ack.old_epoch != reset_old_epoch_ ||
      ack.request_id != reset_request_id_ ||
      ack.stream_generation != generation_) {
    return MakeUpdate(AudioStatus::kStale);
  }
  if (!ack.success) {
    return MakeUpdate(AudioStatus::kIoError);
  }

  reset_ack_seen_ = true;
  return MaybeReserveEpoch();
}

EpochUpdate AudioEpochCoordinator::OnDmaStopped(std::uint64_t old_epoch) {
  if (state_ != EpochState::kResetting &&
      state_ != EpochState::kAwaitEpoch) {
    return MakeUpdate(AudioStatus::kStale);
  }
  if (old_epoch != reset_old_epoch_) {
    return MakeUpdate(AudioStatus::kStale);
  }

  dma_stopped_seen_ = true;
  return MaybeReserveEpoch();
}

EpochUpdate AudioEpochCoordinator::MaybeReserveEpoch() noexcept {
  if (!reset_ack_seen_ || !dma_stopped_seen_ || reserve_requested_) {
    return MakeUpdate(AudioStatus::kOk);
  }

  state_ = EpochState::kAwaitEpoch;
  reserve_requested_ = true;
  return MakeUpdate(AudioStatus::kOk, kReserveEpoch);
}

EpochUpdate AudioEpochCoordinator::BindReserved(std::uint64_t epoch,
                                                 std::uint64_t generation) {
  if (state_ != EpochState::kAwaitEpoch || !reserve_requested_) {
    return MakeUpdate(AudioStatus::kInvalidState);
  }
  if (epoch <= reset_old_epoch_ || epoch <= epoch_ ||
      generation <= generation_) {
    return MakeUpdate(AudioStatus::kStale);
  }

  epoch_ = epoch;
  generation_ = generation;
  state_ = EpochState::kAwaitReady;
  reset_old_epoch_ = 0;
  reset_request_id_ = 0;
  reset_reason_ = 0;
  reset_auxiliary_reasons_ = 0;
  reset_abort_ = false;
  reset_ack_seen_ = false;
  dma_stopped_seen_ = false;
  reserve_requested_ = false;
  eof_completed_ = false;
  return MakeUpdate(AudioStatus::kOk, kCreateStream);
}

EpochUpdate AudioEpochCoordinator::BeginEof() {
  if (state_ == EpochState::kDraining) {
    return MakeUpdate(AudioStatus::kOk);
  }
  if (state_ != EpochState::kRunning) {
    return MakeUpdate(AudioStatus::kInvalidState);
  }

  state_ = EpochState::kDraining;
  return MakeUpdate(AudioStatus::kOk);
}

EpochUpdate AudioEpochCoordinator::CompleteEof() {
  if (state_ == EpochState::kStopped && eof_completed_) {
    return MakeUpdate(AudioStatus::kOk);
  }
  if (state_ != EpochState::kDraining) {
    return MakeUpdate(AudioStatus::kInvalidState);
  }

  state_ = EpochState::kStopped;
  eof_completed_ = true;
  return MakeUpdate(AudioStatus::kOk);
}

}  // namespace audio
}  // namespace asr
