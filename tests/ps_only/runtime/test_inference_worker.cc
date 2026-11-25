#include "audio_test_support.h"

#include "asr_fixed_projection_backend.h"
#include "inference_worker.h"
#include "wave_queue.h"

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdlib>
#include <initializer_list>
#include <iostream>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace {
using namespace asr::audio;
using namespace asr::runtime;
const char* const kTest = "M4.S04 InferenceWorker";
typedef std::chrono::steady_clock Clock;

void Check(bool ok, const char* why) {
  audio_test::Check(ok, kTest, why);
}
void Status(AudioStatus got, AudioStatus expected, const char* why) {
  audio_test::CheckStatus(got, expected, kTest, why);
}

WaveBlock Block(std::uint64_t epoch, std::uint64_t first,
                std::initializer_list<float> samples) {
  WaveBlock b = {};
  b.epoch = epoch; b.first_model_sample_index = first;
  b.sample_rate_hz = 16000; b.samples.assign(samples.begin(), samples.end());
  return b;
}
ResetRequest Reset(std::uint64_t epoch, std::uint64_t id,
                   std::uint32_t reason = 1, bool abort = false) {
  ResetRequest r = {};
  r.old_epoch = epoch; r.request_id = id; r.reason = reason; r.abort = abort;
  return r;
}
EndOfInput Eof(std::uint64_t epoch, std::uint64_t samples) {
  EndOfInput e = {};
  e.epoch = epoch; e.total_source_samples = samples;
  e.total_output_samples = samples; return e;
}

class MockBackend : public InferenceBackend {
 public:
  MockBackend() : owner_(), owner_set_(false), created_(false), destroyed_(0),
      feeds_(0), decodes_(0), finishes_(0), texts_(0),
      fail_decode_(false), fail_text_(false), block_decode_(false),
      block_text_(false), block_text_after_first_(false), entered_(false),
      block_destroy_(false), release_(false), feed_samples_(0), decodes_per_feed_(1),
      ready_credits_(0) {}

  bool Create() { Owner(); created_ = true; return true; }
  bool Feed(const float* p, std::size_t n, std::uint32_t rate) {
    Owner(); Check(created_ && p != NULL && n != 0 && rate == 16000,
                   "invalid Feed arguments or stream state");
    ++feeds_; feed_samples_ += n; ready_credits_ += decodes_per_feed_;
    return true;
  }
  bool Ready(bool* ready) { Owner(); *ready = ready_credits_ != 0; return true; }
  bool Decode() {
    Owner(); ++decodes_;
    Gate(block_decode_);
    if (ready_credits_ != 0) --ready_credits_;
    return !fail_decode_;
  }
  bool Finish() { Owner(); ++finishes_; return true; }
  bool Text(std::string* out) {
    Owner(); ++texts_;
    Gate(block_text_ && (!block_text_after_first_ || texts_ > 1));
    if (fail_text_) return false;
    *out = "recognized"; return true;
  }
  void Destroy() noexcept {
    Owner(); ++destroyed_; created_ = false; Gate(block_destroy_);
  }

  void SetFailDecode() { fail_decode_ = true; }
  void SetFailText() { fail_text_ = true; }
  void BlockDecode() { block_decode_ = true; }
  void BlockText() { block_text_ = true; }
  void BlockTextAfterFirst() { block_text_ = true; block_text_after_first_ = true; }
  void BlockDestroy() { block_destroy_ = true; }
  void SetDecodesPerFeed(int n) { decodes_per_feed_ = n; }
  void WaitEntered() {
    std::unique_lock<std::mutex> lock(mu_);
    Check(cv_.wait_for(lock, std::chrono::seconds(3), [this] { return entered_; }),
          "timed out waiting for backend gate");
  }
  void ReleaseGate() {
    std::lock_guard<std::mutex> lock(mu_); release_ = true; cv_.notify_all();
  }
  int destroyed() const { return destroyed_; }
  int feeds() const { return feeds_; }
  int decodes() const { return decodes_; }
  int finishes() const { return finishes_; }
  int texts() const { return texts_; }
  std::size_t feed_samples() const { return feed_samples_; }

