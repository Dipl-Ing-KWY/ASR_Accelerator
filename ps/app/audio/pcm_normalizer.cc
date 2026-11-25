#include "pcm_normalizer.h"

#include <cmath>
#include <cstdint>

namespace asr {
namespace audio {
namespace {

std::uint32_t LoadLe32(const std::uint8_t* input) noexcept {
  return static_cast<std::uint32_t>(input[0]) |
         (static_cast<std::uint32_t>(input[1]) << 8) |
         (static_cast<std::uint32_t>(input[2]) << 16) |
         (static_cast<std::uint32_t>(input[3]) << 24);
}

bool HasValidSignExtension(std::uint32_t word,
                           unsigned valid_bits) noexcept {
  if (valid_bits == 32) {
    return true;
  }

  const unsigned sign_bit = valid_bits - 1;
  const bool negative = ((word >> sign_bit) & 1U) != 0;
  const std::uint32_t upper_mask = ~((std::uint32_t{1} << valid_bits) - 1U);
  const std::uint32_t expected_upper = negative ? upper_mask : 0U;
  return (word & upper_mask) == expected_upper;
}

std::int64_t DecodeSigned(std::uint32_t word,
                          unsigned valid_bits) noexcept {
  const std::uint64_t mask = (std::uint64_t{1} << valid_bits) - 1U;
  const std::uint64_t value = static_cast<std::uint64_t>(word) & mask;
  const std::uint64_t sign = std::uint64_t{1} << (valid_bits - 1);
  if ((value & sign) == 0) {
    return static_cast<std::int64_t>(value);
  }
  return static_cast<std::int64_t>(value) -
         static_cast<std::int64_t>(std::uint64_t{1} << valid_bits);
}

}  // namespace

PcmNormalizeStatus NormalizePcm32Le(const std::uint8_t* input,
                                    std::size_t input_bytes,
                                    unsigned valid_bits,
                                    float* output,
                                    std::size_t output_capacity) noexcept {
  if (valid_bits == 0 || valid_bits > 32) {
    return PcmNormalizeStatus::kInvalidWidth;
  }
  if ((input_bytes % 4U) != 0U) {
    return PcmNormalizeStatus::kInvalidInput;
  }

  const std::size_t sample_count = input_bytes / 4U;
  if (sample_count == 0) {
    return PcmNormalizeStatus::kOk;
  }
  if (input == nullptr) {
    return PcmNormalizeStatus::kInvalidInput;
  }
  if (output_capacity < sample_count) {
    return PcmNormalizeStatus::kOutputTooSmall;
  }
  if (output == nullptr) {
    return PcmNormalizeStatus::kInvalidInput;
  }

  // Validate the entire block before writing so format errors are atomic.
  for (std::size_t i = 0; i < sample_count; ++i) {
    if (!HasValidSignExtension(LoadLe32(input + i * 4U), valid_bits)) {
      return PcmNormalizeStatus::kInvalidSignExtension;
    }
  }

  const float scale = std::ldexp(
      1.0f, 1 - static_cast<int>(valid_bits));
  for (std::size_t i = 0; i < sample_count; ++i) {
    const std::int64_t sample = DecodeSigned(LoadLe32(input + i * 4U),
                                            valid_bits);
    output[i] = static_cast<float>(sample) * scale;
  }
  return PcmNormalizeStatus::kOk;
}

}  // namespace audio
}  // namespace asr
