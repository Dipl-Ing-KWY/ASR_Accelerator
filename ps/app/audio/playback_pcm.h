#pragma once

#include "stream_resampler.h"

#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

namespace asr {
namespace audio {

enum class PcmByteOrder { kLittle, kBig };

// Software-only layout for a synthetic audio TX profile. The board slot
// packing and period span are supplied separately by the frozen M11 profile.
struct PlaybackPcmProfile {
  ResamplerProfile resampler;
  std::size_t max_input_frames;
  std::size_t max_output_frames;
  std::uint8_t valid_bits;
  std::uint8_t sample_bytes;
  std::uint8_t lsb_offset;
  std::uint8_t slots;
  std::uint32_t active_slots;
  PcmByteOrder byte_order;
};

class PlaybackPcmConverter {
 public:
  PlaybackPcmConverter() = default;
  PlaybackPcmConverter(const PlaybackPcmConverter&) = delete;
  PlaybackPcmConverter& operator=(const PlaybackPcmConverter&) = delete;

  AudioStatus Reset(const PlaybackPcmProfile& profile);
  AudioStatus Push(const float* mono, std::size_t frames, std::vector<std::uint8_t>* output);
  AudioStatus Finish(std::vector<std::uint8_t>* output);
  void Cancel() noexcept;

  std::uint64_t output_frames() const noexcept { return output_frames_; }
  std::uint64_t filter_overshoots() const noexcept { return filter_overshoots_; }

 private:
  AudioStatus Pack(const float* data, std::size_t frames, std::vector<std::uint8_t>* output);

  PlaybackPcmProfile profile_{};
  std::unique_ptr<StreamResampler> resampler_;
  std::uint64_t output_frames_ = 0;
  std::uint64_t filter_overshoots_ = 0;
  bool active_ = false;
};

}  // namespace audio
}  // namespace asr