 private:
  void Owner() {
    const std::thread::id here = std::this_thread::get_id();
    if (!owner_set_) { owner_ = here; owner_set_ = true; }
    Check(owner_ == here, "backend method called off owner thread");
  }
  void Gate(bool enabled) {
    if (!enabled) return;
    std::unique_lock<std::mutex> lock(mu_);
    entered_ = true; cv_.notify_all();
    cv_.wait(lock, [this] { return release_; });
  }
  std::thread::id owner_; bool owner_set_; bool created_; int destroyed_;
  int feeds_; int decodes_; int finishes_; int texts_;
  bool fail_decode_; bool fail_text_; bool block_decode_; bool block_text_;
  bool block_text_after_first_;
  bool entered_; bool block_destroy_; bool release_; std::size_t feed_samples_;
  int decodes_per_feed_; int ready_credits_;
  std::mutex mu_; std::condition_variable cv_;
};

InferenceResult Pop(InferenceWorker* w) {
  InferenceResult r;
  Status(w->TryPopResult(&r), AudioStatus::kOk, "expected worker result");
  return r;
}
void DrainReset(InferenceWorker* w, MockBackend* b, std::uint64_t epoch,
                std::uint64_t generation, std::uint64_t request_id) {
  InferenceResult r = Pop(w);
  Check(r.kind == InferenceResultKind::kResetAck && r.epoch == epoch &&
        r.generation == generation && r.request_id == request_id,
        "RESET ACK identity mismatch");
  Check(b->destroyed() == 1, "reset did not destroy stream exactly once");
}

void NonemptyEofAndRebind() {
  WaveQueue q(3, 8, 24); MockBackend b; b.SetDecodesPerFeed(2);
  InferenceWorker w(q, b, 4);
  Status(w.Start(1, 1, 16000), AudioStatus::kOk, "initial Start failed");
  Status(w.Start(2, 2, 16000), AudioStatus::kInvalidState,
         "active stream accepted duplicate Start");
  Status(q.TryPushData(Block(1, 0, {1, 2, 3})), AudioStatus::kOk, "DATA push failed");
  Status(w.Step(), AudioStatus::kOk, "DATA Step failed");
  Check(b.feeds() == 1 && b.feed_samples() == 3 && b.decodes() == 2,
        "DATA was not fed and decoded to readiness exhaustion");
  InferenceResult partial = Pop(&w);
  Check(partial.kind == InferenceResultKind::kPartial && partial.epoch == 1 &&
        partial.generation == 1 && partial.chunk == 1 && partial.samples == 3,
        "first partial result counters mismatch");
  InferenceResult partial2 = Pop(&w);
  Check(partial2.kind == InferenceResultKind::kPartial && partial2.chunk == 2 &&
        partial2.samples == 3, "second ready decode was not reported");
  Status(q.PublishEof(Eof(1, 3)), AudioStatus::kOk, "EOF publish failed");
  Status(w.Step(), AudioStatus::kOk, "EOF Step failed");
  // RESET after EOF is still handled for this epoch. Keep the already
  // published final in the result queue while interrupted+ACK consume the
  // two reserved slots (capacity 3 is the specified minimum).
  Status(w.RequestReset(Reset(1, 101, 2)), AudioStatus::kOk,
         "post-EOF RESET was rejected");
  Status(w.Step(), AudioStatus::kOk, "post-EOF RESET Step failed");
  InferenceResult final = Pop(&w);
  Check(final.kind == InferenceResultKind::kFinal && final.chunk == 2 &&
        final.samples == 3 && final.text == "recognized" && b.finishes() == 1 &&
        b.destroyed() == 1, "nonempty EOF did not finish/drain/finalize once");
  InferenceResult interrupted = Pop(&w);
  InferenceResult ack = Pop(&w);
  Check(interrupted.kind == InferenceResultKind::kInterrupted &&
        interrupted.epoch == 1 && ack.kind == InferenceResultKind::kResetAck &&
        ack.request_id == 101,
        "late RESET did not retain final and publish interrupted plus ACK");
  Status(w.Start(1, 2, 16000), AudioStatus::kStale,
         "stale epoch rebind was accepted");
  Status(w.Start(2, 2, 16000), AudioStatus::kOk, "new generation rebind failed");
  Status(q.PublishEof(Eof(2, 0)), AudioStatus::kOk, "empty EOF publish failed");
  Status(w.Step(), AudioStatus::kOk, "empty EOF Step failed");
  InferenceResult empty = Pop(&w);
  Check(empty.kind == InferenceResultKind::kFinal && empty.chunk == 0 &&
        empty.samples == 0 && empty.text.empty() && b.finishes() == 1 &&
        b.texts() == 3 && b.destroyed() == 2,
        "empty EOF must publish empty final without Finish/Text");
}

