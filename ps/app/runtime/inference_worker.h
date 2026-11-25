#ifndef ASR_ACCELERATOR_PS_APP_RUNTIME_INFERENCE_WORKER_H_
#define ASR_ACCELERATOR_PS_APP_RUNTIME_INFERENCE_WORKER_H_

#include "audio_types.h"
#include "wave_queue.h"
#include "asr_fixed_projection_backend.h"

#include <cstddef>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace asr {
namespace runtime {

class InferenceBackend {
 public:
  virtual ~InferenceBackend() = default;
  virtual bool Create() = 0;
  virtual bool Feed(const float*, std::size_t, std::uint32_t rate) = 0;
  virtual bool Ready(bool* ready) = 0;
  virtual bool Decode() = 0;
  // Synchronous: before return/throw, release every borrow and finish or
  // isolate any external resource obligation from this decode.
  virtual bool DecodeRun(const std::shared_ptr<fixed::RunContext>&) {
    return Decode();
  }
  virtual bool Finish() = 0;
  virtual bool Text(std::string* text) = 0;
  virtual void Destroy() noexcept = 0;
};

enum class InferenceResultKind { kPartial, kFinal, kInterrupted, kResetAck };

struct InferenceResult {
  InferenceResultKind kind;
  std::uint64_t epoch, generation, chunk, samples, request_id;
  std::string text;
};

class InferenceWorker {
 public:
  InferenceWorker(audio::WaveQueue&, InferenceBackend&,
                  std::size_t result_capacity);
  ~InferenceWorker();
  InferenceWorker(const InferenceWorker&) = delete;
  InferenceWorker& operator=(const InferenceWorker&) = delete;

  audio::AudioStatus Start(std::uint64_t epoch, std::uint64_t generation,
                           std::uint32_t rate);
  audio::AudioStatus Step();
  audio::AudioStatus RequestReset(const audio::ResetRequest&);
  audio::AudioStatus TryPopResult(InferenceResult*);

 private:
  audio::WaveQueue& queue_;
  InferenceBackend& backend_;
  const std::size_t result_capacity_;
  mutable std::mutex mutex_;
  std::vector<InferenceResult> results_;
  std::thread::id owner_;
  bool owner_set_;
  bool active_;
  bool stream_created_;
  bool reset_pending_;
  bool interrupted_published_;
  std::uint64_t failed_epoch_;
  std::uint64_t reset_ack_epoch_;
  audio::ResetRequest reset_;
  std::uint64_t epoch_;
  std::uint64_t generation_;
  std::uint32_t rate_;
  std::uint64_t chunk_;
  std::uint64_t samples_;
  std::shared_ptr<fixed::RunContext> run_context_;

  bool IsOwner() const noexcept;
  bool ResetAccepted() const noexcept;
  bool Publish(InferenceResult result);
  bool PublishPartial(std::string text);
  void PublishInterrupted();
  audio::AudioStatus HandleReset(audio::WaveLease* lease);
  audio::AudioStatus FailStream(audio::WaveLease* lease);
  audio::AudioStatus ProcessReady();
};

}  // namespace runtime
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_APP_RUNTIME_INFERENCE_WORKER_H_
