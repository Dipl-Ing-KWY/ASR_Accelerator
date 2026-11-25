#include "inference_worker.h"

#include <limits>
#include <stdexcept>
#include <utility>

namespace asr {
namespace runtime {
namespace {

InferenceResult MakeResult(InferenceResultKind kind, std::uint64_t epoch,
                           std::uint64_t generation, std::uint64_t chunk,
                           std::uint64_t samples, std::uint64_t request_id,
                           std::string text) {
  InferenceResult result;
  result.kind = kind;
  result.epoch = epoch;
  result.generation = generation;
  result.chunk = chunk;
  result.samples = samples;
  result.request_id = request_id;
  result.text = std::move(text);
  return result;
}

}  // namespace

InferenceWorker::InferenceWorker(audio::WaveQueue& queue,
                                 InferenceBackend& backend,
                                 std::size_t result_capacity)
    : queue_(queue),
      backend_(backend),
      result_capacity_(result_capacity),
      mutex_(),
      results_(),
      owner_(),
      owner_set_(false),
      active_(false),
      stream_created_(false),
      reset_pending_(false),
      interrupted_published_(false),
      failed_epoch_(0),
      reset_ack_epoch_(0),
      reset_(),
      epoch_(0),
      generation_(0),
      rate_(0),
      chunk_(0),
      samples_(0) {
  if (result_capacity_ < 3)
    throw std::invalid_argument("InferenceWorker result capacity must be >= 3");
  results_.reserve(result_capacity_);
}

InferenceWorker::~InferenceWorker() {
  // Destruction is part of the owner-thread contract. Never call the backend
  // from an arbitrary thread: callers must finish or reset the stream first.
  if (IsOwner() && stream_created_) {
    backend_.Destroy();
    stream_created_ = false;
  }
}

bool InferenceWorker::IsOwner() const noexcept {
  return owner_set_ && owner_ == std::this_thread::get_id();
}

bool InferenceWorker::ResetAccepted() const noexcept {
  std::lock_guard<std::mutex> lock(mutex_);
  return reset_pending_;
}

bool InferenceWorker::Publish(InferenceResult result) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (reset_pending_ && result.epoch == reset_.old_epoch &&
      result.kind != InferenceResultKind::kInterrupted &&
      result.kind != InferenceResultKind::kResetAck) {
    return false;
  }
  if (results_.size() < result_capacity_) {
    results_.push_back(std::move(result));
    return true;
  }
  for (std::vector<InferenceResult>::iterator it = results_.begin();
       it != results_.end(); ++it) {
    if (it->kind == InferenceResultKind::kPartial) {
      results_.erase(it);
      results_.push_back(std::move(result));
      return true;
    }
  }
  return false;
}

bool InferenceWorker::PublishPartial(std::string text) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (reset_pending_) return false;
  if (chunk_ == (std::numeric_limits<std::uint64_t>::max)()) return false;
  ++chunk_;
  InferenceResult result = MakeResult(InferenceResultKind::kPartial, epoch_,
                                      generation_, chunk_, samples_, 0,
                                      std::move(text));
  const std::size_t partial_limit = result_capacity_ - 2U;
  if (results_.size() >= partial_limit) {
    for (std::vector<InferenceResult>::iterator it = results_.begin();
         it != results_.end(); ++it) {
      if (it->kind == InferenceResultKind::kPartial) {
        results_.erase(it);  // append the newest chunk to preserve order.
        break;
      }
    }
  }
  if (results_.size() >= partial_limit) return true;  // counted, dropped.
  results_.push_back(std::move(result));
  return true;
}

void InferenceWorker::PublishInterrupted() {
  std::uint64_t request_id = 0;
  {
    std::lock_guard<std::mutex> lock(mutex_);
    if (interrupted_published_) return;
    if (reset_pending_) request_id = reset_.request_id;
  }
  InferenceResult marker = MakeResult(
      InferenceResultKind::kInterrupted, epoch_, generation_, chunk_, samples_,
      request_id, std::string());
  if (Publish(std::move(marker))) {
    std::lock_guard<std::mutex> lock(mutex_);
    interrupted_published_ = true;
  }
}