void PartialOverflowOrder() {
  WaveQueue q(2, 4, 8); MockBackend b; b.SetDecodesPerFeed(3);
  InferenceWorker w(q, b, 4);
  Status(w.Start(20, 3, 16000), AudioStatus::kOk,
         "overflow-order Start failed");
  Status(q.TryPushData(Block(20, 0, {1})), AudioStatus::kOk,
         "first overflow DATA push failed");
  Status(q.TryPushData(Block(20, 1, {2})), AudioStatus::kOk,
         "second overflow DATA push failed");
  Status(w.Step(), AudioStatus::kOk, "first overflow DATA Step failed");
  Status(w.Step(), AudioStatus::kOk, "second overflow DATA Step failed");
  Check(b.decodes() == 6, "finite readiness did not complete six decodes");
  // Two of the four slots are reserved for interrupted and ACK.
  for (std::uint64_t chunk = 5; chunk <= 6; ++chunk) {
    InferenceResult r = Pop(&w);
    Check(r.kind == InferenceResultKind::kPartial && r.chunk == chunk,
          "bounded partial overflow did not retain ascending newest chunks");
  }
  InferenceResult empty;
  Status(w.TryPopResult(&empty), AudioStatus::kEmpty,
         "partials consumed reserved control slots");
  Status(w.RequestReset(Reset(20, 200)), AudioStatus::kOk,
         "overflow-order cleanup RESET rejected");
  Status(w.Step(), AudioStatus::kOk, "overflow-order cleanup failed");
  Check(Pop(&w).kind == InferenceResultKind::kInterrupted,
        "overflow-order cleanup omitted interrupted result");
  Check(Pop(&w).kind == InferenceResultKind::kResetAck,
        "overflow-order cleanup omitted ACK");
}

void ResetDuringBlockedCall(bool at_text) {
  // One pool slot makes lease release observable: after RESET cleanup the
  // next epoch must be able to publish DATA immediately.
  WaveQueue q(1, 8, 8); MockBackend b;
  if (at_text) b.BlockTextAfterFirst(); else b.BlockDecode();
  InferenceWorker w(q, b, 3);
  Status(w.Start(at_text ? 11 : 10, at_text ? 2 : 1, 16000), AudioStatus::kOk,
         "Start for blocked RESET failed");
  const std::uint64_t epoch = at_text ? 11 : 10;
  Status(q.TryPushData(Block(epoch, 0, {0.1f, 0.2f})), AudioStatus::kOk,
         "blocked test DATA push failed");
  if (at_text) Status(q.PublishEof(Eof(epoch, 2)), AudioStatus::kOk,
                      "blocked Text EOF publish failed");
  if (at_text) {
    Status(w.Step(), AudioStatus::kOk, "pre-EOF DATA Step failed");
    InferenceResult partial = Pop(&w);
    Check(partial.kind == InferenceResultKind::kPartial,
          "pre-EOF DATA did not produce its expected partial");
  }
  const std::uint64_t id = at_text ? 711 : 710;
  AudioStatus reset_status = AudioStatus::kInvalidState;
  AudioStatus repeat_status = AudioStatus::kInvalidState;
  std::thread controller([&] {
    b.WaitEntered();
    reset_status = w.RequestReset(Reset(epoch, id, 4));
    // Identical stale control is idempotent and must keep the original ACK id.
    repeat_status = w.RequestReset(Reset(epoch, id, 8));
    b.ReleaseGate();
  });
  // Start, Step, and destruction remain on this owner thread. The controller
  // only submits controls while the synchronous backend call is blocked.
  Status(w.Step(), AudioStatus::kOk, "Step failed while honoring accepted RESET");
  controller.join();
  Status(reset_status, AudioStatus::kOk, "cross-thread RESET rejected");
  Status(repeat_status, AudioStatus::kOk, "repeated RESET rejected");
  InferenceResult r = Pop(&w);
  Check(r.kind == InferenceResultKind::kInterrupted && r.epoch == epoch,
        "blocked operation did not retain interrupted result");
  DrainReset(&w, &b, epoch, at_text ? 2 : 1, id);
  Status(w.RequestReset(Reset(epoch - 1, 1)), AudioStatus::kStale,
         "old epoch RESET was not rejected");
  Status(w.Start(epoch + 1, (at_text ? 2 : 1) + 1, 16000), AudioStatus::kOk,
         "rebind after reset failed");
  Status(q.TryPushData(Block(epoch + 1, 0, {0.3f})), AudioStatus::kOk,
         "RESET cleanup did not return the single DATA lease slot");
}

