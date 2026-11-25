#ifndef ASR_ACCELERATOR_PS_APP_AUDIO_PCM_NORMALIZER_H_
#define ASR_ACCELERATOR_PS_APP_AUDIO_PCM_NORMALIZER_H_

#include <cstddef>
#include <cstdint>

namespace asr {
namespace audio {

enum class PcmNormalizeStatus {
  kOk,
  kInvalidWidth,
  kInvalidInput,
  kOutputTooSmall,
  kInvalidSignExtension
};

// Converts little-endian, right-aligned, sign-extended PCM32 containers to
// normalized float32 samples. For non-empty input, input and output must be
// valid and must not overlap. output_capacity is measured in samples. Empty
// input succeeds even when input and output are null. Width, input format,
// sign-extension, and capacity errors leave output unchanged.
PcmNormalizeStatus NormalizePcm32Le(const std::uint8_t* input,
                                    std::size_t input_bytes,
                                    unsigned valid_bits,
                                    float* output,
                                    std::size_t output_capacity) noexcept;

}  // namespace audio
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_APP_AUDIO_PCM_NORMALIZER_H_
