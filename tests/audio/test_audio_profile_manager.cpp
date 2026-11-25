#include "audio_profile_manager.h"

#include <cstdlib>
#include <iostream>
#include <vector>

namespace {
using asr::audio::AudioBoardProfile;
using asr::audio::AudioHardwareAdapter;
using asr::audio::AudioProfileManager;
using asr::audio::AudioStatus;

enum class Step { kIsolate, kCodec, kVerify, kPl, kPeriods, kRunning };

void Check(bool ok, const char* message) {
  if (!ok) {
    std::cerr << message << '\n';
    std::exit(1);
  }
}

class Adapter : public AudioHardwareAdapter {
 public:
  AudioStatus StopAndIsolate() override { return Record(Step::kIsolate); }
  AudioStatus ConfigureCodec(const AudioBoardProfile&) override {
    return Record(Step::kCodec);
  }
  AudioStatus VerifyCodec(const AudioBoardProfile&) override {
    return Record(Step::kVerify);
  }
  AudioStatus ConfigurePl(const AudioBoardProfile&, std::uint64_t epoch) override {
    epochs.push_back(epoch);
    return Record(Step::kPl);
  }
  AudioStatus PreparePeriods(std::uint64_t epoch) override {
    epochs.push_back(epoch);
    return Record(Step::kPeriods);
  }
  AudioStatus StartAndWaitRunning(std::uint64_t epoch) override {
    epochs.push_back(epoch);
    return Record(Step::kRunning);
  }

  std::vector<Step> calls;
  std::vector<std::uint64_t> epochs;
  std::size_t fail_at = 0;

 private:
  AudioStatus Record(Step step) {
    calls.push_back(step);
    return calls.size() == fail_at ? AudioStatus::kTimeout : AudioStatus::kOk;
  }
};
}  // namespace

int main() {
  AudioBoardProfile profile;
  profile.profile_id = 7;
  profile.sample_rate_hz = 48000;
  profile.period_samples = 16;
  profile.valid_bits = 24;
  const std::vector<Step> normal = {Step::kIsolate, Step::kCodec, Step::kVerify,
                                    Step::kPl, Step::kPeriods, Step::kRunning};

  Adapter adapter;
  AudioProfileManager manager(adapter);
  Check(manager.Configure(profile, 42) == AudioStatus::kInvalidArgument &&
            adapter.calls.empty(), "unverified physical profile was accepted");
  profile.synthetic = true;
  Check(manager.Start() == AudioStatus::kInvalidState, "unconfigured START accepted");
  Check(manager.Configure(profile, 42) == AudioStatus::kOk &&
            manager.state() == AudioProfileManager::State::kConfigured, "configure failed");
  Check(manager.Start() == AudioStatus::kOk && adapter.calls == normal &&
            adapter.epochs == std::vector<std::uint64_t>{42, 42, 42},
        "incorrect startup order or capture epoch");
  Check(manager.Start() == AudioStatus::kInvalidState &&
            manager.Configure(profile, 43) == AudioStatus::kInvalidState,
        "duplicate START or profile update accepted while running");
  Check(manager.Stop() == AudioStatus::kOk && manager.Stop() == AudioStatus::kOk &&
            adapter.calls.size() == normal.size() + 1 && adapter.calls.back() == Step::kIsolate,
        "STOP did not establish isolation or was not idempotent");

  for (std::size_t step = 1; step <= normal.size(); ++step) {
    Adapter failure;
    failure.fail_at = step;
    AudioProfileManager under_test(failure);
    auto status = under_test.Configure(profile, 42);
    if (status == AudioStatus::kOk) status = under_test.Start();
    Check(status == AudioStatus::kTimeout &&
              under_test.state() == AudioProfileManager::State::kFault,
          "hardware failure did not preserve timeout and latch fault");
    const std::size_t expected = step == 1 ? 1 : step + 1;
    Check(failure.calls.size() == expected && failure.calls.back() == Step::kIsolate,
          "hardware failure called later operations or skipped isolation");
    Check(under_test.Start() == AudioStatus::kInvalidState &&
              under_test.Stop() == AudioStatus::kOk,
          "failed epoch restarted before reconfiguration");
  }
  std::cout << "PASS: M1_S01_PROFILE order/identity/failure rollback\n";
}