void BackendFailure() {
  WaveQueue q(2, 8, 16); MockBackend b; b.SetFailDecode();
  InferenceWorker w(q, b, 3);
  Status(w.Start(30, 5, 16000), AudioStatus::kOk, "failure Start failed");
  Status(q.TryPushData(Block(30, 0, {1})), AudioStatus::kOk, "failure DATA push failed");
  Status(w.Step(), AudioStatus::kIoError, "Decode failure did not surface as I/O error");
  InferenceResult r = Pop(&w);
  Check(r.kind == InferenceResultKind::kInterrupted && r.epoch == 30 &&
        b.destroyed() == 1 && b.feeds() == 1,
        "backend failure cleanup/result mismatch");
  Status(w.RequestReset(Reset(30, 900)), AudioStatus::kStale,
         "failed epoch accepted a late RESET");
}

void ResetDuringDestroyAfterFinal() {
  WaveQueue q(1, 4, 4); MockBackend b; b.BlockDestroy();
  InferenceWorker w(q, b, 3);
  Status(w.Start(41, 8, 16000), AudioStatus::kOk,
         "blocked Destroy Start failed");
  Status(q.PublishEof(Eof(41, 0)), AudioStatus::kOk,
         "blocked Destroy EOF publish failed");
  AudioStatus reset_status = AudioStatus::kInvalidState;
  std::thread controller([&] {
    b.WaitEntered();
    reset_status = w.RequestReset(Reset(41, 410));
    b.ReleaseGate();
  });
  // Empty final is published before Destroy. The accepted control must be
  // processed before this same owner Step returns.
  Status(w.Step(), AudioStatus::kOk,
         "RESET during terminal Destroy was not completed in the same Step");
  controller.join();
  Status(reset_status, AudioStatus::kOk,
         "RESET during terminal Destroy was rejected");
  InferenceResult final = Pop(&w);
  InferenceResult interrupted = Pop(&w);
  InferenceResult ack = Pop(&w);
  Check(final.kind == InferenceResultKind::kFinal &&
        interrupted.kind == InferenceResultKind::kInterrupted &&
        ack.kind == InferenceResultKind::kResetAck && ack.request_id == 410 &&
        b.destroyed() == 1,
        "Destroy race did not retain final and publish interruption/ACK");
}

void BackendTerminalFailure() {
  WaveQueue q(2, 8, 16); MockBackend b;
  b.SetDecodesPerFeed(0);  // Feed succeeds without a ready partial decode.
  b.SetFailText();
  InferenceWorker w(q, b, 3);
  Status(w.Start(31, 6, 16000), AudioStatus::kOk,
         "terminal failure Start failed");
  Status(q.TryPushData(Block(31, 0, {1, 2})), AudioStatus::kOk,
         "terminal failure DATA push failed");
  Status(w.Step(), AudioStatus::kOk, "zero-ready DATA Step failed");
  Check(b.feeds() == 1 && b.decodes() == 0,
        "zero-ready Feed unexpectedly decoded");
  Status(q.PublishEof(Eof(31, 2)), AudioStatus::kOk,
         "terminal failure EOF publish failed");
  Status(w.Step(), AudioStatus::kIoError,
         "Text failure did not terminate the stream");
  InferenceResult r = Pop(&w);
  Check(r.kind == InferenceResultKind::kInterrupted && r.epoch == 31 &&
        b.finishes() == 1 && b.texts() == 1 && b.destroyed() == 1,
        "terminal Text failure cleanup/result mismatch");
}

