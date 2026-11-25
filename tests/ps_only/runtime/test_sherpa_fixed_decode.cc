#include "inference_worker.h"
#include "sherpa_adapter.h"
#include "host_projection_backend.h"
#include "job_planner.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace {
const std::uint32_t kRate = 16000;
const std::size_t kBlock = 1600;

void Check(bool value, const char* message) {
  if (!value) throw std::runtime_error(message);
}

struct Invocation {
  asr::fixed::CallIdentity identity;
  const asr::fixed::RunContext* context;
  asr::hal::Projection projection;
};

class ProbeBackend final : public asr::fixed::Backend {
 public:
  explicit ProbeBackend(std::shared_ptr<asr::fixed::Backend> delegate)
      : delegate_(std::move(delegate)), hold_first_(false), entered_(false),
        released_(false), reset_seen_(false) {}

  asr::fixed::BackendResult execute(const asr::hal::PreparedJob& job,
                                    const asr::fixed::CallIdentity& identity,
                                    const asr::fixed::RunContext& context) override {
    bool hold = false;
    {
      std::unique_lock<std::mutex> lock(mutex_);
      calls_.push_back(Invocation{identity, &context, job.projection()});
      if (hold_first_ && calls_.size() == 2 && !entered_) {
        entered_ = true;
        blocked_context_ = &context;
        hold = true;
        changed_.notify_all();
      }
      if (hold) {
        changed_.wait(lock, [this] { return released_; });
        reset_seen_ = context.cancelled();
        changed_.notify_all();
      }
    }
    return delegate_->execute(job, identity, context);
  }

  void hold_first_decode() {
    std::lock_guard<std::mutex> lock(mutex_);
    hold_first_ = true;
  }
  bool wait_entered() {
    std::unique_lock<std::mutex> lock(mutex_);
    return changed_.wait_for(lock, std::chrono::seconds(30), [this] { return entered_; });
  }
  bool entered() {
    std::lock_guard<std::mutex> lock(mutex_);
    return entered_;
  }
  bool wait_reset_seen() {
    std::unique_lock<std::mutex> lock(mutex_);
    return changed_.wait_for(lock, std::chrono::seconds(30), [this] { return reset_seen_; });
  }
  bool wait_context_cancelled() {
    const asr::fixed::RunContext* context = nullptr;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      context = blocked_context_;
    }
    return context != nullptr && context->wait_cancelled_until(
        std::chrono::steady_clock::now() + std::chrono::seconds(30));
  }
  void release() {
    std::lock_guard<std::mutex> lock(mutex_);
    released_ = true;
    changed_.notify_all();
  }
  std::vector<Invocation> snapshot() {
    std::lock_guard<std::mutex> lock(mutex_);
    return calls_;
  }

 private:
  std::shared_ptr<asr::fixed::Backend> delegate_;
  std::mutex mutex_;
  std::condition_variable changed_;
  bool hold_first_, entered_, released_, reset_seen_;
  const asr::fixed::RunContext* blocked_context_ = nullptr;
  std::vector<Invocation> calls_;
};

std::vector<float> ReadWave(const char* path) {
  std::ifstream in(path, std::ios::binary);
  Check(in.is_open(), "waveform open failed");
  std::vector<float> samples;
  unsigned char bytes[4096];
  while (in.read(reinterpret_cast<char*>(bytes), sizeof(bytes)) || in.gcount() != 0) {
    const std::streamsize count = in.gcount();
    Check(count > 0 && count % 4 == 0 && !in.bad(), "malformed waveform");
    for (std::streamsize i = 0; i < count; i += 4) {
      const std::uint32_t bits = std::uint32_t(bytes[i]) |
          (std::uint32_t(bytes[i + 1]) << 8) |
          (std::uint32_t(bytes[i + 2]) << 16) |
          (std::uint32_t(bytes[i + 3]) << 24);
      float sample;
      static_assert(sizeof(sample) == sizeof(bits) &&
                    std::numeric_limits<float>::is_iec559, "need binary32 float");
      std::memcpy(&sample, &bits, sizeof(sample));
      Check(std::isfinite(sample), "nonfinite waveform");
      samples.push_back(sample);
    }
  }
  Check(in.eof() && !samples.empty(), "waveform read failed");
  return samples;
}

