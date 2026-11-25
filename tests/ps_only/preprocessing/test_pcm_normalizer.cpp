#include "pcm_normalizer.h"

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <vector>

namespace {

void Check(bool condition, const char* message) {
  if (!condition) {
    std::cerr << "FAIL pcm_normalizer: " << message << '\n';
    std::exit(1);
  }
}

std::int64_t Minimum(unsigned width) {
  return -(std::int64_t(1) << (width - 1));
}

std::int64_t Maximum(unsigned width) {
  return (std::int64_t(1) << (width - 1)) - 1;
}

void AppendPcm(std::vector<std::uint8_t>* bytes, std::int64_t sample, unsigned width) {
  const std::uint32_t mask = width == 32
      ? 0xffffffffu
      : ((std::uint32_t(1) << width) - 1u);
  const std::uint32_t raw = static_cast<std::uint32_t>(sample) & mask;
  const std::uint32_t extended = sample < 0 ? raw | ~mask : raw;
  bytes->push_back(static_cast<std::uint8_t>(extended));
  bytes->push_back(static_cast<std::uint8_t>(extended >> 8));
  bytes->push_back(static_cast<std::uint8_t>(extended >> 16));
  bytes->push_back(static_cast<std::uint8_t>(extended >> 24));
}

void CheckWidth(unsigned width) {
  std::vector<std::uint8_t> storage;
  const std::int64_t lo = Minimum(width);
  const std::int64_t hi = Maximum(width);
  const std::int64_t inputs[] = {lo, hi, 0, width > 1 ? -1 : lo};
  for (std::size_t i = 0; i < sizeof(inputs) / sizeof(inputs[0]); ++i)
    AppendPcm(&storage, inputs[i], width);

  // Exercise the documented unaligned byte-buffer usage.
  std::vector<std::uint8_t> unaligned(storage.size() + 1u, 0x5a);
  for (std::size_t i = 0; i < storage.size(); ++i) unaligned[i + 1u] = storage[i];
  std::array<float, 4> output;
  output.fill(123.25f);
  const asr::audio::PcmNormalizeStatus status =
      asr::audio::NormalizePcm32Le(&unaligned[1], storage.size(), width,
                                   output.data(), output.size());
  Check(status == asr::audio::PcmNormalizeStatus::kOk, "valid signed PCM was rejected");

  for (std::size_t i = 0; i < output.size(); ++i) {
    const float expected = static_cast<float>(static_cast<double>(inputs[i]) /
                          std::ldexp(1.0, static_cast<int>(width - 1u)));
    Check(output[i] == expected, "normalization differs from independent scalar oracle");
  }
  if (width == 32) {
    Check(output[1] == 1.0f, "positive full scale may round to exactly 1.0f");
    Check(output[0] == -1.0f, "negative full scale must be -1.0f");
  }
}

void CheckAtomicError(asr::audio::PcmNormalizeStatus expected,
                      const std::uint8_t* input, std::size_t input_bytes,
                      unsigned width, std::size_t capacity) {
  std::array<float, 2> output = {{-7.5f, 9.25f}};
  const asr::audio::PcmNormalizeStatus observed =
      asr::audio::NormalizePcm32Le(input, input_bytes, width, output.data(), capacity);
  Check(observed == expected, "invalid request returned the wrong status");
  Check(output[0] == -7.5f && output[1] == 9.25f,
        "invalid request partially modified output");
}

}  // namespace

int main() {
  for (unsigned width = 1; width <= 32; ++width) CheckWidth(width);

  Check(asr::audio::NormalizePcm32Le(nullptr, 0, 24, nullptr, 0) ==
            asr::audio::PcmNormalizeStatus::kOk,
        "empty input with null pointers must be valid");
  CheckAtomicError(asr::audio::PcmNormalizeStatus::kInvalidWidth,
                   nullptr, 0, 0, 0);
  CheckAtomicError(asr::audio::PcmNormalizeStatus::kInvalidWidth,
                   nullptr, 0, 33, 0);
  CheckAtomicError(asr::audio::PcmNormalizeStatus::kInvalidInput,
                   nullptr, 4, 16, 2);

  const std::uint8_t one_sample[4] = {0, 0, 0, 0};
  CheckAtomicError(asr::audio::PcmNormalizeStatus::kOutputTooSmall,
                   one_sample, sizeof(one_sample), 16, 0);

  const std::uint8_t asymmetric_le_sample[4] = {0x34, 0x12, 0, 0};
  float asymmetric_output = 0.0f;
  Check(asr::audio::NormalizePcm32Le(asymmetric_le_sample,
                                     sizeof(asymmetric_le_sample), 16,
                                     &asymmetric_output, 1) ==
            asr::audio::PcmNormalizeStatus::kOk,
        "asymmetric little-endian sample was rejected");
  Check(asymmetric_output == static_cast<float>(4660.0 / 32768.0),
        "little-endian byte order mismatch");

  // A positive 16-bit sample with a set sign-extension bit is malformed.
  const std::uint8_t malformed_positive[4] = {1, 0, 0xff, 0xff};
  CheckAtomicError(asr::audio::PcmNormalizeStatus::kInvalidSignExtension,
                   malformed_positive, sizeof(malformed_positive), 16, 1);
  // A negative 16-bit sample whose upper bits are not all ones is malformed.
  const std::uint8_t malformed_negative[4] = {0, 0x80, 0, 0};
  CheckAtomicError(asr::audio::PcmNormalizeStatus::kInvalidSignExtension,
                   malformed_negative, sizeof(malformed_negative), 16, 1);
  const std::uint8_t valid_then_malformed[8] = {
      0xff, 0x7f, 0x00, 0x00, 0x01, 0x00, 0xff, 0xff};
  CheckAtomicError(asr::audio::PcmNormalizeStatus::kInvalidSignExtension,
                   valid_then_malformed, sizeof(valid_then_malformed), 16, 2);
  // Non-integral sample byte counts reject before writing any result.
  CheckAtomicError(asr::audio::PcmNormalizeStatus::kInvalidInput,
                   one_sample, 3, 16, 1);

  std::cout << "PASS pcm_normalizer W=1..32 extrema, unaligned LE, sign extension, "
               "empty input, capacity, and error atomicity\n";
  return 0;
}