void MinimumCapacityLateReset() {
  WaveQueue q(1, 4, 4); MockBackend b; InferenceWorker w(q, b, 3);
  Status(w.Start(40, 7, 16000), AudioStatus::kOk,
         "minimum capacity Start failed");
  Status(q.PublishEof(Eof(40, 0)), AudioStatus::kOk,
         "minimum capacity EOF publish failed");
  Status(w.Step(), AudioStatus::kOk, "minimum capacity final Step failed");
  Status(w.RequestReset(Reset(40, 400)), AudioStatus::kOk,
         "minimum capacity late RESET rejected");
  Status(w.Step(), AudioStatus::kOk,
         "minimum capacity late RESET handling failed");
  InferenceResult final = Pop(&w);
  InferenceResult interrupted = Pop(&w);
  InferenceResult ack = Pop(&w);
  Check(final.kind == InferenceResultKind::kFinal &&
        interrupted.kind == InferenceResultKind::kInterrupted &&
        ack.kind == InferenceResultKind::kResetAck && ack.request_id == 400,
        "capacity 3 did not retain final, interrupted, and ACK");
}

void RunContextWaitSemantics() {
  typedef std::chrono::steady_clock Clock;
  asr::fixed::RunContext before({51, 9, 0});
  Check(before.identity().capture_epoch == 51 &&
        before.identity().stream_generation == 9 &&
        before.identity().chunk_sequence == 0,
        "RunContext identity was not retained");
  before.cancel();
  before.cancel();
  Check(before.cancelled() &&
        before.wait_cancelled_until(Clock::now() + std::chrono::milliseconds(1)),
        "pre-cancel or repeated cancel was not observable");

  asr::fixed::RunContext timed({52, 10, 4});
  Check(!timed.wait_cancelled_until(Clock::now() + std::chrono::milliseconds(20)),
        "uncancelled wait did not report timeout");
  timed.cancel();
  Check(timed.wait_cancelled_until(Clock::now() + std::chrono::milliseconds(20)),
        "timeout incorrectly prevented a later cancellation");

  asr::fixed::RunContext shared({53, 11, 7});
  std::mutex mu;
  std::condition_variable cv;
  int ready = 0;
  int finished = 0;
  bool woke[2] = {false, false};
  std::thread waiters[2];
  for (int i = 0; i != 2; ++i) {
    waiters[i] = std::thread([&, i] {
      {
        std::lock_guard<std::mutex> lock(mu);
        ++ready;
        cv.notify_all();
      }
      woke[i] = shared.wait_cancelled_until(Clock::now() + std::chrono::seconds(5));
      std::lock_guard<std::mutex> lock(mu);
      ++finished;
      cv.notify_all();
    });
  }
  {
    std::unique_lock<std::mutex> lock(mu);
    Check(cv.wait_for(lock, std::chrono::seconds(2), [&] { return ready == 2; }),
          "both RunContext waiters did not reach barrier");
    // Give both announced waiters time to park and check that neither returns
    // before cancellation. Predicate waits can otherwise return true even
    // with a missing notification when they recheck at their own deadline.
    Check(!cv.wait_for(lock, std::chrono::milliseconds(50), [&] { return finished != 0; }),
          "a RunContext waiter completed before cancellation");
  }
  shared.cancel();
  bool both_notified = false;
  {
    std::unique_lock<std::mutex> lock(mu);
    both_notified = cv.wait_for(lock, std::chrono::seconds(2), [&] { return finished == 2; });
  }
  waiters[0].join();
  waiters[1].join();
  Check(both_notified && woke[0] && woke[1], "cancel did not wake all RunContext waiters");
}

