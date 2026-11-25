#include "feature_contract.h"

#include <cmath>

namespace asr {
namespace audio {
namespace {

bool IsValid(const FeatureConfig& config) noexcept {
  return config.sample_rate_hz > 0 && config.mel_bins > 0 &&
         std::isfinite(config.frame_length_ms) &&
         config.frame_length_ms > 0.0 &&
         std::isfinite(config.frame_shift_ms) &&
         config.frame_shift_ms > 0.0 && std::isfinite(config.dither) &&
         std::isfinite(config.low_frequency_hz) &&
         std::isfinite(config.high_frequency_hz) &&
         config.low_frequency_hz >= 0.0 &&
         config.low_frequency_hz < config.high_frequency_hz &&
         config.high_frequency_hz <=
             static_cast<double>(config.sample_rate_hz) / 2.0 &&
         !config.window_type.empty() && !config.tail_policy.empty() &&
         !config.implementation_id.empty();
}

}  // namespace

AudioStatus ValidateFeatureContract(const FeatureConfig& manifest,
                                    const FeatureConfig& effective) noexcept {
  if (!IsValid(manifest) || !IsValid(effective)) {
    return AudioStatus::kInvalidArgument;
  }

  if (manifest.sample_rate_hz != effective.sample_rate_hz ||
      manifest.mel_bins != effective.mel_bins ||
      manifest.frame_length_ms != effective.frame_length_ms ||
      manifest.frame_shift_ms != effective.frame_shift_ms ||
      manifest.dither != effective.dither ||
      manifest.low_frequency_hz != effective.low_frequency_hz ||
      manifest.high_frequency_hz != effective.high_frequency_hz ||
      manifest.snip_edges != effective.snip_edges ||
      manifest.window_type != effective.window_type ||
      manifest.tail_policy != effective.tail_policy ||
      manifest.implementation_id != effective.implementation_id) {
    return AudioStatus::kDiscontinuity;
  }

  return AudioStatus::kOk;
}

}  // namespace audio
}  // namespace asr
