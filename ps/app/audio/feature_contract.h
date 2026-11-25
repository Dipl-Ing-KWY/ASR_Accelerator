#ifndef ASR_ACCELERATOR_PS_APP_AUDIO_FEATURE_CONTRACT_H_
#define ASR_ACCELERATOR_PS_APP_AUDIO_FEATURE_CONTRACT_H_

#include "audio_types.h"

#include <cstdint>
#include <string>

namespace asr {
namespace audio {

struct FeatureConfig {
  std::uint32_t sample_rate_hz;
  std::uint32_t mel_bins;
  double frame_length_ms;
  double frame_shift_ms;
  double dither;
  double low_frequency_hz;
  double high_frequency_hz;
  bool snip_edges;
  std::string window_type;
  std::string tail_policy;
  std::string implementation_id;
};

// Requires valid positive dimensions/rates/durations and finite numeric
// values, then compares every declared field exactly. It does not execute Fbank.
AudioStatus ValidateFeatureContract(const FeatureConfig& manifest,
                                    const FeatureConfig& effective) noexcept;

}  // namespace audio
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_APP_AUDIO_FEATURE_CONTRACT_H_