class RunContextBackend : public InferenceBackend {
 public:
  RunContextBackend() : seen_epoch_(0), seen_generation_(0), seen_chunk_(0),
      identities_(), ready_credits_(0), created_(false), destroy_count_(0),
      cancel_gate_(false), entered_(false), cancel_observed_(false), release_(false),
      throw_after_release_(false) {}
  bool Create() { created_ = true; return true; }
  bool Feed(const float*, std::size_t, std::uint32_t) {
    if (!created_) return false;
    ++ready_credits_;
    return true;
  }
  bool Ready(bool* ready) { *ready = ready_credits_ != 0; return true; }
  bool Decode() { Check(false, "worker bypassed DecodeRun"); return false; }
  bool DecodeRun(const std::shared_ptr<asr::fixed::RunContext>& context) {
    const asr::fixed::RunIdentity id = context->identity();
    seen_epoch_ = id.capture_epoch;
    seen_generation_ = id.stream_generation;
    seen_chunk_ = id.chunk_sequence;
    identities_.push_back(id);
    if (ready_credits_ != 0) --ready_credits_;
    if (!cancel_gate_) return true;
    {
      std::lock_guard<std::mutex> lock(mu_);
      entered_ = true;
      cv_.notify_all();
    }
    const bool observed = context->wait_cancelled_until(
        Clock::now() + std::chrono::seconds(5));
    {
      std::unique_lock<std::mutex> lock(mu_);
      cancel_observed_ = observed;
      cv_.notify_all();
      cv_.wait(lock, [this] { return release_; });
    }
    if (throw_after_release_) throw std::runtime_error("controlled DecodeRun exception");
    return !observed;
  }
  bool Finish() { return true; }
  bool Text(std::string* text) { *text = "context"; return true; }
  void Destroy() noexcept { ++destroy_count_; created_ = false; }
  void EnableCancelGate(bool throw_after_release = false) {
    cancel_gate_ = true; throw_after_release_ = throw_after_release;
  }
  bool WaitEntered() {
    std::unique_lock<std::mutex> lock(mu_);
    return cv_.wait_for(lock, std::chrono::seconds(3), [this] { return entered_; });
  }
  bool WaitCancelObserved() {
    std::unique_lock<std::mutex> lock(mu_);
    return cv_.wait_for(lock, std::chrono::seconds(3), [this] { return cancel_observed_; });
  }
  void Release() { std::lock_guard<std::mutex> lock(mu_); release_ = true; cv_.notify_all(); }
  bool cancel_observed() const { return cancel_observed_; }
  int destroy_count() const { return destroy_count_; }
  std::uint64_t seen_epoch_, seen_generation_, seen_chunk_;
  std::vector<asr::fixed::RunIdentity> identities_;
  int ready_credits_;
 private:
  bool created_; int destroy_count_; bool cancel_gate_; bool entered_;
  bool cancel_observed_; bool release_; bool throw_after_release_;
  std::mutex mu_; std::condition_variable cv_;
};

void WorkerRunContextIdentityAndResetDrain(bool throw_after_release) {
  WaveQueue q(1, 8, 8);
  RunContextBackend b;
  b.EnableCancelGate(throw_after_release);
  InferenceWorker w(q, b, 4);
  const std::uint64_t epoch = throw_after_release ? 62 : 61;
  const std::uint64_t generation = throw_after_release ? 13 : 12;
  Status(w.Start(epoch, generation, 16000), AudioStatus::kOk,
         "RunContext Start failed");
  Status(q.TryPushData(Block(epoch, 0, {0.4f})), AudioStatus::kOk,
         "RunContext DATA push failed");
  AudioStatus reset_status = AudioStatus::kInvalidState;
  bool held_no_ack = false;
  // The backend wait itself is bounded. Always release its second gate on all
  // controller outcomes so a failed assertion cannot strand the owner thread.
  std::thread controller([&] {
    if (b.WaitEntered()) {
      reset_status = w.RequestReset(Reset(epoch, 610 + (throw_after_release ? 1 : 0)));
      if (reset_status == AudioStatus::kOk && b.WaitCancelObserved()) {
        held_no_ack = b.cancel_observed() && b.destroy_count() == 0;
        InferenceResult none;
        held_no_ack = held_no_ack && w.TryPopResult(&none) == AudioStatus::kEmpty;
      }
    }
    b.Release();
  });
  const AudioStatus stepped = w.Step();
  controller.join();
  Status(stepped, AudioStatus::kOk, "Step failed after controlled RunContext wake");
  Status(reset_status, AudioStatus::kOk, "RESET was not accepted");
  Check(held_no_ack && b.cancel_observed(),
        "RESET gate did not hold backend resources before ACK/Destroy");
  Check(b.seen_epoch_ == epoch && b.seen_generation_ == generation &&
        b.seen_chunk_ == 1,
        "DecodeRun context identity did not match epoch/generation/next chunk");
  InferenceResult interrupted = Pop(&w);
  InferenceResult ack = Pop(&w);
  Check(interrupted.kind == InferenceResultKind::kInterrupted &&
        ack.kind == InferenceResultKind::kResetAck &&
        ack.epoch == epoch && ack.generation == generation && ack.chunk == 0 &&
        ack.request_id == 610 + (throw_after_release ? 1 : 0) &&
        b.destroy_count() == 1,
        "RESET did not publish exactly the expected ACK after backend return");
  InferenceResult none;
  Status(w.TryPopResult(&none), AudioStatus::kEmpty, "unexpected result after RESET ACK");
}

