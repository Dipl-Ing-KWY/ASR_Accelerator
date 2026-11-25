#ifndef ASR_ACCELERATOR_PS_APP_AUDIO_WAVE_QUEUE_H_
#define ASR_ACCELERATOR_PS_APP_AUDIO_WAVE_QUEUE_H_

#include "audio_types.h"

#include <chrono>
#include <cstddef>
#include <cstdint>
#include <memory>

namespace asr {
namespace audio {

struct WavePoolState;

// Move-only lease for a queue-owned pool slot. Its shared pool reference keeps
// the sample storage alive even after the WaveQueue itself is destroyed.
class WaveLease {
 public:
  WaveLease() noexcept;
  ~WaveLease() noexcept;
  WaveLease(WaveLease&& other) noexcept;
  WaveLease& operator=(WaveLease&& other) noexcept;
  WaveLease(const WaveLease&) = delete;
  WaveLease& operator=(const WaveLease&) = delete;

  const float* data() const noexcept;
  std::size_t size() const noexcept;
  std::uint64_t epoch() const noexcept { return epoch_; }
  std::uint64_t first_model_sample_index() const noexcept { return first_index_; }
  std::uint32_t sample_rate_hz() const noexcept { return rate_hz_; }
  void Release() noexcept;

 private:
  friend class WaveQueue;
  WaveLease(std::shared_ptr<WavePoolState> pool, std::size_t slot,
            std::size_t size, std::uint64_t epoch, std::uint64_t first_index,
            std::uint32_t rate_hz) noexcept;

  std::shared_ptr<WavePoolState> pool_;
  std::size_t slot_;
  std::size_t size_;
  std::uint64_t epoch_;
  std::uint64_t first_index_;
  std::uint32_t rate_hz_;
};

struct AudioEvent {
  EventKind kind;
  WaveLease data;
  EndOfInput eof;
  ResetRequest reset;

  AudioEvent() noexcept;
  AudioEvent(AudioEvent&&) noexcept = default;
  AudioEvent& operator=(AudioEvent&&) noexcept = default;
  AudioEvent(const AudioEvent&) = delete;
  AudioEvent& operator=(const AudioEvent&) = delete;
};

// Bounded, thread-safe DATA queue with independent RESET/ABORT and EOF slots.
// block_slots bounds all pool ownership, including consumer-held leases.
class WaveQueue {
 public:
  WaveQueue(std::size_t block_slots, std::size_t samples_per_block,
            std::size_t max_queued_samples);
  ~WaveQueue();
  WaveQueue(const WaveQueue&) = delete;
  WaveQueue& operator=(const WaveQueue&) = delete;

  AudioStatus Bind(std::uint64_t epoch, std::uint32_t rate);
  AudioStatus TryPushData(const WaveBlock& block);
  AudioStatus PushDataUntil(
      const WaveBlock& block,
      std::chrono::steady_clock::time_point deadline);
  AudioStatus PublishEof(const EndOfInput& eof);
  AudioStatus RequestReset(const ResetRequest& request);
  AudioStatus TryPop(AudioEvent* output);
  AudioStatus PopUntil(AudioEvent* output,
                       std::chrono::steady_clock::time_point deadline);
  void Close();

 private:
  AudioStatus PushData(const WaveBlock& block, bool wait,
                       std::chrono::steady_clock::time_point deadline);
  AudioStatus Pop(AudioEvent* output, bool wait,
                  std::chrono::steady_clock::time_point deadline);

  std::shared_ptr<WavePoolState> pool_;
};

}  // namespace audio
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_APP_AUDIO_WAVE_QUEUE_H_
