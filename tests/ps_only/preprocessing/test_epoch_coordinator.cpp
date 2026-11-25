#include "audio_test_support.h"

#include "audio_epoch_coordinator.h"

#include <cstdint>
#include <iostream>

namespace {
using namespace asr::audio;
const char* const kTest = "M2.S05 EpochCoordinator";

ResetRequest Reset(std::uint64_t epoch, std::uint64_t id,
                   std::uint32_t reason = 1) {
  ResetRequest request = {};
  request.old_epoch = epoch;
  request.request_id = id;
  request.reason = reason;
  return request;
}

void CheckUpdate(const EpochUpdate& update, AudioStatus status,
                 std::uint32_t actions, const char* message) {
  audio_test::CheckStatus(update.status, status, kTest, message);
  audio_test::Check(update.actions == actions, kTest, message);
}

void CheckNotOkUpdate(const EpochUpdate& update, std::uint32_t actions,
                      const char* message) {
  audio_test::Check(update.status != AudioStatus::kOk, kTest, message);
  audio_test::Check(update.actions == actions, kTest, message);
}

void CheckResetOrder(bool ack_first) {
  AudioEpochCoordinator coordinator;
  CheckUpdate(coordinator.BindInitial(10, 20), AudioStatus::kOk,
              kCreateStream, "initial bind did not request stream creation");
  audio_test::Check(coordinator.state() == EpochState::kAwaitReady,
                    kTest, "initial bind did not gate in AwaitReady");
  CheckUpdate(coordinator.OnStreamReady(9, 20, true), AudioStatus::kStale,
              kNoAction, "stale READY accepted");
  CheckUpdate(coordinator.OnStreamReady(10, 19, true), AudioStatus::kStale,
              kNoAction, "old generation READY accepted");
  CheckUpdate(coordinator.OnStreamReady(10, 20, true), AudioStatus::kOk,
              kStartCapture, "matching READY did not start capture once");
  audio_test::Check(coordinator.state() == EpochState::kRunning,
                    kTest, "READY did not enter Running");
  CheckNotOkUpdate(coordinator.OnStreamReady(10, 20, true), kNoAction,
                   "duplicate READY caused a second start");

  CheckUpdate(coordinator.BeginReset(Reset(10, 80, 0x4)), AudioStatus::kOk,
              kStopCapture | kResetStream,
              "reset did not stop capture and invalidate stream");
  audio_test::Check(coordinator.state() == EpochState::kResetting,
                    kTest, "reset did not enter Resetting");
  ResetRequest duplicate = Reset(10, 81, 0x8);
  duplicate.auxiliary_reasons = 0x20;
  CheckUpdate(coordinator.BeginReset(duplicate), AudioStatus::kOk,
              kNoAction, "duplicate reset repeated side effects");
  CheckUpdate(coordinator.OnDmaStopped(9), AudioStatus::kStale,
              kNoAction, "wrong epoch DMA-stop event accepted");

  const ResetAck good_ack = {10, 80, 20, true};
  const ResetAck wrong_request = {10, 81, 20, true};
  const ResetAck wrong_generation = {10, 80, 19, true};
  const ResetAck failed_ack = {10, 80, 20, false};
  CheckUpdate(coordinator.OnResetAck(wrong_request), AudioStatus::kStale,
              kNoAction, "wrong request ACK accepted");
  CheckUpdate(coordinator.OnResetAck(wrong_generation), AudioStatus::kStale,
              kNoAction, "wrong generation ACK accepted");
  CheckNotOkUpdate(coordinator.OnResetAck(failed_ack), kNoAction,
                   "failed matching ACK advanced recovery");
  if (ack_first) {
    CheckUpdate(coordinator.OnResetAck(good_ack), AudioStatus::kOk,
                kNoAction, "first valid recovery event requested epoch early");
    audio_test::Check(coordinator.state() == EpochState::kResetting,
                      kTest, "ACK alone opened new epoch");
    CheckUpdate(coordinator.OnDmaStopped(10), AudioStatus::kOk,
                kReserveEpoch, "DMA stop after ACK did not reserve epoch");
  } else {
    CheckUpdate(coordinator.OnDmaStopped(10), AudioStatus::kOk,
                kNoAction, "DMA stop alone requested new epoch early");
    audio_test::Check(coordinator.state() == EpochState::kResetting,
                      kTest, "DMA stop alone opened new epoch");
    CheckUpdate(coordinator.OnResetAck(good_ack), AudioStatus::kOk,
                kReserveEpoch, "ACK after DMA stop did not reserve epoch");
  }
  audio_test::Check(coordinator.state() == EpochState::kAwaitEpoch,
                    kTest, "both old-stream barriers did not enter AwaitEpoch");
  CheckUpdate(coordinator.OnDmaStopped(10), AudioStatus::kOk,
              kNoAction, "duplicate DMA stop requested a second epoch");
  CheckUpdate(coordinator.OnResetAck(good_ack), AudioStatus::kOk,
              kNoAction, "duplicate ACK requested a second epoch");
  CheckUpdate(coordinator.BindReserved(10, 21), AudioStatus::kStale,
              kNoAction, "same epoch reservation accepted");
  CheckUpdate(coordinator.BindReserved(11, 20), AudioStatus::kStale,
              kNoAction, "same stream generation reservation accepted");
  CheckUpdate(coordinator.BindReserved(11, 21), AudioStatus::kOk,
              kCreateStream, "strictly newer epoch did not create stream");
  audio_test::Check(coordinator.state() == EpochState::kAwaitReady &&
                        coordinator.epoch() == 11 && coordinator.generation() == 21,
                    kTest, "reserved identity not bound before READY");
  CheckUpdate(coordinator.OnStreamReady(11, 21, true), AudioStatus::kOk,
              kStartCapture, "new capture started before/without READY");

  CheckUpdate(coordinator.BeginEof(), AudioStatus::kOk, kNoAction,
              "normal EOF did not begin drain");
  audio_test::Check(coordinator.state() == EpochState::kDraining,
                    kTest, "EOF did not enter Draining");
  CheckUpdate(coordinator.BeginEof(), AudioStatus::kOk, kNoAction,
              "repeated EOF was not idempotent");
  CheckUpdate(coordinator.CompleteEof(), AudioStatus::kOk, kNoAction,
              "completed EOF failed");
  audio_test::Check(coordinator.state() == EpochState::kStopped,
                    kTest, "completed EOF did not stop epoch");
}

void CheckFailedReadyCannotReuseIdentity() {
  AudioEpochCoordinator coordinator;
  CheckUpdate(coordinator.BindInitial(30, 40), AudioStatus::kOk, kCreateStream,
              "failed-READY bind failed");
  CheckNotOkUpdate(coordinator.OnStreamReady(30, 40, false), kStopCapture,
                   "failed READY did not stop capture");
  audio_test::Check(coordinator.state() == EpochState::kStopped,
                    kTest, "failed READY did not return to Stopped");
  CheckNotOkUpdate(coordinator.OnStreamReady(30, 40, true), kNoAction,
                   "late successful READY restarted failed identity");
  CheckUpdate(coordinator.BindInitial(30, 40), AudioStatus::kStale,
              kNoAction, "failed READY identity was reused");
  CheckUpdate(coordinator.BindInitial(31, 41), AudioStatus::kOk, kCreateStream,
              "strictly newer identity could not retry");
  CheckUpdate(coordinator.OnStreamReady(31, 41, true), AudioStatus::kOk,
              kStartCapture, "retry READY did not start capture");
}

void CheckResetWinsOverEof() {
  AudioEpochCoordinator coordinator;
  CheckUpdate(coordinator.BindInitial(50, 60), AudioStatus::kOk, kCreateStream,
              "reset/EOF bind failed");
  CheckUpdate(coordinator.OnStreamReady(50, 60, true), AudioStatus::kOk,
              kStartCapture, "reset/EOF ready failed");
  CheckUpdate(coordinator.BeginEof(), AudioStatus::kOk, kNoAction,
              "reset/EOF drain did not begin");
  CheckUpdate(coordinator.BeginReset(Reset(50, 100)), AudioStatus::kOk,
              kStopCapture | kResetStream,
              "reset during drain did not supersede EOF");
  CheckUpdate(coordinator.CompleteEof(), AudioStatus::kInvalidState,
              kNoAction, "late EOF completion escaped reset");
}
}  // namespace

int main() {
  CheckResetOrder(true);
  CheckResetOrder(false);
  CheckFailedReadyCannotReuseIdentity();
  CheckResetWinsOverEof();
  std::cout << "PASS M2.S05: ACK/stop both orders, stale identity rejection, "
               "READY gate/retry, duplicate reset, EOF/reset priority\n";
  return 0;
}