void WorkerRunContextChunkAndGeneration() {
  WaveQueue q(2, 8, 16);
  RunContextBackend b;
  InferenceWorker w(q, b, 8);
  Status(w.Start(70, 20, 16000), AudioStatus::kOk,
         "identity generation 20 Start failed");
  Status(q.TryPushData(Block(70, 0, {0.1f})), AudioStatus::kOk,
         "identity chunk one DATA push failed");
  Status(q.TryPushData(Block(70, 1, {0.2f})), AudioStatus::kOk,
         "identity chunk two DATA push failed");
  Status(w.Step(), AudioStatus::kOk, "identity chunk one Step failed");
  Status(w.Step(), AudioStatus::kOk, "identity chunk two Step failed");
  Check(b.identities_.size() == 2 &&
        b.identities_[0].capture_epoch == 70 &&
        b.identities_[0].stream_generation == 20 &&
        b.identities_[0].chunk_sequence == 1 &&
        b.identities_[1].capture_epoch == 70 &&
        b.identities_[1].stream_generation == 20 &&
        b.identities_[1].chunk_sequence == 2,
        "each DecodeRun did not receive its own next chunk identity");
  Status(q.PublishEof(Eof(70, 2)), AudioStatus::kOk,
         "identity generation 20 EOF publish failed");
  Status(w.Step(), AudioStatus::kOk, "identity generation 20 EOF Step failed");
  while (true) {
    InferenceResult result;
    const AudioStatus status = w.TryPopResult(&result);
    if (status == AudioStatus::kEmpty) break;
    Status(status, AudioStatus::kOk, "could not drain generation 20 results");
  }
  Status(w.Start(71, 21, 16000), AudioStatus::kOk,
         "identity generation 21 Start failed");
  Status(q.TryPushData(Block(71, 0, {0.3f})), AudioStatus::kOk,
         "identity generation 21 DATA push failed");
  Status(w.Step(), AudioStatus::kOk, "identity generation 21 Step failed");
  Check(b.identities_.size() == 3 &&
        b.identities_[2].capture_epoch == 71 &&
        b.identities_[2].stream_generation == 21 &&
        b.identities_[2].chunk_sequence == 1,
        "new generation did not receive a fresh chunk identity");
  Status(w.RequestReset(Reset(71, 710)), AudioStatus::kOk,
         "identity generation 21 RESET rejected");
  Status(w.Step(), AudioStatus::kOk, "identity generation 21 RESET Step failed");
  (void)Pop(&w);
  (void)Pop(&w);
}

}  // namespace

int main() {
  NonemptyEofAndRebind();
  PartialOverflowOrder();
  ResetDuringBlockedCall(false);
  ResetDuringBlockedCall(true);
  BackendFailure();
  BackendTerminalFailure();
  ResetDuringDestroyAfterFinal();
  MinimumCapacityLateReset();
  RunContextWaitSemantics();
  WorkerRunContextIdentityAndResetDrain(false);
  WorkerRunContextIdentityAndResetDrain(true);
  WorkerRunContextChunkAndGeneration();
  std::cout << "PASS inference worker ALL\n";
  return 0;
}
