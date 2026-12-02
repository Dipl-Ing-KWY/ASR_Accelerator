#include "audio_test_support.h"
#include "playback_pcm.h"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <vector>

namespace {
using namespace asr::audio;
using Bytes = std::vector<std::uint8_t>;
const char* const kTest = "T-PLAY-01 software conversion";

void Ok(AudioStatus actual, const char* description) {
  audio_test::CheckStatus(actual, AudioStatus::kOk, kTest, description);
}

void Bypass() {
  PlaybackPcmConverter converter;
  const PlaybackPcmProfile profile{
      {16000, 16000, 0.0f, 0}, 16, 16, 16, 2, 0, 2, 1, PcmByteOrder::kLittle};
  Ok(converter.Reset(profile), "16-bit profile");
  const float lsb = 1.0f / 32768.0f;
  const float samples[] = {-1.0f, 1.0f, -1.5f * lsb, -0.5f * lsb, 0.5f * lsb,
                           1.5f * lsb, -0.0f};
  const Bytes expected{
      0, 128, 0, 0, 255, 127, 0, 0, 254, 255, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0};
  Bytes bytes;
  Ok(converter.Push(samples, sizeof(samples) / sizeof(*samples), &bytes), "bypass input");
  audio_test::Check(bytes == expected && converter.output_frames() == 7 &&
                    converter.filter_overshoots() == 0,
                    kTest, "ties-to-even, saturation or silent slot mismatch");
  const float invalid[] = {1.001f, (std::numeric_limits<float>::quiet_NaN)()};
  const auto check_invalid = [&](const float* sample) {
    audio_test::CheckStatus(converter.Push(sample, 1, &bytes), AudioStatus::kInvalidArgument,
                            kTest, "invalid source sample accepted");
    audio_test::Check(bytes == expected && converter.output_frames() == 7, kTest,
                      "invalid source altered committed data");
  };
  check_invalid(&invalid[0]);
  check_invalid(&invalid[1]);
  Ok(converter.Finish(&bytes), "bypass EOF");
  audio_test::Check(bytes.empty(), kTest, "equal-rate EOF added samples");
  audio_test::CheckStatus(converter.Finish(&bytes), AudioStatus::kInvalidState, kTest,
                          "duplicate EOF accepted");

  auto shifted = profile;
  shifted.valid_bits = 24;
  shifted.sample_bytes = 4;
  shifted.lsb_offset = 8;
  shifted.active_slots = 3;
  shifted.byte_order = PcmByteOrder::kBig;
  Ok(converter.Reset(shifted), "24-bit profile");
  Ok(converter.Push(samples, 2, &bytes), "left-aligned stereo");
  const Bytes expected_shifted{128, 0, 0, 0, 128, 0, 0, 0,
                               127, 255, 255, 0, 127, 255, 255, 0};
  audio_test::Check(bytes == expected_shifted, kTest, "24-bit slot packing mismatch");
  auto invalid_profile = shifted;
  invalid_profile.lsb_offset = 9;
  audio_test::CheckStatus(converter.Reset(invalid_profile), AudioStatus::kInvalidArgument, kTest,
                          "slot overflows its container");
  audio_test::CheckStatus(converter.Push(samples, 1, &bytes), AudioStatus::kInvalidState, kTest,
                          "failed Reset preserved old output state");
}

Bytes Upsample(const PlaybackPcmProfile& profile, const std::vector<float>& source,
               std::size_t chunk) {
  PlaybackPcmConverter converter;
  Ok(converter.Reset(profile), "upsampling profile");
  Bytes output, block;
  for (std::size_t cursor = 0; cursor < source.size();) {
    const auto count = (std::min)(chunk, source.size() - cursor);
    Ok(converter.Push(source.data() + cursor, count, &block), "streaming upsampling");
    output.insert(output.end(), block.begin(), block.end());
    cursor += count;
  }
  Ok(converter.Finish(&block), "upsampled EOF");
  output.insert(output.end(), block.begin(), block.end());
  const auto frames = (source.size() * profile.resampler.output_rate_hz +
                       profile.resampler.input_rate_hz - 1) / profile.resampler.input_rate_hz;
  audio_test::Check(converter.output_frames() == frames && output.size() == frames * 2, kTest,
                    "upsampled output count disagrees with the sample clock ratio");
  Ok(converter.Reset(profile), "cancellation setup");
  Ok(converter.Push(source.data(), 1, &block), "first partial input");
  audio_test::Check(block.empty(), kTest, "filter lost its lookahead");
  converter.Cancel();
  audio_test::CheckStatus(converter.Finish(&block), AudioStatus::kInvalidState, kTest,
                          "cancel accidentally allowed a normal tail");
  return output;
}

void RateConversion() {
  for (const int native_rate : {8000, 16000}) {
    const float cutoff = native_rate == 8000 ? 3800.0f : 7600.0f;
    const PlaybackPcmProfile profile{
        {native_rate, 48000, cutoff, 6}, 64, 416, 16, 2, 0, 1, 1, PcmByteOrder::kLittle};
    std::vector<float> source(64, 0.0f);
    source[12] = 0.5f;
    const auto whole = Upsample(profile, source, source.size());
    const auto split = Upsample(profile, source, 7);
    audio_test::Check(whole == split, kTest, "chunking changed phase or tail samples");
    // At the centre of an impulse the Hann window is 1. The filter gain is
    // 2*cutoff / native_rate = 0.95. PCM16 round(0.5*0.95*32768) = 15565.
    const auto at_impulse = 2 * 12 * 48000 / native_rate;
    const auto word = whole[at_impulse] | (static_cast<int>(whole[at_impulse + 1]) << 8);
    audio_test::Check(word == 15565, kTest, "impulse centre disagrees with the independent gain");
  }
}
}  // namespace

int main() {
  Bypass();
  RateConversion();
  std::cout << "PASS T-PLAY-01 synthetic PCM and resampling\n";
}
