#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace asr::audio {

// Fully converted payload for one TTS segment. bytes contains exactly
// frame_count interleaved stereo S16LE frames and is safe to enqueue as one
// bounded submission to the Navigator TX driver.
struct NavigatorPreparedPlayback {
  std::uint32_t source_sample_rate_hz = 0;
  std::uint32_t source_frames = 0;
  std::uint32_t frame_count = 0;
  std::vector<std::uint8_t> bytes;
};

enum class NavigatorPlaybackCode {
  kOk,
  kInvalidInput,
  kConversionError,
  kOutputLimit,
  kInvalidPreparedPayload,
  kOpenError,
  kWriteError,
  kStatusIoctlError,
  kTerminalEvidenceMismatch,
};

// Preserves the driver response even when its terminal evidence is rejected.
struct NavigatorPlaybackResult {
  NavigatorPlaybackCode code = NavigatorPlaybackCode::kInvalidInput;
  int system_error = 0;
  std::uint64_t write_bytes = 0;
  std::uint32_t version = 0;
  std::uint32_t state = 0;
  std::uint32_t result = 0;
  std::uint32_t requested_frames = 0;
  std::uint32_t sent_frames = 0;
  std::uint32_t dma_result = 0;
  std::uint32_t hardware_status = 0;
  std::uint32_t reason = 0;
  bool status_valid = false;
  bool exact_e_tag = false;
  bool ready = false;
  bool drained_and_muted = false;
  bool stopped_and_muted = false;
  bool hardware_fault = false;
  bool accepted = false;
};

class NavigatorPlayback {
 public:
  static constexpr std::uint32_t kOutputRateHz = 48000;
  static constexpr std::uint32_t kMaxSubmissionFrames = 480000;
  static constexpr float kPeakGain = 0.25f;

  explicit NavigatorPlayback(std::string device_path = "/dev/asr-playback");

  // Converts one mono TTS segment to 48 kHz stereo S16LE at deterministic
  // up to 0.25 gain. output_level is a digital attenuation in [0, 1].
  // A source segment may be at most 10 seconds, and the converted
  // result is capped at 480000 complete frames.
  NavigatorPlaybackCode Prepare(const float* mono, std::size_t frames,
                                std::uint32_t sample_rate_hz,
                                NavigatorPreparedPlayback* prepared,
                                float output_level = 1.0f) const;

  // Performs one blocking write, followed by PLAYBACK_GET_STATUS validation.
  // A segment is accepted only after exact E-tag, full-frame DMA success, and
  // drained/muted terminal evidence are all present.
  NavigatorPlaybackCode Play(const NavigatorPreparedPlayback& prepared,
                             NavigatorPlaybackResult* result) const;

 private:
  std::string device_path_;
};

}  // namespace asr::audio