void PushBlock(asr::audio::WaveQueue* queue, asr::runtime::InferenceWorker* worker,
               const std::vector<float>& samples, std::size_t first,
               std::size_t count, std::uint64_t epoch) {
  asr::audio::WaveBlock block;
  block.epoch = epoch;
  block.first_model_sample_index = first;
  block.sample_rate_hz = kRate;
  block.samples.assign(samples.begin() + first, samples.begin() + first + count);
  Check(queue->TryPushData(block) == asr::audio::AudioStatus::kOk, "DATA rejected");
  Check(worker->Step() == asr::audio::AudioStatus::kOk, "DATA step failed");
}

struct ReplayResult {
  std::string transcript;
  std::uint64_t chunk;
};

ReplayResult Replay(asr::audio::WaveQueue* queue,
                    asr::runtime::InferenceWorker* worker,
                    const std::vector<float>& samples, std::uint64_t epoch) {
  for (std::size_t first = 0; first < samples.size(); first += kBlock) {
    const std::size_t count = (std::min)(kBlock, samples.size() - first);
    PushBlock(queue, worker, samples, first, count, epoch);
    asr::runtime::InferenceResult partial;
    while (worker->TryPopResult(&partial) == asr::audio::AudioStatus::kOk)
      Check(partial.kind == asr::runtime::InferenceResultKind::kPartial,
            "unexpected result before EOF");
  }
  Check(queue->PublishEof(asr::audio::EndOfInput{epoch, samples.size(), samples.size()}) ==
            asr::audio::AudioStatus::kOk, "EOF rejected");
  Check(worker->Step() == asr::audio::AudioStatus::kOk, "EOF step failed");
  std::string transcript;
  std::uint64_t final_chunk = 0;
  unsigned finals = 0;
  asr::runtime::InferenceResult result;
  while (worker->TryPopResult(&result) == asr::audio::AudioStatus::kOk) {
    if (result.kind == asr::runtime::InferenceResultKind::kPartial) continue;
    Check(result.kind == asr::runtime::InferenceResultKind::kFinal &&
          result.epoch == epoch && result.samples == samples.size() && result.chunk > 0,
          "malformed final result");
    transcript = result.text;
    final_chunk = result.chunk;
    ++finals;
  }
  Check(finals == 1, "expected exactly one final result");
  return ReplayResult{transcript, final_chunk};
}