audio::AudioStatus InferenceWorker::Start(std::uint64_t epoch,
                                          std::uint64_t generation,
                                          std::uint32_t rate) {
  if (!owner_set_) {
    owner_ = std::this_thread::get_id();
    owner_set_ = true;
  }
  if (!IsOwner()) return audio::AudioStatus::kInvalidState;
  if (epoch == 0 || generation == 0 || rate == 0)
    return audio::AudioStatus::kInvalidArgument;
  {
    std::lock_guard<std::mutex> lock(mutex_);
    if (active_ || stream_created_ || reset_pending_ || !results_.empty())
      return audio::AudioStatus::kInvalidState;
    if ((epoch_ != 0 && epoch <= epoch_) ||
        (generation_ != 0 && generation <= generation_))
      return audio::AudioStatus::kStale;
  }
  bool created = false;
  try {
    created = backend_.Create();
  } catch (...) {
    return audio::AudioStatus::kIoError;
  }
  if (!created) return audio::AudioStatus::kIoError;
  audio::AudioStatus bind_status = audio::AudioStatus::kOk;
  {
    std::lock_guard<std::mutex> lock(mutex_);
    if (active_ || stream_created_ || reset_pending_ || !results_.empty()) {
      bind_status = audio::AudioStatus::kInvalidState;
    } else if ((epoch_ != 0 && epoch <= epoch_) ||
        (generation_ != 0 && generation <= generation_)) {
      bind_status = audio::AudioStatus::kStale;
    } else {
      bind_status = queue_.Bind(epoch, rate);
      if (bind_status == audio::AudioStatus::kOk) {
        epoch_ = epoch;
        generation_ = generation;
        rate_ = rate;
        chunk_ = 0;
        samples_ = 0;
        interrupted_published_ = false;
        active_ = true;
        stream_created_ = true;
      }
    }
  }
  if (bind_status != audio::AudioStatus::kOk) {
    backend_.Destroy();
    return bind_status;
  }
  return audio::AudioStatus::kOk;
}

audio::AudioStatus InferenceWorker::RequestReset(
    const audio::ResetRequest& request) {
  if (request.old_epoch == 0)
    return audio::AudioStatus::kInvalidArgument;
  std::lock_guard<std::mutex> lock(mutex_);
  if (request.old_epoch != epoch_) return audio::AudioStatus::kStale;
  if (request.old_epoch == failed_epoch_)
    return audio::AudioStatus::kStale;
  if (request.old_epoch == reset_ack_epoch_)
    return queue_.RequestReset(request);
  if (reset_pending_) {
    if (reset_.old_epoch != request.old_epoch)
      return audio::AudioStatus::kStale;
    // The first request_id owns the ACK; WaveQueue merges the reason bits.
    return queue_.RequestReset(request);
  }
  const audio::AudioStatus status = queue_.RequestReset(request);
  if (status != audio::AudioStatus::kOk) return status;
  reset_ = request;
  reset_pending_ = true;  // publication edge: serialized with Publish().
  if (run_context_) run_context_->cancel();
  return audio::AudioStatus::kOk;
}

audio::AudioStatus InferenceWorker::TryPopResult(InferenceResult* output) {
  if (output == nullptr) return audio::AudioStatus::kInvalidArgument;
  std::lock_guard<std::mutex> lock(mutex_);
  if (results_.empty()) return audio::AudioStatus::kEmpty;
  *output = std::move(results_.front());
  results_.erase(results_.begin());
  return audio::AudioStatus::kOk;
}

audio::AudioStatus InferenceWorker::HandleReset(audio::WaveLease* lease) {
  if (lease) lease->Release();
  audio::ResetRequest accepted;
  {
    std::lock_guard<std::mutex> lock(mutex_);
    accepted = reset_;
  }
  if (stream_created_) {
    backend_.Destroy();
    stream_created_ = false;
  }
  active_ = false;
  audio::AudioEvent pending;
  queue_.TryPop(&pending);  // retire WaveQueue's independently queued RESET.
  pending.data.Release();
  PublishInterrupted();
  InferenceResult ack = MakeResult(InferenceResultKind::kResetAck, epoch_,
                                   generation_, chunk_, samples_,
                                   accepted.request_id, std::string());
  Publish(std::move(ack));
  {
    std::lock_guard<std::mutex> lock(mutex_);
    reset_pending_ = false;
    reset_ack_epoch_ = epoch_;
  }
  return audio::AudioStatus::kOk;
}

audio::AudioStatus InferenceWorker::FailStream(audio::WaveLease* lease) {
  if (ResetAccepted()) return HandleReset(lease);
  if (lease) lease->Release();
  if (stream_created_) {
    backend_.Destroy();
    stream_created_ = false;
  }
  audio::AudioStatus invalidate_status = audio::AudioStatus::kInvalidState;
  audio::ResetRequest invalidate;
  invalidate.old_epoch = epoch_;
  invalidate.request_id = 0;
  invalidate.reason = 0;
  invalidate.auxiliary_reasons = 0;
  invalidate.abort = true;
  bool reset_won = false;
  {
    std::lock_guard<std::mutex> lock(mutex_);
    active_ = false;
    if (reset_pending_) {
      reset_won = true;
    } else {
      invalidate_status = queue_.RequestReset(invalidate);
      failed_epoch_ = epoch_;
    }
  }
  if (reset_won) return HandleReset(nullptr);
  if (invalidate_status == audio::AudioStatus::kOk) {
    audio::AudioEvent discarded;
    queue_.TryPop(&discarded);
  }
  PublishInterrupted();
  return audio::AudioStatus::kIoError;
}

