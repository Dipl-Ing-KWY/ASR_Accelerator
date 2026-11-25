#include "audio_test_support.h"

#include "wave_queue.h"

#include <atomic>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <memory>
#include <thread>
#include <vector>

namespace {
using namespace asr::audio;
const char* const kTest = "M2.S04 WaveQueue";
typedef std::chrono::steady_clock Clock;

WaveBlock Block(std::uint64_t epoch, std::uint64_t first,
                std::initializer_list<float> samples,
                std::uint32_t rate = 16000) {
  WaveBlock block = {};
  block.epoch = epoch;
  block.first_model_sample_index = first;
  block.sample_rate_hz = rate;
  block.samples.assign(samples.begin(), samples.end());
  return block;
}

ResetRequest Reset(std::uint64_t epoch, std::uint64_t id,
                   std::uint32_t reason, std::uint32_t auxiliary = 0,
                   bool abort = false) {
  ResetRequest request = {};
  request.old_epoch = epoch;
  request.request_id = id;
  request.reason = reason;
  request.auxiliary_reasons = auxiliary;
  request.abort = abort;
  return request;
}

AudioEvent Pop(WaveQueue* queue) {
  AudioEvent event;
  audio_test::CheckStatus(queue->TryPop(&event), AudioStatus::kOk, kTest,
                          "expected queue event not available");
  return event;
}

void CheckData(const AudioEvent& event, std::uint64_t epoch,
               std::uint64_t first, const std::vector<float>& samples) {
  audio_test::Check(event.kind == EventKind::kData &&
                        event.data.epoch() == epoch &&
                        event.data.first_model_sample_index() == first &&
                        event.data.sample_rate_hz() == 16000 &&
                        event.data.size() == samples.size(),
                    kTest, "DATA identity or size mismatch");
  for (std::size_t i = 0; i < samples.size(); ++i)
    audio_test::Check(event.data.data()[i] == samples[i], kTest,
                      "DATA payload changed after publication");
}

void CheckDualCapacity() {
  // The independent sample limit must reject a block even with free slots.
  WaveQueue samples_limited(4, 4, 5);
  audio_test::CheckStatus(samples_limited.Bind(1, 16000), AudioStatus::kOk,
                          kTest, "sample-limit queue bind failed");
  audio_test::CheckStatus(samples_limited.TryPushData(Block(1, 0, {1, 2, 3, 4})),
                          AudioStatus::kOk, kTest, "first sample-limited block failed");
  audio_test::CheckStatus(samples_limited.TryPushData(Block(1, 4, {5, 6})),
                          AudioStatus::kFull, kTest,
                          "queued-sample capacity was not enforced");
  AudioEvent first = Pop(&samples_limited);
  CheckData(first, 1, 0, std::vector<float>{1, 2, 3, 4});
  // Pop releases queued-sample capacity but the lease still owns one pool slot.
  audio_test::CheckStatus(samples_limited.TryPushData(Block(1, 4, {5, 6})),
                          AudioStatus::kOk, kTest,
                          "pop did not release queued-sample capacity/index");
  first.data.Release();
  AudioEvent second = Pop(&samples_limited);
  CheckData(second, 1, 4, std::vector<float>{5, 6});
  second.data.Release();

  // The sample limit can fill while pool slots remain. A timed producer must
  // wait without spinning and must wake when a consumer pops DATA.
  WaveQueue sample_wait(3, 4, 4);
  audio_test::CheckStatus(sample_wait.Bind(3, 16000), AudioStatus::kOk, kTest,
                          "sample-wait queue bind failed");
  audio_test::CheckStatus(sample_wait.TryPushData(Block(3, 0, {1, 2, 3, 4})),
                          AudioStatus::kOk, kTest, "sample-wait fill failed");
  const Clock::time_point wall_start = Clock::now();
  audio_test::CheckStatus(sample_wait.PushDataUntil(
                              Block(3, 4, {5, 6}),
                              wall_start + std::chrono::milliseconds(250)),
                          AudioStatus::kTimeout, kTest,
                          "full sample capacity did not time out");
  const double wall_ms = std::chrono::duration<double, std::milli>(
      Clock::now() - wall_start).count();
  audio_test::Check(wall_ms >= 150.0, kTest,
                    "timed push returned before its bounded wait deadline");

  std::atomic<bool> producer_entered(false);
  AudioStatus producer_status = AudioStatus::kInvalidState;
  std::thread producer([&]() {
    producer_entered.store(true, std::memory_order_release);
    producer_status = sample_wait.PushDataUntil(
        Block(3, 4, {5, 6}), Clock::now() + std::chrono::seconds(2));
  });
  const Clock::time_point producer_deadline = Clock::now() + std::chrono::seconds(1);
  while (!producer_entered.load(std::memory_order_acquire) &&
         Clock::now() < producer_deadline)
    std::this_thread::yield();
  audio_test::Check(producer_entered.load(std::memory_order_acquire), kTest,
                    "sample-capacity producer did not start");
  AudioEvent sample_waited = Pop(&sample_wait);
  CheckData(sample_waited, 3, 0, std::vector<float>{1, 2, 3, 4});
  producer.join();
  audio_test::CheckStatus(producer_status, AudioStatus::kOk, kTest,
                          "consumer pop did not wake timed producer");
  sample_waited.data.Release();
  sample_waited = Pop(&sample_wait);
  CheckData(sample_waited, 3, 4, std::vector<float>{5, 6});
  sample_waited.data.Release();

  // The separate block-slot limit counts both queued and consumer-owned data.
  WaveQueue slots_limited(2, 4, 100);
  audio_test::CheckStatus(slots_limited.Bind(2, 16000), AudioStatus::kOk,
                          kTest, "slot-limit queue bind failed");
  audio_test::CheckStatus(slots_limited.TryPushData(Block(2, 0, {1, 2, 3})),
                          AudioStatus::kOk, kTest, "first slot block failed");
  audio_test::CheckStatus(slots_limited.TryPushData(Block(2, 3, {4, 5, 6})),
                          AudioStatus::kOk, kTest, "second slot block failed");
  AudioEvent owned = Pop(&slots_limited);
  audio_test::CheckStatus(slots_limited.TryPushData(Block(2, 6, {7})),
                          AudioStatus::kFull, kTest,
                          "consumer-owned lease was not counted against pool slots");
  owned.data.Release();
  audio_test::CheckStatus(slots_limited.TryPushData(Block(2, 6, {7})),
                          AudioStatus::kOk, kTest,
                          "released consumer slot was not reusable");
}

void CheckResetAndLeaseLifetime() {
  WaveQueue queue(2, 4, 8);
  audio_test::CheckStatus(queue.Bind(7, 16000), AudioStatus::kOk, kTest,
                          "reset queue bind failed");
  audio_test::CheckStatus(queue.TryPushData(Block(7, 0, {10, 11})),
                          AudioStatus::kOk, kTest, "reset data0 push failed");
  audio_test::CheckStatus(queue.TryPushData(Block(7, 2, {12, 13})),
                          AudioStatus::kOk, kTest, "reset data1 push failed");
  AudioEvent held = Pop(&queue);
  CheckData(held, 7, 0, std::vector<float>{10, 11});
  audio_test::CheckStatus(queue.RequestReset(Reset(7, 101, 4)),
                          AudioStatus::kOk, kTest,
                          "RESET could not use independent control slot while DATA was queued");
  audio_test::CheckStatus(queue.RequestReset(Reset(7, 202, 8, 0x20)),
                          AudioStatus::kOk, kTest,
                          "duplicate RESET was not merged");
  AudioEvent reset = Pop(&queue);
  audio_test::Check(reset.kind == EventKind::kReset &&
                        reset.reset.old_epoch == 7 &&
                        reset.reset.request_id == 101 &&
                        reset.reset.reason == 4 &&
                        (reset.reset.auxiliary_reasons & 0x20) != 0,
                    kTest, "RESET priority/first identity/auxiliary reasons mismatch");
  audio_test::CheckStatus(queue.TryPop(&reset), AudioStatus::kEmpty, kTest,
                          "RESET did not clear queued DATA");
  audio_test::CheckStatus(queue.TryPushData(Block(7, 0, {99})),
                          AudioStatus::kStale, kTest,
                          "invalidated epoch accepted DATA");
  audio_test::Check(held.data.size() == 2 && held.data.data()[0] == 10.0f &&
                        held.data.data()[1] == 11.0f,
                    kTest, "RESET revoked a consumer-owned old block");
  audio_test::CheckStatus(queue.Bind(8, 16000), AudioStatus::kOk, kTest,
                          "new epoch bind rejected while old lease remained held");
  audio_test::Check(queue.Bind(8, 16000) != AudioStatus::kOk &&
                        queue.Bind(7, 16000) != AudioStatus::kOk,
                    kTest, "same/older queue epoch was rebound");
  audio_test::CheckStatus(queue.TryPushData(Block(8, 0, {20})),
                          AudioStatus::kOk, kTest,
                          "new epoch data could not use remaining free slot");
  held.data.Release();
  AudioEvent fresh = Pop(&queue);
  CheckData(fresh, 8, 0, std::vector<float>{20});
  fresh.data.Release();

  // Replacing an event that owns the last lease must release it without
  // attempting to recursively lock the queue while TryPop publishes RESET.
  WaveQueue reuse(1, 2, 2);
  audio_test::CheckStatus(reuse.Bind(9, 16000), AudioStatus::kOk, kTest,
                          "event-reuse queue bind failed");
  audio_test::CheckStatus(reuse.TryPushData(Block(9, 0, {31, 32})),
                          AudioStatus::kOk, kTest, "event-reuse data push failed");
  AudioEvent reused = Pop(&reuse);
  audio_test::CheckStatus(reuse.RequestReset(Reset(9, 303, 16)),
                          AudioStatus::kOk, kTest, "event-reuse reset request failed");
  audio_test::CheckStatus(reuse.TryPop(&reused), AudioStatus::kOk, kTest,
                          "TryPop into a lease-owning AudioEvent failed");
  audio_test::Check(reused.kind == EventKind::kReset && reused.data.size() == 0,
                    kTest, "AudioEvent reuse retained its prior DATA lease");
  audio_test::CheckStatus(reuse.Bind(10, 16000), AudioStatus::kOk, kTest,
                          "event reuse did not release the prior pool slot");
  audio_test::CheckStatus(reuse.TryPushData(Block(10, 0, {41})),
                          AudioStatus::kOk, kTest,
                          "last pool slot did not become available after event reuse");

  // A consumer lease owns its storage independently of the queue lifetime.
  std::unique_ptr<WaveQueue> short_lived(new WaveQueue(1, 2, 2));
  audio_test::CheckStatus(short_lived->Bind(11, 16000), AudioStatus::kOk,
                          kTest, "short-lived queue bind failed");
  audio_test::CheckStatus(short_lived->TryPushData(Block(11, 0, {51, 52})),
                          AudioStatus::kOk, kTest, "short-lived queue push failed");
  AudioEvent surviving = Pop(short_lived.get());
  short_lived.reset();
  audio_test::Check(surviving.data.data() != nullptr &&
                        surviving.data.size() == 2 &&
                        surviving.data.data()[0] == 51.0f &&
                        surviving.data.data()[1] == 52.0f,
                    kTest, "queue destruction invalidated an outstanding lease");
  surviving.data.Release();
}

void CheckEofOrderAndWaiters() {
  WaveQueue queue(2, 4, 8);
  audio_test::CheckStatus(queue.Bind(12, 16000), AudioStatus::kOk, kTest,
                          "EOF queue bind failed");
  audio_test::CheckStatus(queue.TryPushData(Block(12, 0, {1, 2})),
                          AudioStatus::kOk, kTest, "EOF data0 push failed");
  audio_test::CheckStatus(queue.TryPushData(Block(12, 2, {3, 4})),
                          AudioStatus::kOk, kTest, "EOF data1 push failed");
  EndOfInput eof = {12, 6, 4};
  audio_test::CheckStatus(queue.PublishEof(eof), AudioStatus::kOk, kTest,
                          "EOF publication failed while DATA slots were full");
  audio_test::CheckStatus(queue.PublishEof(eof), AudioStatus::kOk, kTest,
                          "identical EOF was not idempotent");
  audio_test::CheckStatus(queue.TryPushData(Block(12, 4, {5})),
                          AudioStatus::kInvalidState, kTest,
                          "DATA accepted after EOF was locked");
  AudioEvent event = Pop(&queue);
  CheckData(event, 12, 0, std::vector<float>{1, 2});
  event.data.Release();
  event = Pop(&queue);
  CheckData(event, 12, 2, std::vector<float>{3, 4});
  event.data.Release();
  event = Pop(&queue);
  audio_test::Check(event.kind == EventKind::kEof && event.eof.epoch == 12 &&
                        event.eof.total_source_samples == 6 &&
                        event.eof.total_output_samples == 4,
                    kTest, "EOF overtook DATA or totals changed");
  audio_test::CheckStatus(queue.PublishEof(EndOfInput{12, 6, 5}),
                          AudioStatus::kDiscontinuity, kTest,
                          "conflicting EOF totals accepted");
  audio_test::CheckStatus(queue.TryPop(&event), AudioStatus::kEmpty, kTest,
                          "EOF was emitted more than once");

  audio_test::CheckStatus(queue.PopUntil(&event, Clock::now() +
                                               std::chrono::milliseconds(5)),
                          AudioStatus::kTimeout, kTest,
                          "empty timed pop did not report timeout");

  // Close wakes a waiter already entering PopUntil; successful closure is
  // observable without relying on an arbitrary sleep in the test.
  WaveQueue closing(1, 2, 2);
  audio_test::CheckStatus(closing.Bind(13, 16000), AudioStatus::kOk, kTest,
                          "close queue bind failed");
  std::atomic<bool> entered(false);
  AudioStatus waiter_status = AudioStatus::kOk;
  std::thread waiter([&]() {
    entered.store(true, std::memory_order_release);
    AudioEvent waited;
    waiter_status = closing.PopUntil(&waited, Clock::now() +
        std::chrono::seconds(2));
  });
  const Clock::time_point wait_deadline = Clock::now() + std::chrono::seconds(1);
  while (!entered.load(std::memory_order_acquire) && Clock::now() < wait_deadline)
    std::this_thread::yield();
  audio_test::Check(entered.load(std::memory_order_acquire), kTest,
                    "pop waiter did not start");
  closing.Close();
  waiter.join();
  audio_test::CheckStatus(waiter_status, AudioStatus::kClosed, kTest,
                          "Close did not wake empty waiter");
  audio_test::CheckStatus(closing.TryPop(&event), AudioStatus::kClosed, kTest,
                          "closed empty queue did not report closed");

  // A popped lease still occupies a pool slot. Release must wake a producer
  // that is blocked solely on that slot, even though queued sample capacity is
  // already free.
  WaveQueue one_slot(1, 2, 2);
  audio_test::CheckStatus(one_slot.Bind(14, 16000), AudioStatus::kOk, kTest,
                          "release-wait queue bind failed");
  audio_test::CheckStatus(one_slot.TryPushData(Block(14, 0, {1, 2})),
                          AudioStatus::kOk, kTest, "release-wait fill failed");
  AudioEvent owner = Pop(&one_slot);
  std::atomic<bool> release_entered(false);
  AudioStatus release_status = AudioStatus::kInvalidState;
  std::thread release_waiter([&]() {
    release_entered.store(true, std::memory_order_release);
    release_status = one_slot.PushDataUntil(
        Block(14, 2, {3}), Clock::now() + std::chrono::seconds(2));
  });
  const Clock::time_point release_deadline = Clock::now() + std::chrono::seconds(1);
  while (!release_entered.load(std::memory_order_acquire) &&
         Clock::now() < release_deadline)
    std::this_thread::yield();
  audio_test::Check(release_entered.load(std::memory_order_acquire), kTest,
                    "release waiter did not start");
  owner.data.Release();
  release_waiter.join();
  audio_test::CheckStatus(release_status, AudioStatus::kOk, kTest,
                          "WaveLease::Release did not wake pool waiter");

  // RESET invalidates a blocked producer, while Close wakes a producer that is
  // blocked on a full pool.
  WaveQueue reset_wait(1, 2, 2);
  audio_test::CheckStatus(reset_wait.Bind(15, 16000), AudioStatus::kOk, kTest,
                          "reset-wait queue bind failed");
  audio_test::CheckStatus(reset_wait.TryPushData(Block(15, 0, {1})),
                          AudioStatus::kOk, kTest, "reset-wait fill failed");
  std::atomic<bool> reset_entered(false);
  AudioStatus reset_status = AudioStatus::kInvalidState;
  std::thread reset_waiter([&]() {
    reset_entered.store(true, std::memory_order_release);
    reset_status = reset_wait.PushDataUntil(
        Block(15, 1, {2}), Clock::now() + std::chrono::seconds(2));
  });
  const Clock::time_point reset_deadline = Clock::now() + std::chrono::seconds(1);
  while (!reset_entered.load(std::memory_order_acquire) &&
         Clock::now() < reset_deadline)
    std::this_thread::yield();
  audio_test::Check(reset_entered.load(std::memory_order_acquire), kTest,
                    "reset waiter did not start");
  audio_test::CheckStatus(reset_wait.RequestReset(Reset(15, 404, 1)),
                          AudioStatus::kOk, kTest,
                          "RESET did not reach a full queue");
  reset_waiter.join();
  audio_test::CheckStatus(reset_status, AudioStatus::kStale, kTest,
                          "RESET did not wake old-epoch producer");

  WaveQueue close_wait(1, 2, 2);
  audio_test::CheckStatus(close_wait.Bind(16, 16000), AudioStatus::kOk, kTest,
                          "producer-close queue bind failed");
  audio_test::CheckStatus(close_wait.TryPushData(Block(16, 0, {1})),
                          AudioStatus::kOk, kTest, "producer-close fill failed");
  std::atomic<bool> close_entered(false);
  AudioStatus close_status = AudioStatus::kInvalidState;
  std::thread close_waiter([&]() {
    close_entered.store(true, std::memory_order_release);
    close_status = close_wait.PushDataUntil(
        Block(16, 1, {2}), Clock::now() + std::chrono::seconds(2));
  });
  const Clock::time_point close_deadline = Clock::now() + std::chrono::seconds(1);
  while (!close_entered.load(std::memory_order_acquire) &&
         Clock::now() < close_deadline)
    std::this_thread::yield();
  audio_test::Check(close_entered.load(std::memory_order_acquire), kTest,
                    "producer-close waiter did not start");
  close_wait.Close();
  close_waiter.join();
  audio_test::CheckStatus(close_status, AudioStatus::kClosed, kTest,
                          "Close did not wake full-pool producer");
}
}  // namespace

int main() {
  CheckDualCapacity();
  CheckResetAndLeaseLifetime();
  CheckEofOrderAndWaiters();
  std::cout << "PASS M2.S04: dual capacity, wait/timeout and release wakeups, "
               "held-lease ownership, RESET priority, event reuse, queue "
               "lifetime and EOF order\n";
  return 0;
}
