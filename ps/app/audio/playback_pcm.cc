#include "playback_pcm.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <new>
#include <stdexcept>
#include <utility>

namespace asr {
namespace audio {
namespace {

std::int64_t Quantize(float value, std::uint8_t valid_bits) noexcept {
  const std::int64_t scale = std::int64_t{1} << (valid_bits - 1);
  const auto bounded = (std::max)(-1.0, (std::min)(1.0, static_cast<double>(value)));
  const double scaled = bounded * scale;
  auto integer = static_cast<std::int64_t>(std::floor(scaled));
  const double fraction = scaled - integer;
  if (fraction > 0.5 || (fraction == 0.5 && integer % 2 != 0)) ++integer;
  return (std::min)(integer, scale - 1);
}

bool IsValidProfile(const PlaybackPcmProfile& profile) noexcept {
  if (profile.resampler.input_rate_hz <= 0 || profile.resampler.output_rate_hz <= 0 ||
      profile.max_input_frames == 0 || profile.max_output_frames == 0 ||
      profile.sample_bytes == 0 || profile.sample_bytes > 4 ||
      profile.valid_bits == 0 || profile.valid_bits + profile.lsb_offset > 8 * profile.sample_bytes ||
      profile.slots == 0 || profile.slots > 32 || profile.active_slots == 0 ||
      (static_cast<std::uint64_t>(profile.active_slots) >> profile.slots) != 0 ||
      (profile.byte_order != PcmByteOrder::kLittle && profile.byte_order != PcmByteOrder::kBig))
    return false;
  const std::vector<std::uint8_t> capacity;
  return profile.max_output_frames <= capacity.max_size() / (profile.slots * profile.sample_bytes);
}

}  // namespace

AudioStatus PlaybackPcmConverter::Reset(const PlaybackPcmProfile& profile) {
  Cancel();
  output_frames_ = 0;
  filter_overshoots_ = 0;
  if (!IsValidProfile(profile)) return AudioStatus::kInvalidArgument;
  if (profile.resampler.input_rate_hz != profile.resampler.output_rate_hz) {
    try {
      std::unique_ptr<StreamResampler> candidate(new StreamResampler);
      const auto status = candidate->Reset(profile.resampler);
      if (status != AudioStatus::kOk) return status;
      resampler_ = std::move(candidate);
    } catch (const std::bad_alloc&) {
      return AudioStatus::kNoMemory;
    }
  }
  profile_ = profile;
  active_ = true;
  return AudioStatus::kOk;
}

AudioStatus PlaybackPcmConverter::Push(const float* mono, std::size_t frames,
                                      std::vector<std::uint8_t>* output) {
  if (!active_) return AudioStatus::kInvalidState;
  if (!mono || !output || frames == 0 || frames > profile_.max_input_frames)
    return AudioStatus::kInvalidArgument;
  for (std::size_t i = 0; i < frames; ++i) {
    if (!std::isfinite(mono[i]) || mono[i] < -1.0f || mono[i] > 1.0f)
      return AudioStatus::kInvalidArgument;
  }
  std::vector<float> converted;
  if (resampler_) {
    const auto status = resampler_->Push(mono, frames, &converted);
    if (status != AudioStatus::kOk) {
      Cancel();
      return status;
    }
    mono = converted.data();
    frames = converted.size();
  }
  const auto status = Pack(mono, frames, output);
  if (status != AudioStatus::kOk) Cancel();
  return status;
}

AudioStatus PlaybackPcmConverter::Finish(std::vector<std::uint8_t>* output) {
  if (!active_) return AudioStatus::kInvalidState;
  if (!output) return AudioStatus::kInvalidArgument;
  std::vector<float> tail;
  const auto status = resampler_ ? resampler_->Finish(&tail) : AudioStatus::kOk;
  Cancel();
  return status == AudioStatus::kOk ? Pack(tail.data(), tail.size(), output) : status;
}

void PlaybackPcmConverter::Cancel() noexcept {
  active_ = false;
  resampler_.reset();
}

AudioStatus PlaybackPcmConverter::Pack(const float* data, std::size_t frames,
                                      std::vector<std::uint8_t>* output) {
  const auto maximum = (std::numeric_limits<std::uint64_t>::max)();
  if (frames > profile_.max_output_frames || frames > maximum - output_frames_)
    return AudioStatus::kUnsupported;
  std::vector<std::uint8_t> packed;
  try {
    packed.reserve(frames * profile_.slots * profile_.sample_bytes);
  } catch (const std::bad_alloc&) {
    return AudioStatus::kNoMemory;
  }
  const auto mask = (std::uint64_t{1} << profile_.valid_bits) - 1;
  std::uint64_t overshoots = 0;
  for (std::size_t i = 0; i < frames; ++i) {
    const float value = data[i];
    if (!std::isfinite(value)) return AudioStatus::kIoError;
    if (value < -1.0f || value > 1.0f) ++overshoots;
    const auto sample = (static_cast<std::uint64_t>(Quantize(value, profile_.valid_bits)) & mask)
                        << profile_.lsb_offset;
    for (std::uint8_t slot = 0; slot < profile_.slots; ++slot) {
      const auto word = (profile_.active_slots & (std::uint32_t{1} << slot)) ? sample : 0;
      for (std::uint8_t byte = 0; byte < profile_.sample_bytes; ++byte) {
        const auto index = profile_.byte_order == PcmByteOrder::kLittle
                               ? byte : profile_.sample_bytes - 1 - byte;
        packed.push_back(static_cast<std::uint8_t>(word >> (8 * index)));
      }
    }
  }
  output_frames_ += frames;
  // Overshoots are a subset of output frames.
  filter_overshoots_ += overshoots;
  *output = std::move(packed);
  return AudioStatus::kOk;
}

}  // namespace audio
}  // namespace asr