audio::AudioStatus InferenceWorker::ProcessReady() {
  for (;;) {
    if (ResetAccepted()) return audio::AudioStatus::kOk;
    bool ready = false;
    bool ok = false;
    try { ok = backend_.Ready(&ready); } catch (...) { return audio::AudioStatus::kIoError; }
    if (ResetAccepted()) return audio::AudioStatus::kOk;
    if (!ok) return audio::AudioStatus::kIoError;
    if (!ready) return audio::AudioStatus::kOk;
    if (chunk_ == (std::numeric_limits<std::uint64_t>::max)())
      return audio::AudioStatus::kIoError;
    std::shared_ptr<fixed::RunContext> run;
    try {
      fixed::RunIdentity identity = {epoch_, generation_, chunk_ + 1U};
      run = std::make_shared<fixed::RunContext>(identity);
    } catch (...) {
      return audio::AudioStatus::kIoError;
    }
    {
      std::lock_guard<std::mutex> lock(mutex_);
      if (reset_pending_) return audio::AudioStatus::kOk;
      run_context_ = run;
    }
    bool decode_ok = false;
    bool decode_threw = false;
    try { decode_ok = backend_.DecodeRun(run); } catch (...) { decode_threw = true; }
    {
      std::lock_guard<std::mutex> lock(mutex_);
      run_context_.reset();
    }
    if (ResetAccepted()) return audio::AudioStatus::kOk;
    if (decode_threw || !decode_ok)
      return audio::AudioStatus::kIoError;
    std::string text;
    try { ok = backend_.Text(&text); } catch (...) { return audio::AudioStatus::kIoError; }
    if (ResetAccepted()) return audio::AudioStatus::kOk;
    if (!ok) return audio::AudioStatus::kIoError;
    if (!PublishPartial(std::move(text)))
      return ResetAccepted() ? audio::AudioStatus::kOk : audio::AudioStatus::kIoError;
  }
}

audio::AudioStatus InferenceWorker::Step() {
  if (!IsOwner()) return audio::AudioStatus::kInvalidState;
  if (ResetAccepted()) return HandleReset(nullptr);
  if (!active_) return audio::AudioStatus::kInvalidState;
  audio::AudioEvent event;
  const audio::AudioStatus pop_status = queue_.TryPop(&event);
  if (pop_status == audio::AudioStatus::kEmpty) return pop_status;
  if (pop_status != audio::AudioStatus::kOk) return pop_status;
  if (event.kind == audio::EventKind::kReset ||
      event.kind == audio::EventKind::kAbort) return HandleReset(&event.data);
  if (ResetAccepted()) return HandleReset(&event.data);
  if (event.kind == audio::EventKind::kData) {
    audio::WaveLease& lease = event.data;
    if (lease.epoch() != epoch_ || lease.sample_rate_hz() != rate_ ||
        lease.first_model_sample_index() != samples_ ||
        lease.size() == 0 || lease.size() >
            (std::numeric_limits<std::uint64_t>::max)() - samples_)
      return FailStream(&lease);
    const std::size_t fed_samples = lease.size();
    bool ok = false;
    try { ok = backend_.Feed(lease.data(), lease.size(), rate_); }
    catch (...) { return FailStream(&lease); }
    lease.Release();
    if (ResetAccepted()) return HandleReset(nullptr);
    if (!ok) return FailStream(nullptr);
    samples_ += static_cast<std::uint64_t>(fed_samples);
    const audio::AudioStatus ready_status = ProcessReady();
    if (ResetAccepted()) return HandleReset(nullptr);
    if (ready_status != audio::AudioStatus::kOk) return FailStream(nullptr);
    return audio::AudioStatus::kOk;
  }
  if (event.kind == audio::EventKind::kEof) {
    if (event.eof.epoch != epoch_ || event.eof.total_output_samples != samples_ ||
        ((event.eof.total_source_samples == 0) != (samples_ == 0)))
      return FailStream(nullptr);
    if (samples_ == 0) {
      if (!Publish(MakeResult(InferenceResultKind::kFinal, epoch_, generation_,
                              0, 0, 0, std::string()))) {
        if (ResetAccepted()) return HandleReset(nullptr);
        return FailStream(nullptr);
      }
      backend_.Destroy();
      stream_created_ = false;
      active_ = false;
      if (ResetAccepted()) return HandleReset(nullptr);
      return audio::AudioStatus::kOk;
    }
    bool ok = false;
    try { ok = backend_.Finish(); } catch (...) { return FailStream(nullptr); }
    if (ResetAccepted()) return HandleReset(nullptr);
    if (!ok) return FailStream(nullptr);
    const audio::AudioStatus drain = ProcessReady();
    if (ResetAccepted()) return HandleReset(nullptr);
    if (drain != audio::AudioStatus::kOk) return FailStream(nullptr);
    std::string text;
    try { ok = backend_.Text(&text); } catch (...) { return FailStream(nullptr); }
    if (ResetAccepted()) return HandleReset(nullptr);
    if (!ok) return FailStream(nullptr);
    if (!Publish(MakeResult(InferenceResultKind::kFinal, epoch_, generation_,
                            chunk_, samples_, 0, std::move(text)))) {
      if (ResetAccepted()) return HandleReset(nullptr);
      return FailStream(nullptr);
    }
    backend_.Destroy();
    stream_created_ = false;
    active_ = false;
    if (ResetAccepted()) return HandleReset(nullptr);
    return audio::AudioStatus::kOk;
  }
  return audio::AudioStatus::kInvalidState;
}

}  // namespace runtime
}  // namespace asr
