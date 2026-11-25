#ifndef ASR_ACCELERATOR_PS_APP_AUDIO_STREAM_RESAMPLER_H_
#define ASR_ACCELERATOR_PS_APP_AUDIO_STREAM_RESAMPLER_H_

#include "audio_types.h"

#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

namespace sherpa_onnx {
class LinearResample;
}  // namespace sherpa_onnx

namespace asr {
namespace audio {

struct ResamplerProfile {
  std::int32_t input_rate_hz;
  std::int32_t output_rate_hz;
  float cutoff_hz;
  std::int32_t num_zeros;
};

class StreamResampler {
 public:
  StreamResampler() noexcept;
  ~StreamResampler();

  StreamResampler(const StreamResampler&) = delete;
  StreamResampler& operator=(const StreamResampler&) = delete;

  AudioStatus Reset(const ResamplerProfile& profile);
  AudioStatus Push(const float* input, std::size_t count,
                   std::vector<float>* output);
  AudioStatus Finish(std::vector<float>* output);

  std::uint64_t input_samples() const noexcept { return input_samples_; }
  std::uint64_t output_samples() const noexcept { return output_samples_; }

 private:
  ResamplerProfile profile_;
  std::unique_ptr<sherpa_onnx::LinearResample> resampler_;
  std::int32_t ticks_per_input_sample_;
  std::int32_t ticks_per_output_sample_;
  std::int32_t window_width_ticks_;
  std::int32_t max_taps_per_phase_;
  std::uint64_t input_samples_;
  std::uint64_t output_samples_;
  bool configured_;
  bool finished_;
  bool failed_;
};

}  // namespace audio
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_APP_AUDIO_STREAM_RESAMPLER_H_
