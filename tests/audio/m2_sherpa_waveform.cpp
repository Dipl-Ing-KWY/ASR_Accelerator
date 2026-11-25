#include "audio_frontend.h"
#include "feature_contract.h"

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

constexpr std::uint64_t kEpoch = 1;
constexpr std::uint64_t kGeneration = 1;
constexpr std::size_t kSamplesPerBlock = 129;

void Check(bool condition, const char* message) {
  if (!condition) {
    std::cerr << message << '\n';
    std::exit(1);
  }
}

FeatureConfig LoadFeatureConfig(const char* path) {
  FeatureConfig config{};
  std::ifstream input(path);
  input >> config.sample_rate_hz >> config.mel_bins >> config.frame_length_ms
        >> config.frame_shift_ms >> config.dither >> config.low_frequency_hz
        >> config.high_frequency_hz >> std::boolalpha >> config.snip_edges
        >> config.window_type >> config.tail_policy >> config.implementation_id;
  Check(!input.fail(), "invalid feature fixture");
  input >> std::ws;
  Check(input.eof(), "unexpected feature fixture fields");
  return config;
}
}  // namespace

int main(int argc, char** argv) {
  Check(argc == 6, "usage: m2_sherpa_waveform <pcm32le> <wave.f32le> <feature-manifest> <feature-effective> <resampler>");
  const auto manifest = LoadFeatureConfig(argv[3]);
  const auto effective = LoadFeatureConfig(argv[4]);
  Check(ValidateFeatureContract(manifest, effective) == AudioStatus::kOk,
        "effective sherpa features disagree with manifest");
  std::uint32_t input_rate = 0;
  float cutoff = 0.0F;
  int filter_zeros = 0;
  std::ifstream resampler_profile(argv[5]);
  resampler_profile >> input_rate >> cutoff >> filter_zeros;
  const auto model_rate = effective.sample_rate_hz;
  Check(!resampler_profile.fail() && input_rate > 0 && model_rate / 2 == input_rate &&
            model_rate % 2 == 0 && model_rate <= (std::numeric_limits<std::int32_t>::max)(),
        "expected a 2x resampler fixture");

  std::ifstream source(argv[1], std::ios::binary);
  std::ofstream output(argv[2], std::ios::binary | std::ios::trunc);
  Check(source.is_open() && output.is_open(), "cannot open PCM or waveform");
  static_assert(sizeof(float) == 4 && std::numeric_limits<float>::is_iec559,
                "the host bridge requires IEEE binary32");

  PeriodIngest ingest;
  StreamResampler resampler;
  WaveQueue queue(8, kSamplesPerBlock, 8 * kSamplesPerBlock);
  AudioEpochCoordinator coordinator;
  const AudioFrontendConfig config{input_rate, 16,
                                   {static_cast<std::int32_t>(input_rate),
                                    static_cast<std::int32_t>(model_rate), cutoff, filter_zeros},
                                   model_rate, kSamplesPerBlock};
  AudioFrontend frontend(&ingest, &resampler, &queue, &coordinator, config);
  const auto bound = frontend.BindInitial(kEpoch, kGeneration);
  Check(bound.status == AudioStatus::kOk && bound.actions == kCreateStream,
        "cannot bind audio frontend");
  Check(frontend.OnStreamReady(kEpoch, kGeneration, true).actions == kStartCapture,
        "READY did not enable frontend");

  std::uint64_t source_samples = 0;
  std::uint64_t model_samples = 0;
  std::uint64_t sequences = 0;
  std::uint64_t releases = 0;
  bool saw_eof = false;
  const auto drain = [&] {
    AudioEvent event;
    auto status = queue.TryPop(&event);
    while (status == AudioStatus::kOk) {
      Check(!saw_eof, "received data after EOF");
      if (event.kind == EventKind::kData) {
        const auto& block = event.data;
        Check(block.epoch() == kEpoch && block.sample_rate_hz() == model_rate &&
                  block.first_model_sample_index() == model_samples && block.size() > 0,
              "WaveBlock metadata mismatch");
        for (std::size_t i = 0; i < block.size(); ++i) {
          Check(std::isfinite(block.data()[i]), "WaveBlock contains a non-finite sample");
        }
        output.write(reinterpret_cast<const char*>(block.data()), block.size() * sizeof(float));
        model_samples += block.size();
      } else {
        Check(event.kind == EventKind::kEof && event.eof.epoch == kEpoch &&
                  event.eof.total_source_samples == source_samples &&
                  event.eof.total_output_samples == model_samples,
              "unexpected control event or EOF totals");
        saw_eof = true;
      }
      status = queue.TryPop(&event);
    }
    Check(status == AudioStatus::kEmpty, "cannot drain WaveQueue");
  };

  std::vector<std::uint8_t> bytes(257 * 4);
  while (source) {
    const auto capacity = sequences % 2 == 0 ? bytes.size() : 173 * 4;
    source.read(reinterpret_cast<char*>(bytes.data()), capacity);
    const auto size = source.gcount();
    Check(!source.bad() && size % 4 == 0, "incomplete PCM32LE input");
    if (size == 0) break;
    const auto count = static_cast<std::uint32_t>(size / 4);
    const PeriodMetadata metadata{kEpoch, sequences, source_samples, count,
                                  input_rate, 0, 16};
    const auto update = frontend.ProcessPeriod(
        PeriodLease(metadata, bytes.data(), static_cast<std::size_t>(size), [&] {
          std::fill(bytes.begin(), bytes.end(), 0xee);
          ++releases;
        }),
        ResetRequest{kEpoch, sequences + 1, 1, 0, false});
    Check(update.status == AudioStatus::kOk && update.actions == kNoAction,
          "frontend rejected PCM period");
    source_samples += count;
    ++sequences;
    drain();
  }
  Check(source.eof() && source_samples > 0, "failed to read PCM source");
  Check(frontend.FinishEof(ResetRequest{kEpoch, sequences + 1, 1, 0, false}).status == AudioStatus::kOk,
        "frontend EOF failed");
  drain();
  output.close();
  Check(output.good() && saw_eof && releases == sequences && model_samples == 2 * source_samples,
        "output write, lease release or resampler flush mismatch");
  std::cout << "PASS: M2 WaveBlock/EOF, periods=" << sequences
            << " input=" << source_samples << " output=" << model_samples << '\n';
}
