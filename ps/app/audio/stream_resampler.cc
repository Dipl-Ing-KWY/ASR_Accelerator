#include "stream_resampler.h"

#include "sherpa-onnx/csrc/resample.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <new>
#include <stdexcept>
#include <utility>
#include <vector>

namespace asr {
namespace audio {
namespace {

struct ResamplerGeometry {
  std::int32_t ticks_per_input_sample;
  std::int32_t ticks_per_output_sample;
  std::int32_t window_width_ticks;
  std::int32_t max_taps_per_phase;
};

std::int64_t GreatestCommonDivisor(std::int64_t a,
                                   std::int64_t b) noexcept {
  while (b != 0) {
    const std::int64_t remainder = a % b;
    a = b;
    b = remainder;
  }
  return a;
}

bool AddSize(std::size_t a, std::size_t b, std::size_t* result) noexcept {
  const std::size_t max_size = (std::numeric_limits<std::size_t>::max)();
  if (b > max_size - a) {
    return false;
  }
  *result = a + b;
  return true;
}

bool MultiplySize(std::size_t a, std::size_t b,
                  std::size_t* result) noexcept {
  const std::size_t max_size = (std::numeric_limits<std::size_t>::max)();
  if (a != 0 && b > max_size / a) {
    return false;
  }
  *result = a * b;
  return true;
}

bool ToInt32(double value, std::int32_t* result) noexcept {
  const double min_value =
      static_cast<double>((std::numeric_limits<std::int32_t>::min)());
  const double max_value =
      static_cast<double>((std::numeric_limits<std::int32_t>::max)());
  if (!std::isfinite(value) || value < min_value || value > max_value) {
    return false;
  }
  *result = static_cast<std::int32_t>(value);
  return true;
}

AudioStatus ValidateProfile(const ResamplerProfile& profile,
                            ResamplerGeometry* geometry) noexcept {
  if (profile.input_rate_hz <= 0 || profile.output_rate_hz <= 0 ||
      profile.num_zeros <= 0 || !std::isfinite(profile.cutoff_hz) ||
      profile.cutoff_hz <= 0.0f) {
    return AudioStatus::kInvalidArgument;
  }

  const double cutoff = static_cast<double>(profile.cutoff_hz);
  if (2.0 * cutoff >
      static_cast<double>((std::min)(profile.input_rate_hz,
                                     profile.output_rate_hz))) {
    return AudioStatus::kInvalidArgument;
  }

  const std::int64_t input_rate = profile.input_rate_hz;
  const std::int64_t output_rate = profile.output_rate_hz;
  const std::int64_t gcd = GreatestCommonDivisor(input_rate, output_rate);
  const std::int64_t ticks = (input_rate / gcd) * output_rate;
  if (ticks > (std::numeric_limits<std::int32_t>::max)()) {
    return AudioStatus::kUnsupported;
  }

  const std::int64_t input_ticks = ticks / input_rate;
  const std::int64_t output_ticks = ticks / output_rate;
  if (input_ticks <= 0 || output_ticks <= 0 ||
      input_ticks > (std::numeric_limits<std::int32_t>::max)() ||
      output_ticks > (std::numeric_limits<std::int32_t>::max)()) {
    return AudioStatus::kUnsupported;
  }

  const double table_window_width =
      static_cast<double>(profile.num_zeros) / (2.0 * cutoff);
  // GetNumOutputSamples in the pinned upstream source stores the window width
  // in float, then multiplies it by int32 tick_freq as float before floor.
  // Preserve that IEEE float sequence so predicted Push sizes match upstream.
  const float output_window_width = static_cast<float>(
      static_cast<double>(profile.num_zeros) / (2.0 * cutoff));
  const float window_ticks_float =
      output_window_width * static_cast<float>(ticks);
  const double float_window_ticks_value =
      std::floor(static_cast<double>(window_ticks_float));
  const double table_window_ticks_value =
      std::floor(table_window_width * ticks);
  std::int32_t window_ticks = 0;
  std::int32_t table_window_ticks = 0;
  if (!ToInt32(float_window_ticks_value, &window_ticks) ||
      !ToInt32(table_window_ticks_value, &table_window_ticks) ||
      window_ticks != table_window_ticks) {
    return AudioStatus::kUnsupported;
  }

  // resample.cc computes samp_rate_in_ * num_zeros_ in int32 before dividing
  // by the float cutoff. Check the product before the upstream expression.
  const std::int64_t remainder_product = input_rate * profile.num_zeros;
  if (remainder_product > (std::numeric_limits<std::int32_t>::max)()) {
    return AudioStatus::kUnsupported;
  }
  const float remainder_width =
      static_cast<float>(remainder_product) / profile.cutoff_hz;
  const double remainder_value =
      std::ceil(static_cast<double>(remainder_width));
  std::int32_t remainder_samples = 0;
  if (!ToInt32(remainder_value, &remainder_samples) || remainder_samples < 0) {
    return AudioStatus::kUnsupported;
  }

  const std::int64_t phases = output_rate / gcd;
  const std::size_t phase_count = static_cast<std::size_t>(phases);
  const std::vector<std::int32_t> index_vector;
  const std::vector<std::vector<float> > weight_vector;
  const std::vector<float> float_vector;
  if (phase_count > index_vector.max_size() ||
      phase_count > weight_vector.max_size() ||
      static_cast<std::size_t>(remainder_samples) > float_vector.max_size()) {
    return AudioStatus::kUnsupported;
  }

  // These are the exact per-phase tap bounds used by SetIndexesAndWeights.
  // Calculate them in wide precision first, before any upstream int32 cast.
  std::size_t total_taps = 0;
  std::int32_t max_taps_per_phase = 0;
  for (std::int64_t phase = 0; phase < phases; ++phase) {
    const double output_time =
        static_cast<double>(phase) / profile.output_rate_hz;
    const double min_scaled =
        (output_time - table_window_width) * profile.input_rate_hz;
    const double max_scaled =
        (output_time + table_window_width) * profile.input_rate_hz;
    std::int32_t min_index = 0;
    std::int32_t max_index = 0;
    if (!ToInt32(std::ceil(min_scaled), &min_index) ||
        !ToInt32(std::floor(max_scaled), &max_index)) {
      return AudioStatus::kUnsupported;
    }
    const std::int64_t taps =
        static_cast<std::int64_t>(max_index) - min_index + 1;
    if (taps <= 0 || taps > (std::numeric_limits<std::int32_t>::max)()) {
      return AudioStatus::kUnsupported;
    }
    if (!AddSize(total_taps, static_cast<std::size_t>(taps), &total_taps)) {
      return AudioStatus::kUnsupported;
    }
    max_taps_per_phase =
        (std::max)(max_taps_per_phase, static_cast<std::int32_t>(taps));
  }

  std::size_t index_bytes = 0;
  std::size_t weight_headers_bytes = 0;
  std::size_t tap_bytes = 0;
  std::size_t total_allocation_bytes = 0;
  if (!MultiplySize(phase_count, sizeof(std::int32_t), &index_bytes) ||
      !MultiplySize(phase_count, sizeof(std::vector<float>),
                    &weight_headers_bytes) ||
      !MultiplySize(total_taps, sizeof(float), &tap_bytes) ||
      !AddSize(index_bytes, weight_headers_bytes, &total_allocation_bytes) ||
      !AddSize(total_allocation_bytes, tap_bytes, &total_allocation_bytes)) {
    return AudioStatus::kUnsupported;
  }
  (void)total_allocation_bytes;

  geometry->ticks_per_input_sample = static_cast<std::int32_t>(input_ticks);
  geometry->ticks_per_output_sample = static_cast<std::int32_t>(output_ticks);
  geometry->window_width_ticks = window_ticks;
  geometry->max_taps_per_phase = max_taps_per_phase;
  return AudioStatus::kOk;
}

bool ComputeOutputCount(std::uint64_t input_samples,
                        const ResamplerProfile& profile,
                        const ResamplerGeometry& geometry, bool flush,
                        std::uint64_t* result) noexcept {
  const std::uint64_t int64_max = static_cast<std::uint64_t>(
      (std::numeric_limits<std::int64_t>::max)());
  if (input_samples > int64_max ||
      input_samples >
          int64_max / static_cast<std::uint32_t>(
                          geometry.ticks_per_input_sample)) {
    return false;
  }

  std::int64_t interval_ticks = static_cast<std::int64_t>(
      input_samples *
      static_cast<std::uint32_t>(geometry.ticks_per_input_sample));
  if (!flush) {
    interval_ticks -= geometry.window_width_ticks;
  }
  if (interval_ticks <= 0) {
    *result = 0;
    return true;
  }

  const std::int64_t ticks_per_output = geometry.ticks_per_output_sample;
  std::int64_t last_output = interval_ticks / ticks_per_output;
  if (last_output * ticks_per_output == interval_ticks) {
    --last_output;
  }
  *result = static_cast<std::uint64_t>(last_output + 1);
  (void)profile;
  return true;
}

bool ComputeFinalOutputCount(std::uint64_t input_samples,
                             const ResamplerProfile& profile,
                             std::uint64_t* result) noexcept {
  const std::uint64_t int64_max = static_cast<std::uint64_t>(
      (std::numeric_limits<std::int64_t>::max)());
  const std::uint64_t input_rate =
      static_cast<std::uint32_t>(profile.input_rate_hz);
  const std::uint64_t output_rate =
      static_cast<std::uint32_t>(profile.output_rate_hz);
  const std::uint64_t whole = input_samples / input_rate;
  const std::uint64_t remainder = input_samples % input_rate;
  if (whole > int64_max / output_rate) {
    return false;
  }
  const std::uint64_t whole_output = whole * output_rate;
  const std::uint64_t remainder_product = remainder * output_rate;
  const std::uint64_t remainder_output =
      (remainder_product + input_rate - 1U) / input_rate;
  if (remainder_output > int64_max - whole_output) {
    return false;
  }
  *result = whole_output + remainder_output;
  return true;
}

}  // namespace

StreamResampler::StreamResampler() noexcept
    : profile_(),
      resampler_(),
      ticks_per_input_sample_(0),
      ticks_per_output_sample_(0),
      window_width_ticks_(0),
      max_taps_per_phase_(0),
      input_samples_(0),
      output_samples_(0),
      configured_(false),
      finished_(false),
      failed_(false) {}

StreamResampler::~StreamResampler() {}

AudioStatus StreamResampler::Reset(const ResamplerProfile& profile) {
  resampler_.reset();
  configured_ = false;
  finished_ = false;
  failed_ = false;
  input_samples_ = 0;
  output_samples_ = 0;
  ticks_per_input_sample_ = 0;
  ticks_per_output_sample_ = 0;
  window_width_ticks_ = 0;
  max_taps_per_phase_ = 0;

  ResamplerGeometry geometry = {};
  const AudioStatus validation = ValidateProfile(profile, &geometry);
  if (validation != AudioStatus::kOk) {
    return validation;
  }

  try {
    std::unique_ptr<sherpa_onnx::LinearResample> candidate(
        new sherpa_onnx::LinearResample(profile.input_rate_hz,
                                        profile.output_rate_hz,
                                        profile.cutoff_hz,
                                        profile.num_zeros));
    profile_ = profile;
    ticks_per_input_sample_ = geometry.ticks_per_input_sample;
    ticks_per_output_sample_ = geometry.ticks_per_output_sample;
    window_width_ticks_ = geometry.window_width_ticks;
    max_taps_per_phase_ = geometry.max_taps_per_phase;
    resampler_ = std::move(candidate);
  } catch (const std::bad_alloc&) {
    return AudioStatus::kNoMemory;
  } catch (const std::length_error&) {
    return AudioStatus::kUnsupported;
  }

  configured_ = true;
  return AudioStatus::kOk;
}

AudioStatus StreamResampler::Push(const float* input, std::size_t count,
                                  std::vector<float>* output) {
  if (output == nullptr) {
    return AudioStatus::kInvalidArgument;
  }
  if (!configured_ || finished_ || failed_ || !resampler_) {
    return AudioStatus::kInvalidState;
  }
  if (count != 0 && input == nullptr) {
    return AudioStatus::kInvalidArgument;
  }
  if (count > static_cast<std::size_t>(
                  (std::numeric_limits<std::int32_t>::max)())) {
    return AudioStatus::kUnsupported;
  }
  if (count > static_cast<std::size_t>(
                  (std::numeric_limits<std::int32_t>::max)() -
                  max_taps_per_phase_)) {
    return AudioStatus::kUnsupported;
  }
  for (std::size_t i = 0; i < count; ++i) {
    if (!std::isfinite(input[i])) {
      return AudioStatus::kInvalidArgument;
    }
  }

  const std::uint64_t max_input = static_cast<std::uint64_t>(
      (std::numeric_limits<std::int64_t>::max)());
  if (count > max_input - input_samples_) {
    failed_ = true;
    return AudioStatus::kUnsupported;
  }
  const std::uint64_t next_input = input_samples_ + count;
  ResamplerGeometry geometry = {ticks_per_input_sample_,
                                ticks_per_output_sample_,
                                window_width_ticks_,
                                max_taps_per_phase_};
  std::uint64_t available_output = 0;
  if (!ComputeOutputCount(next_input, profile_, geometry, false,
                          &available_output) ||
      available_output < output_samples_) {
    failed_ = true;
    return AudioStatus::kUnsupported;
  }
  const std::uint64_t new_output_count = available_output - output_samples_;
  if (new_output_count > static_cast<std::uint64_t>(
                             (std::numeric_limits<std::int32_t>::max)()) ||
      new_output_count > output->max_size()) {
    failed_ = true;
    return AudioStatus::kUnsupported;
  }

  std::vector<float> staged;
  try {
    resampler_->Resample(input, static_cast<std::int32_t>(count), false,
                         &staged);
  } catch (const std::bad_alloc&) {
    failed_ = true;
    return AudioStatus::kNoMemory;
  } catch (const std::length_error&) {
    failed_ = true;
    return AudioStatus::kUnsupported;
  }
  if (staged.size() != static_cast<std::size_t>(new_output_count)) {
    failed_ = true;
    return AudioStatus::kDiscontinuity;
  }

  output->swap(staged);
  input_samples_ = next_input;
  output_samples_ = available_output;
  return AudioStatus::kOk;
}

AudioStatus StreamResampler::Finish(std::vector<float>* output) {
  if (output == nullptr) {
    return AudioStatus::kInvalidArgument;
  }
  if (!configured_ || failed_ || !resampler_) {
    return AudioStatus::kInvalidState;
  }
  if (finished_) {
    output->clear();
    return AudioStatus::kOk;
  }

  std::uint64_t final_output = 0;
  if (!ComputeFinalOutputCount(input_samples_, profile_, &final_output) ||
      final_output < output_samples_) {
    failed_ = true;
    return AudioStatus::kUnsupported;
  }
  const std::uint64_t tail_count = final_output - output_samples_;
  if (tail_count > static_cast<std::uint64_t>(
                       (std::numeric_limits<std::int32_t>::max)()) ||
      tail_count > output->max_size()) {
    failed_ = true;
    return AudioStatus::kUnsupported;
  }

  std::vector<float> staged;
  try {
    resampler_->Resample(nullptr, 0, true, &staged);
  } catch (const std::bad_alloc&) {
    failed_ = true;
    return AudioStatus::kNoMemory;
  } catch (const std::length_error&) {
    failed_ = true;
    return AudioStatus::kUnsupported;
  }
  if (staged.size() != static_cast<std::size_t>(tail_count)) {
    failed_ = true;
    return AudioStatus::kDiscontinuity;
  }

  output->swap(staged);
  output_samples_ = final_output;
  finished_ = true;
  return AudioStatus::kOk;
}

}  // namespace audio
}  // namespace asr
