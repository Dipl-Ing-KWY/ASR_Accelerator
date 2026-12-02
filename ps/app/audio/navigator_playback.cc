#include "navigator_playback.h"

#include "playback_pcm.h"
#include "asr_audio_tx_uapi.h"

#include <algorithm>
#include <cerrno>
#include <cmath>
#include <fcntl.h>
#include <limits>
#include <new>
#include <sys/ioctl.h>
#include <unistd.h>
#include <utility>

namespace asr::audio {
namespace {

constexpr std::size_t kInputChunkFrames = 4096;
constexpr std::uint8_t kSampleBytes = 2;
constexpr std::uint8_t kSlots = 2;
constexpr std::uint32_t kHardwareTagMask = 0xf0000000U;
constexpr std::uint32_t kHardwareTagE = 0xe0000000U;
constexpr std::uint32_t kHardwareReady = 1U << 27;
constexpr std::uint32_t kHardwareDrainedMuted = 1U << 26;
constexpr std::uint32_t kHardwareStoppedMuted = 1U << 25;
constexpr std::uint32_t kHardwareFault = 1U << 24;
constexpr std::uint32_t kHardwareFrameMask = 0x00ffffffU;
constexpr std::int32_t kMaxQuarterScale = 8192;

bool AppendBounded(const std::vector<std::uint8_t>& chunk,
                   std::vector<std::uint8_t>* output) {
  if (!output || chunk.size() % (kSampleBytes * kSlots) != 0) return false;
  const std::size_t max_bytes =
      static_cast<std::size_t>(NavigatorPlayback::kMaxSubmissionFrames) *
      kSampleBytes * kSlots;
  if (chunk.size() > max_bytes - output->size()) return false;
  try {
    output->insert(output->end(), chunk.begin(), chunk.end());
  } catch (const std::bad_alloc&) {
    return false;
  }
  return true;
}

void EnforceQuarterScale(std::vector<std::uint8_t>* pcm) {
  if (!pcm) return;
  for (std::size_t i = 0; i + 1 < pcm->size(); i += 2) {
    const std::uint32_t raw = static_cast<std::uint32_t>((*pcm)[i]) |
                              (static_cast<std::uint32_t>((*pcm)[i + 1]) << 8);
    const std::int32_t sample = raw < 0x8000U
                                    ? static_cast<std::int32_t>(raw)
                                    : static_cast<std::int32_t>(raw) - 0x10000;
    const std::int32_t bounded = (std::max)(-kMaxQuarterScale,
        (std::min)(kMaxQuarterScale, sample));
    const auto encoded = static_cast<std::uint16_t>(bounded);
    (*pcm)[i] = static_cast<std::uint8_t>(encoded & 0xffU);
    (*pcm)[i + 1] = static_cast<std::uint8_t>(encoded >> 8);
  }
}

}  // namespace

NavigatorPlayback::NavigatorPlayback(std::string device_path)
    : device_path_(std::move(device_path)) {}

NavigatorPlaybackCode NavigatorPlayback::Prepare(
    const float* mono, std::size_t frames, std::uint32_t sample_rate_hz,
    NavigatorPreparedPlayback* prepared, float output_level) const {
  if (!prepared || !mono || frames == 0 || sample_rate_hz < 8000 ||
      sample_rate_hz > 16000 || frames > sample_rate_hz * 10ULL ||
      !std::isfinite(output_level) || output_level < 0.0f || output_level > 1.0f ||
      frames > (std::numeric_limits<std::uint32_t>::max)()) {
    return NavigatorPlaybackCode::kInvalidInput;
  }

  NavigatorPreparedPlayback candidate;
  candidate.source_sample_rate_hz = sample_rate_hz;
  candidate.source_frames = static_cast<std::uint32_t>(frames);

  PlaybackPcmProfile profile{};
  profile.resampler.input_rate_hz = static_cast<int>(sample_rate_hz);
  profile.resampler.output_rate_hz = static_cast<int>(kOutputRateHz);
  profile.resampler.cutoff_hz = sample_rate_hz == 8000 ? 3800.0f : 7600.0f;
  profile.resampler.num_zeros = 6;
  profile.max_input_frames = kInputChunkFrames;
  profile.max_output_frames = kMaxSubmissionFrames;
  profile.valid_bits = 16;
  profile.sample_bytes = kSampleBytes;
  profile.lsb_offset = 0;
  profile.slots = kSlots;
  profile.active_slots = 0x3;
  profile.byte_order = PcmByteOrder::kLittle;

  PlaybackPcmConverter converter;
  if (converter.Reset(profile) != AudioStatus::kOk)
    return NavigatorPlaybackCode::kConversionError;

  try {
    candidate.bytes.reserve(std::min<std::size_t>(
        static_cast<std::size_t>(kMaxSubmissionFrames) * kSampleBytes * kSlots,
        (frames * kOutputRateHz / sample_rate_hz + 2) * kSampleBytes * kSlots));
  } catch (const std::bad_alloc&) {
    return NavigatorPlaybackCode::kConversionError;
  }

  std::vector<float> scaled;
  std::vector<std::uint8_t> packed;
  try {
    scaled.resize(kInputChunkFrames);
  } catch (const std::bad_alloc&) {
    return NavigatorPlaybackCode::kConversionError;
  }

  for (std::size_t offset = 0; offset < frames;) {
    const std::size_t count = std::min(kInputChunkFrames, frames - offset);
    for (std::size_t i = 0; i < count; ++i) {
      const float sample = mono[offset + i];
      if (!std::isfinite(sample) || sample < -1.0f || sample > 1.0f) {
        converter.Cancel();
        return NavigatorPlaybackCode::kInvalidInput;
      }
      scaled[i] = (sample * kPeakGain) * output_level;
    }
    if (converter.Push(scaled.data(), count, &packed) != AudioStatus::kOk) {
      converter.Cancel();
      return NavigatorPlaybackCode::kConversionError;
    }
    EnforceQuarterScale(&packed);
    if (!AppendBounded(packed, &candidate.bytes)) {
      converter.Cancel();
      return NavigatorPlaybackCode::kOutputLimit;
    }
    offset += count;
  }

  if (converter.Finish(&packed) != AudioStatus::kOk)
    return NavigatorPlaybackCode::kConversionError;
  EnforceQuarterScale(&packed);
  if (!AppendBounded(packed, &candidate.bytes))
    return NavigatorPlaybackCode::kOutputLimit;

  const std::size_t frame_bytes = kSampleBytes * kSlots;
  if (candidate.bytes.empty() || candidate.bytes.size() % frame_bytes != 0)
    return NavigatorPlaybackCode::kConversionError;
  const std::size_t output_frames = candidate.bytes.size() / frame_bytes;
  if (output_frames > kMaxSubmissionFrames)
    return NavigatorPlaybackCode::kOutputLimit;
  candidate.frame_count = static_cast<std::uint32_t>(output_frames);
  *prepared = std::move(candidate);
  return NavigatorPlaybackCode::kOk;
}

NavigatorPlaybackCode NavigatorPlayback::Play(
    const NavigatorPreparedPlayback& prepared,
    NavigatorPlaybackResult* result) const {
  NavigatorPlaybackResult report{};
  if (!result || prepared.frame_count == 0 ||
      prepared.frame_count > kMaxSubmissionFrames ||
      prepared.bytes.size() != static_cast<std::size_t>(prepared.frame_count) *
                                   kSampleBytes * kSlots) {
    if (result) {
      report.code = NavigatorPlaybackCode::kInvalidPreparedPayload;
      *result = report;
    }
    return NavigatorPlaybackCode::kInvalidPreparedPayload;
  }

  const int fd = ::open(device_path_.c_str(), O_WRONLY | O_CLOEXEC);
  if (fd < 0) {
    report.code = NavigatorPlaybackCode::kOpenError;
    report.system_error = errno;
    *result = report;
    return report.code;
  }

  const ssize_t written = ::write(fd, prepared.bytes.data(), prepared.bytes.size());
  report.write_bytes = written > 0 ? static_cast<std::uint64_t>(written) : 0;
  const int write_error = written < 0 ? errno : 0;

  struct asr_audio_tx_status_v1 status{};
  const int ioctl_rc = ::ioctl(fd, PLAYBACK_GET_STATUS, &status);
  const int ioctl_error = ioctl_rc < 0 ? errno : 0;
  ::close(fd);

  if (written != static_cast<ssize_t>(prepared.bytes.size())) {
    report.code = NavigatorPlaybackCode::kWriteError;
    report.system_error = write_error ? write_error : EIO;
  }
  if (ioctl_rc < 0) {
    report.code = NavigatorPlaybackCode::kStatusIoctlError;
    report.system_error = ioctl_error;
  } else {
    report.status_valid = true;
    report.version = status.version;
    report.state = status.state;
    report.result = status.result;
    report.requested_frames = status.requested_frames;
    report.sent_frames = status.sent_frames;
    report.dma_result = status.dma_result;
    report.hardware_status = status.hardware_status;
    report.reason = status.reason;
    report.exact_e_tag =
        (status.hardware_status & kHardwareTagMask) == kHardwareTagE;
    report.ready = (status.hardware_status & kHardwareReady) != 0;
    report.drained_and_muted =
        (status.hardware_status & kHardwareDrainedMuted) != 0;
    report.stopped_and_muted =
        (status.hardware_status & kHardwareStoppedMuted) != 0;
    report.hardware_fault = (status.hardware_status & kHardwareFault) != 0;

    const bool terminal_ok =
        status.version == ASR_AUDIO_TX_STATUS_VERSION &&
        status.state == ASR_AUDIO_TX_STATE_IDLE &&
        status.result == ASR_AUDIO_TX_RESULT_SUCCESS &&
        status.requested_frames == prepared.frame_count &&
        status.sent_frames == prepared.frame_count &&
        status.dma_result == ASR_AUDIO_TX_DMA_SUCCESS &&
        status.reason == ASR_AUDIO_TX_REASON_NONE &&
        report.exact_e_tag && report.ready && report.drained_and_muted &&
        !report.stopped_and_muted && !report.hardware_fault &&
        (status.hardware_status & kHardwareFrameMask) == prepared.frame_count;
    if (report.code == NavigatorPlaybackCode::kInvalidInput || terminal_ok) {
      if (terminal_ok && written == static_cast<ssize_t>(prepared.bytes.size())) {
        report.code = NavigatorPlaybackCode::kOk;
        report.accepted = true;
      } else if (written == static_cast<ssize_t>(prepared.bytes.size())) {
        report.code = NavigatorPlaybackCode::kTerminalEvidenceMismatch;
      }
    }
  }
  *result = report;
  return report.code;
}

}  // namespace asr::audio