void CheckCalls(const std::vector<Invocation>& calls) {
  Check(calls.size() >= 2 && calls.size() % 2 == 0,
        "expected exactly two projection nodes per Decode");
  std::uint64_t previous_invocation = 0;
  std::uint64_t expected_chunk_10 = 1;
  std::uint64_t expected_chunk_11 = 1;
  for (std::size_t i = 0; i < calls.size(); i += 2) {
    const Invocation& a = calls[i];
    const Invocation& b = calls[i + 1];
    Check(a.context != nullptr && a.context == b.context,
          "projection calls did not share Decode RunContext");
    Check(a.identity.run.capture_epoch == b.identity.run.capture_epoch &&
          a.identity.run.stream_generation == b.identity.run.stream_generation &&
          a.identity.run.chunk_sequence == b.identity.run.chunk_sequence,
          "projection run identities differ");
    Check(a.identity.run.capture_epoch != 0 && a.identity.run.stream_generation != 0 &&
          a.identity.run.chunk_sequence != 0 && a.identity.invocation_sequence != 0 &&
          b.identity.invocation_sequence > a.identity.invocation_sequence,
          "invalid run identity or invocation ordering");
    Check(a.identity.invocation_sequence > previous_invocation,
          "invocation sequence did not increase globally");
    previous_invocation = a.identity.invocation_sequence;
    Check(b.identity.invocation_sequence > previous_invocation,
          "invocation sequence did not increase globally");
    previous_invocation = b.identity.invocation_sequence;
    if (a.identity.run.capture_epoch == 10) {
      Check(a.identity.run.chunk_sequence == expected_chunk_10++,
            "epoch 10 chunk sequence is not consecutive");
    } else if (a.identity.run.capture_epoch == 11) {
      Check(a.identity.run.chunk_sequence == expected_chunk_11++,
            "epoch 11 chunk sequence is not consecutive");
    }
    Check(a.projection != b.projection, "Decode did not execute two distinct projections");
  }
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 5) {
    std::cerr << "usage: asr-sherpa-fixed-decode-replay ORIGINAL DERIVED TOKENS WAVE.f32le\n";
    return 2;
  }
  try {
    const std::vector<float> samples = ReadWave(argv[4]);
    auto probe = std::make_shared<ProbeBackend>(asr::hal::make_host_projection_backend());
    Check(probe != nullptr, "host projection backend unavailable");
    std::unique_ptr<asr::runtime::InferenceBackend> original =
        asr::runtime::make_sherpa_backend(argv[1], argv[3], nullptr);
    std::unique_ptr<asr::runtime::InferenceBackend> derived =
        asr::runtime::make_sherpa_backend(argv[2], argv[3], probe);
    Check(original && derived, "sherpa backend creation failed");

    asr::audio::WaveQueue original_queue(2, kBlock, 2 * kBlock);
    asr::runtime::InferenceWorker original_worker(original_queue, *original, 8);
    Check(original_worker.Start(1, 1, kRate) == asr::audio::AudioStatus::kOk,
          "original worker start failed");
    const ReplayResult original_replay = Replay(&original_queue, &original_worker, samples, 1);

    // Exercise RESET while an actual sherpa Decode is synchronously in ORT.
    asr::audio::WaveQueue queue(2, kBlock, 2 * kBlock);
    asr::runtime::InferenceWorker worker(queue, *derived, 8);
    Check(worker.Start(10, 20, kRate) == asr::audio::AudioStatus::kOk,
          "derived worker start failed");
    probe->hold_first_decode();
    bool controller_ok = false;
    std::thread controller([&] {
      if (probe->wait_entered() &&
          worker.RequestReset(asr::audio::ResetRequest{10, 77, 1, 0, false}) ==
              asr::audio::AudioStatus::kOk) {
        asr::runtime::InferenceResult none;
        controller_ok = worker.TryPopResult(&none) == asr::audio::AudioStatus::kEmpty &&
                        probe->wait_context_cancelled();
      }
      probe->release();
    });
    bool reset_step_done = false;
    try {
      for (std::size_t first = 0; first < samples.size(); first += kBlock) {
        const std::size_t count = (std::min)(kBlock, samples.size() - first);
        PushBlock(&queue, &worker, samples, first, count, 10);
        if (probe->entered()) {
          reset_step_done = probe->wait_reset_seen();
          break;
        }
      }
    } catch (...) {
      probe->release();
      controller.join();
      throw;
    }
    probe->release();
    controller.join();
    Check(reset_step_done && controller_ok,
          "RESET did not cancel an active Decode without publishing early");
    Check(probe->wait_reset_seen(), "projection did not observe reset cancellation");
    asr::runtime::InferenceResult result;
    unsigned interrupted_count = 0, ack_count = 0;
    bool saw_interrupted = false;
    while (worker.TryPopResult(&result) == asr::audio::AudioStatus::kOk) {
      if (result.kind == asr::runtime::InferenceResultKind::kInterrupted) {
        ++interrupted_count;
        saw_interrupted = true;
      }
      if (result.kind == asr::runtime::InferenceResultKind::kResetAck) {
        Check(saw_interrupted, "RESET ACK preceded INTERRUPTED");
        ++ack_count;
        Check(result.request_id == 77 && result.epoch == 10 && result.generation == 20,
              "RESET ACK identity mismatch");
      }
      Check(result.kind == asr::runtime::InferenceResultKind::kInterrupted ||
            result.kind == asr::runtime::InferenceResultKind::kResetAck,
            "old generation produced a result after RESET");
    }
    Check(interrupted_count == 1 && ack_count == 1, "RESET must publish one INTERRUPTED and ACK");
    Check(worker.Start(11, 21, kRate) == asr::audio::AudioStatus::kOk,
          "fresh generation start failed");
    const ReplayResult derived_replay = Replay(&queue, &worker, samples, 11);
    Check(original_replay.transcript == derived_replay.transcript,
          "original and derived transcripts differ");
    Check(original_replay.chunk == derived_replay.chunk,
          "original and derived final Decode chunks differ");
    const std::vector<Invocation> calls = probe->snapshot();
    CheckCalls(calls);
    for (const Invocation& call : calls) {
      const asr::fixed::RunIdentity id = call.identity.run;
      Check((id.capture_epoch == 10 && id.stream_generation == 20) ||
            (id.capture_epoch == 11 && id.stream_generation == 21),
            "unexpected epoch/generation in projection call");
    }
    std::size_t replay_decode_calls = 0;
    for (std::size_t i = 0; i < calls.size(); i += 2) {
      if (calls[i].identity.run.capture_epoch == 11) ++replay_decode_calls;
    }
    Check(replay_decode_calls == derived_replay.chunk,
          "epoch 11 projection pair count differs from final Decode chunk");
    std::cout << "transcript=" << derived_replay.transcript << "\n"
              << "decode_calls=" << replay_decode_calls << "\n"
              << "PASS sherpa fixed decode\n";
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
  return 0;
}
