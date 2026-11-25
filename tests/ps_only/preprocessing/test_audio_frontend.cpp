#include "audio_test_support.h"

#include "audio_frontend.h"
#include "pcm_normalizer.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <vector>

namespace {
using namespace asr::audio;
const char* const kTest = "M2 integrated AudioFrontend";
const double kPi = 3.14159265358979323846264338327950288;
const ResamplerProfile kProfile = {48000, 16000, 7600.0f, 6};
typedef std::chrono::steady_clock Clock;

struct PcmFixture {
  PeriodMetadata metadata;
  std::vector<std::uint8_t> bytes;
  int releases;

  PcmFixture() : metadata(), bytes(), releases(0) {}
  PeriodLease Lease() {
    return PeriodLease(metadata, bytes.empty() ? nullptr : bytes.data(),
                       bytes.size(), [this]() { ++releases; });
  }
};

AudioFrontendConfig Config(std::size_t samples_per_block = 7) {
  AudioFrontendConfig config = {};
  config.capture_sample_rate_hz = 48000;
  config.valid_bits = 24;
  config.resampler = kProfile;
  config.model_sample_rate_hz = 16000;
  config.samples_per_block = samples_per_block;
  return config;
}

ResetRequest FailureRequest(std::uint64_t epoch, std::uint64_t request_id,
                           bool abort = false) {
  ResetRequest request = {};
  request.old_epoch = epoch;
  request.request_id = request_id;
  request.reason = 1;
  request.abort = abort;
  return request;
}

std::int32_t Sample(std::size_t index) {
  const double value = 0.62 * std::sin(2.0 * kPi * 317.0 * index / 48000.0) +
                       0.17 * std::cos(2.0 * kPi * 1700.0 * index / 48000.0);
  return static_cast<std::int32_t>(std::llround(value * 7000000.0));
}

void AppendPcm24(std::vector<std::uint8_t>* bytes, std::int32_t sample) {
  const std::uint32_t raw = static_cast<std::uint32_t>(sample);
  bytes->push_back(static_cast<std::uint8_t>(raw));
  bytes->push_back(static_cast<std::uint8_t>(raw >> 8));
  bytes->push_back(static_cast<std::uint8_t>(raw >> 16));
  bytes->push_back(static_cast<std::uint8_t>(raw >> 24));
}

PcmFixture MakeFixture(std::uint64_t epoch, std::uint64_t sequence,
                       std::uint64_t first_index, std::size_t count,
                       bool zeros = false) {
  PcmFixture fixture;
  fixture.metadata.epoch = epoch;
  fixture.metadata.sequence = sequence;
  fixture.metadata.first_sample_index = first_index;
  fixture.metadata.sample_count = static_cast<std::uint32_t>(count);
  fixture.metadata.sample_rate_hz = 48000;
  fixture.metadata.valid_bits = 24;
  fixture.metadata.flags = 0;
  fixture.bytes.reserve(count * 4U);
  for (std::size_t i = 0; i < count; ++i)
    AppendPcm24(&fixture.bytes, zeros ? 0 : Sample(first_index + i));
  return fixture;
}

std::vector<float> NormalizedFixture(std::size_t count) {
  std::vector<float> normalized;
  normalized.reserve(count);
  for (std::size_t i = 0; i < count; ++i) {
    const std::int32_t sample = Sample(i);
    normalized.push_back(static_cast<float>(
        static_cast<double>(sample) / 8388608.0));
  }
  return normalized;
}

std::vector<float> IndependentDoubleSinc(const std::vector<float>& input) {
  const std::int64_t total = static_cast<std::int64_t>(input.size()) *
                             kProfile.output_rate_hz;
  const std::int64_t output_count =
      total == 0 ? 0 : (total + kProfile.input_rate_hz - 1) /
                            kProfile.input_rate_hz;
  std::vector<float> output(static_cast<std::size_t>(output_count), 0.0f);
  const double cutoff = kProfile.cutoff_hz;
  const double half_window = kProfile.num_zeros / (2.0 * cutoff);
  for (std::int64_t out_index = 0; out_index < output_count; ++out_index) {
    const double output_time =
        static_cast<double>(out_index) / kProfile.output_rate_hz;
    const std::int64_t first = static_cast<std::int64_t>(std::ceil(
        (output_time - half_window) * kProfile.input_rate_hz));
    const std::int64_t last = static_cast<std::int64_t>(std::floor(
        (output_time + half_window) * kProfile.input_rate_hz));
    double sum = 0.0;
    for (std::int64_t in_index = first; in_index <= last; ++in_index) {
      if (in_index < 0 || in_index >= static_cast<std::int64_t>(input.size()))
        continue;
      const double delta = static_cast<double>(in_index) /
                               kProfile.input_rate_hz - output_time;
      const double window = std::fabs(delta) < half_window
          ? 0.5 * (1.0 + std::cos(2.0 * kPi * cutoff /
                                  kProfile.num_zeros * delta))
          : 0.0;
      const double filter = delta == 0.0
          ? 2.0 * cutoff
          : std::sin(2.0 * kPi * cutoff * delta) / (kPi * delta);
      sum += static_cast<double>(input[static_cast<std::size_t>(in_index)]) *
             (filter * window / kProfile.input_rate_hz);
    }
    output[static_cast<std::size_t>(out_index)] = static_cast<float>(sum);
  }
  return output;
}

void CheckAction(std::uint32_t actual, std::uint32_t expected,
                 const char* message) {
  audio_test::Check(actual == expected, kTest, message);
}

std::size_t DrainData(WaveQueue* queue, std::uint64_t epoch,
                      std::uint64_t* next_index,
                      std::vector<float>* collected,
                      EndOfInput* observed_eof = nullptr) {
  std::size_t events = 0;
  for (;;) {
    AudioEvent event;
    const AudioStatus status = queue->TryPop(&event);
    if (status == AudioStatus::kEmpty) break;
    audio_test::CheckStatus(status, AudioStatus::kOk, kTest,
                            "unexpected event while draining DATA");
    if (event.kind == EventKind::kEof && observed_eof != nullptr) {
      *observed_eof = event.eof;
      ++events;
      break;
    }
    audio_test::Check(event.kind == EventKind::kData, kTest,
                      "unexpected control event while draining DATA");
    audio_test::Check(event.data.epoch() == epoch &&
                          event.data.sample_rate_hz() == 16000 &&
                          event.data.first_model_sample_index() == *next_index &&
                          event.data.size() > 0,
                      kTest, "WaveBlock identity/index/rate discontinuity");
    for (std::size_t i = 0; i < event.data.size(); ++i)
      collected->push_back(event.data.data()[i]);
    *next_index += event.data.size();
    ++events;
  }
  return events;
}

void CheckBindRetryAfterQueueRejectsOldWork() {
  WaveQueue queue(4, 8, 32);
  audio_test::CheckStatus(queue.Bind(2, 16000), AudioStatus::kOk, kTest,
                          "prebound queue setup failed");
  WaveBlock old = {};
  old.epoch = 2;
  old.first_model_sample_index = 0;
  old.sample_rate_hz = 16000;
  old.samples.push_back(9.0f);
  audio_test::CheckStatus(queue.TryPushData(old), AudioStatus::kOk, kTest,
                          "could not seed prior queue work");

  PeriodIngest ingest;
  StreamResampler resampler;
  AudioEpochCoordinator coordinator;
  AudioFrontend frontend(&ingest, &resampler, &queue, &coordinator, Config());
  const AudioFrontendUpdate rejected = frontend.BindInitial(3, 4);
  audio_test::Check(rejected.status != AudioStatus::kOk, kTest,
                    "frontend bound over unprocessed prior queue work");
  audio_test::Check(coordinator.state() == EpochState::kStopped &&
                        coordinator.epoch() == 0 &&
                        ingest.source_samples() == 0 &&
                        resampler.input_samples() == 0,
                    kTest, "failed bind left a partially active epoch");

  AudioEvent old_event;
  audio_test::CheckStatus(queue.TryPop(&old_event), AudioStatus::kOk, kTest,
                          "could not drain prior queue work");
  old_event.data.Release();
  const AudioFrontendUpdate retry = frontend.BindInitial(3, 4);
  audio_test::CheckStatus(retry.status, AudioStatus::kOk, kTest,
                          "frontend could not retry after old work was drained");
  CheckAction(retry.actions, kCreateStream,
              "retry did not request new stream creation");
  audio_test::Check(coordinator.state() == EpochState::kAwaitReady &&
                        coordinator.epoch() == 3 && coordinator.generation() == 4,
                    kTest, "retry did not bind a complete new identity");
  audio_test::CheckStatus(frontend.OnStreamReady(3, 4, true).status,
                          AudioStatus::kOk, kTest,
                          "recovered bind did not accept stream READY");
}

void CheckUnequalPeriodsAndEof() {
  const std::uint64_t epoch = 42;
  PeriodIngest ingest;
  StreamResampler resampler;
  WaveQueue queue(16, 7, 128);
  AudioEpochCoordinator coordinator;
  AudioFrontend frontend(&ingest, &resampler, &queue, &coordinator, Config());

  AudioFrontendUpdate bound = frontend.BindInitial(epoch, 7);
  audio_test::CheckStatus(bound.status, AudioStatus::kOk, kTest,
                          "valid frontend bind failed");
  CheckAction(bound.actions, kCreateStream, "bind did not request stream creation");
  EpochUpdate ready = frontend.OnStreamReady(epoch, 7, true);
  audio_test::CheckStatus(ready.status, AudioStatus::kOk, kTest,
                          "frontend READY failed");
  audio_test::Check(ready.actions == kStartCapture, kTest,
                    "capture did not wait for stream READY");

  // A bad reset identity must not consume a period or enter recovery. The
  // passed lease is still relinquished on this early rejection path.
  PcmFixture wrong_period = MakeFixture(epoch, 0, 0, 7);
  AudioFrontendUpdate wrong_request = frontend.ProcessPeriod(
      wrong_period.Lease(), FailureRequest(epoch + 1, 900));
  audio_test::CheckStatus(wrong_request.status, AudioStatus::kStale, kTest,
                          "wrong old_epoch ProcessPeriod request was accepted");
  audio_test::Check(wrong_period.releases == 1 &&
                        ingest.source_samples() == 0 &&
                        resampler.input_samples() == 0 &&
                        coordinator.state() == EpochState::kRunning,
                    kTest, "wrong reset identity advanced or retained period state");
  AudioEvent untouched;
  audio_test::CheckStatus(queue.TryPop(&untouched), AudioStatus::kEmpty,
                          kTest, "wrong reset identity published queue work");

  AudioFrontendUpdate wrong_eof = frontend.FinishEof(
      FailureRequest(epoch + 1, 901));
  audio_test::CheckStatus(wrong_eof.status, AudioStatus::kStale, kTest,
                          "wrong old_epoch FinishEof request was accepted");
  audio_test::Check(ingest.source_samples() == 0 &&
                        resampler.input_samples() == 0 &&
                        coordinator.state() == EpochState::kRunning,
                    kTest, "wrong EOF reset identity advanced state");

  const std::size_t period_lengths[] = {7, 19, 13, 31, 27};
  const std::vector<float> normalized = NormalizedFixture(97);
  std::vector<float> output;
  std::uint64_t next_output_index = 0;
  std::size_t source_index = 0;
  for (std::size_t period = 0;
       period < sizeof(period_lengths) / sizeof(period_lengths[0]); ++period) {
    PcmFixture fixture = MakeFixture(epoch, period, source_index,
                                     period_lengths[period]);
    AudioFrontendUpdate processed = frontend.ProcessPeriod(
        fixture.Lease(), FailureRequest(epoch, 1000 + period));
    audio_test::CheckStatus(processed.status, AudioStatus::kOk, kTest,
                            "valid unequal period was rejected");
    audio_test::CheckStatus(processed.recovery_status, AudioStatus::kOk, kTest,
                            "healthy period triggered recovery failure");
    audio_test::Check(fixture.releases == 1, kTest,
                      "frontend retained DMA period after ProcessPeriod");
    source_index += period_lengths[period];
    audio_test::Check(ingest.source_samples() == source_index, kTest,
                      "source index did not advance by exact period length");
    DrainData(&queue, epoch, &next_output_index, &output);
  }

  AudioFrontendUpdate eof = frontend.FinishEof(FailureRequest(epoch, 2000));
  audio_test::CheckStatus(eof.status, AudioStatus::kOk, kTest,
                          "normal EOF completion failed");
  audio_test::Check(coordinator.state() == EpochState::kStopped, kTest,
                    "normal EOF did not stop coordinator");
  EndOfInput observed_eof = {};
  DrainData(&queue, epoch, &next_output_index, &output, &observed_eof);
  audio_test::Check(observed_eof.epoch == epoch &&
                        observed_eof.total_source_samples == 97 &&
                        observed_eof.total_output_samples == output.size(),
                    kTest, "EOF source/output totals do not match delivered DATA");
  AudioEvent eof_event;
  audio_test::CheckStatus(queue.TryPop(&eof_event), AudioStatus::kEmpty, kTest,
                          "duplicate EOF/control event published");

  const std::vector<float> oracle = IndependentDoubleSinc(normalized);
  audio_test::Check(output.size() == 33 && output.size() == oracle.size(), kTest,
                    "whole-stream output count differs from independent oracle");
  double maximum_error = 0.0;
  for (std::size_t i = 0; i < output.size(); ++i) {
    const double error = std::fabs(static_cast<double>(output[i]) - oracle[i]);
    maximum_error = (std::max)(maximum_error, error);
  }
  audio_test::Check(maximum_error <= 2.0e-6, kTest,
                    "unequal-period waveform differs from independent sinc reference");

  std::cout << "PASS M2 AudioFrontend: 97 PCM32LE samples in 5 unequal periods, "
               "continuous block indexes, one EOF, double sinc max_abs_error="
            << maximum_error << '\n';
}

void CheckQueueFullInvalidatesWholeEpoch() {
  const std::uint64_t epoch = 70;
  PeriodIngest ingest;
  StreamResampler resampler;
  WaveQueue queue(1, 4, 16);
  AudioEpochCoordinator coordinator;
  AudioFrontend frontend(&ingest, &resampler, &queue, &coordinator,
                         Config(4));
  audio_test::CheckStatus(frontend.BindInitial(epoch, 1).status,
                          AudioStatus::kOk, kTest, "full-test bind failed");
  audio_test::CheckStatus(frontend.OnStreamReady(epoch, 1, true).status,
                          AudioStatus::kOk, kTest, "full-test READY failed");
  PcmFixture fixture = MakeFixture(epoch, 0, 0, 448, true);
  AudioFrontendUpdate result = frontend.ProcessPeriod(
      fixture.Lease(), FailureRequest(epoch, 800));
  audio_test::CheckStatus(result.status, AudioStatus::kFull, kTest,
                          "partially published period did not fail on full queue");
  audio_test::CheckStatus(result.recovery_status, AudioStatus::kOk, kTest,
                          "queue-full invalidation failed to publish RESET");
  CheckAction(result.actions, kStopCapture | kResetStream,
              "queue-full failure did not invalidate entire epoch");
  audio_test::Check(fixture.releases == 1 &&
                        coordinator.state() == EpochState::kResetting,
                    kTest, "queue-full path leaked lease or failed to reset state");
  AudioEvent event;
  audio_test::CheckStatus(queue.TryPop(&event), AudioStatus::kOk, kTest,
                          "queue-full path lost reset control event");
  audio_test::Check(event.kind == EventKind::kReset &&
                        event.reset.old_epoch == epoch,
                    kTest, "queue-full invalidation published old DATA instead of RESET");
  audio_test::CheckStatus(queue.TryPop(&event), AudioStatus::kEmpty, kTest,
                          "partial old-epoch DATA survived reset");
}

void CheckEofTimeoutEscalatesToAbort() {
  const std::uint64_t epoch = 80;
  PeriodIngest ingest;
  StreamResampler resampler;
  WaveQueue queue(2, 4, 4);
  AudioEpochCoordinator coordinator;
  AudioFrontend frontend(&ingest, &resampler, &queue, &coordinator,
                         Config(4));
  audio_test::CheckStatus(frontend.BindInitial(epoch, 2).status,
                          AudioStatus::kOk, kTest, "EOF-timeout bind failed");
  audio_test::CheckStatus(frontend.OnStreamReady(epoch, 2, true).status,
                          AudioStatus::kOk, kTest, "EOF-timeout READY failed");

  PcmFixture fixture = MakeFixture(epoch, 0, 0, 30, true);
  AudioFrontendUpdate processed = frontend.ProcessPeriod(
      fixture.Lease(), FailureRequest(epoch, 900, false));
  audio_test::CheckStatus(processed.status, AudioStatus::kOk, kTest,
                          "small prefix period did not fit bounded queue");
  AudioEvent prefix;
  audio_test::CheckStatus(queue.TryPop(&prefix), AudioStatus::kOk, kTest,
                          "prefix DATA missing before EOF");
  audio_test::Check(prefix.kind == EventKind::kData && prefix.data.size() == 4,
                    kTest, "unexpected prefix block size for EOF-timeout fixture");
  prefix.data.Release();

  const Clock::time_point deadline = Clock::now() + std::chrono::milliseconds(60);
  AudioFrontendUpdate eof = frontend.FinishEofUntil(
      FailureRequest(epoch, 901, false), deadline);
  audio_test::CheckStatus(eof.status, AudioStatus::kTimeout, kTest,
                          "full tail did not report its deadline");
  audio_test::CheckStatus(eof.recovery_status, AudioStatus::kOk, kTest,
                          "timeout could not publish control event");
  CheckAction(eof.actions, kStopCapture | kResetStream,
              "EOF deadline did not trigger explicit recovery");
  audio_test::Check(coordinator.state() == EpochState::kResetting, kTest,
                    "EOF deadline left coordinator draining");
  AudioEvent control;
  audio_test::CheckStatus(queue.TryPop(&control), AudioStatus::kOk, kTest,
                          "EOF deadline did not publish RESET/ABORT");
  audio_test::Check(control.kind == EventKind::kAbort &&
                        control.reset.old_epoch == epoch &&
                        control.reset.abort,
                    kTest, "EOF deadline did not escalate RESET to explicit ABORT");
  audio_test::CheckStatus(queue.TryPop(&control), AudioStatus::kEmpty, kTest,
                          "timed-out tail DATA or EOF survived invalidation");
}
}  // namespace

int main() {
  CheckBindRetryAfterQueueRejectsOldWork();
  CheckUnequalPeriodsAndEof();
  CheckQueueFullInvalidatesWholeEpoch();
  CheckEofTimeoutEscalatesToAbort();
  std::cout << "PASS M2 AudioFrontend: retry, stale failure identity, "
               "full-epoch reset and deadline-to-ABORT\n";
  return 0;
}
