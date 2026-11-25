#include "audio_frontend.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <utility>
#include <vector>

namespace {
using namespace asr::audio;

constexpr std::uint32_t kCaptureRate = 48000;
constexpr std::uint32_t kModelRate = 16000;
constexpr std::size_t kPeriodSamples = 5;
constexpr std::uint8_t kValidBits = 8;
constexpr std::uint64_t kEpoch = 42;
constexpr double kCutoff = 7600;
constexpr int kFilterZeros = 6;

void Check(bool ok, const char* reason) {
  if (!ok) {
    std::cerr << reason << '\n';
    std::exit(1);
  }
}

double BandlimitedReference(const std::vector<double>& pcm, std::size_t output) {
  const double pi = std::acos(-1.0);
  double sum = 0.0;
  for (std::size_t input = 0; input < pcm.size(); ++input) {
    const double time = static_cast<double>(input) / kCaptureRate -
                        static_cast<double>(output) / kModelRate;
    if (std::abs(time) >= kFilterZeros / (2.0 * kCutoff)) continue;
    const double sinc = time == 0.0 ? 2.0 * kCutoff
        : std::sin(2.0 * pi * kCutoff * time) / (pi * time);
    const double window = 0.5 + 0.5 * std::cos(2.0 * pi * kCutoff * time / kFilterZeros);
    sum += pcm[input] * sinc * window / kCaptureRate;
  }
  return sum;
}
}  // namespace

int main(int argc, char** argv) {
  Check(argc == 2, "usage: test_capture_frontend_bridge <AXIS PCM hex words>");
  std::ifstream trace(argv[1]);
  Check(trace.is_open(), "could not open trace");
  std::vector<std::uint32_t> captured;
  std::uint64_t word = 0;
  while (trace >> std::hex >> word) {
    Check(word <= (std::numeric_limits<std::uint32_t>::max)(), "invalid PCM container width");
    captured.push_back(static_cast<std::uint32_t>(word));
  }
  Check(trace.eof() && captured.size() == 80, "expected 16 complete RTL periods");

  PeriodIngest ingest;
  StreamResampler resampler;
  WaveQueue queue(4, 4, 16);
  AudioEpochCoordinator epoch;
  const AudioFrontendConfig config{kCaptureRate, kValidBits,
      {kCaptureRate, kModelRate, static_cast<float>(kCutoff), kFilterZeros}, kModelRate, 4};
  AudioFrontend frontend(&ingest, &resampler, &queue, &epoch, config);
  const auto bound = frontend.BindInitial(kEpoch, 3);
  Check(bound.status == AudioStatus::kOk && bound.actions == kCreateStream,
        "failed to bind the captured epoch");
  Check(frontend.OnStreamReady(kEpoch, 3, true).actions == kStartCapture,
        "READY did not permit capture");

  std::vector<double> pcm;
  std::vector<float> waveform;
  int releases = 0;
  int eof = 0;
  const auto drain = [&] {
    for (;;) {
      AudioEvent event;
      const auto status = queue.TryPop(&event);
      if (status == AudioStatus::kEmpty) return;
      Check(status == AudioStatus::kOk, "audio queue failed");
      if (event.kind == EventKind::kData) {
        Check(eof == 0 && event.data.epoch() == kEpoch &&
              event.data.sample_rate_hz() == kModelRate && event.data.size() > 0 &&
              event.data.first_model_sample_index() == waveform.size(),
              "WaveBlock identity, ordering or rate mismatch");
        waveform.insert(waveform.end(), event.data.data(), event.data.data() + event.data.size());
      } else {
        Check(event.kind == EventKind::kEof && eof == 0 && event.eof.epoch == kEpoch &&
              event.eof.total_source_samples == captured.size() &&
              event.eof.total_output_samples == waveform.size(), "unexpected event or EOF totals");
        ++eof;
      }
    }
  };

  for (std::size_t offset = 0; offset < captured.size(); offset += kPeriodSamples) {
    std::vector<std::uint8_t> bytes;
    for (std::size_t i = offset; i < offset + kPeriodSamples; ++i) {
      const auto value = captured[i];
      for (unsigned byte = 0; byte < 4; ++byte)
        bytes.push_back(static_cast<std::uint8_t>(value >> (8U * byte)));
      std::int64_t signed_value = value;
      if (value & 0x80000000U) signed_value -= (std::int64_t{1} << 32);
      pcm.push_back(static_cast<double>(signed_value) / 128.0);
    }
    const PeriodMetadata metadata{kEpoch, offset / kPeriodSamples, offset,
                                 kPeriodSamples, kCaptureRate, 0, kValidBits};
    const ResetRequest recovery{kEpoch, 100 + offset, 1, 0, false};
    const auto update = frontend.ProcessPeriod(PeriodLease(metadata, bytes.data(), bytes.size(), [&] {
      std::fill(bytes.begin(), bytes.end(), 0xee);
      ++releases;
    }), recovery);
    Check(update.status == AudioStatus::kOk && update.actions == kNoAction,
          "PCM period from RTL was rejected");
    drain();
  }
  Check(frontend.FinishEof(ResetRequest{kEpoch, 200, 1, 0, false}).status == AudioStatus::kOk,
        "could not flush the captured signal");
  drain();
  Check(releases == 16 && eof == 1 && waveform.size() == 27, "release count or finite output length mismatch");
  double worst = 0;
  for (std::size_t k = 0; k < waveform.size(); ++k)
    worst = std::max(worst, std::abs(waveform[k] - BandlimitedReference(pcm, k)));
  Check(worst <= 2e-6, "WaveBlock values differ from double-precision reference");
  std::cout << "PASS: I2S/XPM/AXIS to WaveBlock/EOF, input=" << captured.size()
            << " output=" << waveform.size() << " max_abs_error=" << worst << '\n';
}
