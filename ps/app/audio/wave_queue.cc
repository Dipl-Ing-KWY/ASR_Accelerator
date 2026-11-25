#include "wave_queue.h"

#include <algorithm>
#include <condition_variable>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <vector>

namespace asr {
namespace audio {

namespace {

enum SlotOwner { kFree, kQueued, kConsumerOwned };

struct WaveSlot {
  WaveSlot() : samples(), size(0), epoch(0), first_index(0), rate_hz(0),
               owner(kFree) {}

  std::vector<float> samples;
  std::size_t size;
  std::uint64_t epoch;
  std::uint64_t first_index;
  std::uint32_t rate_hz;
  SlotOwner owner;
};

bool HasFreeSlot(const WavePoolState& state) noexcept;
bool HasPopEvent(const WavePoolState& state) noexcept;

}  // namespace

struct WavePoolState {
  WavePoolState(std::size_t block_slots, std::size_t samples_per_block,
                std::size_t max_queued_samples)
      : mutex(),
        changed(),
        slots(block_slots),
        order(block_slots),
        head(0),
        tail(0),
        queued_blocks(0),
        queued_samples(0),
        samples_per_block(samples_per_block),
        max_queued_samples(max_queued_samples),
        bound(false),
        epoch_valid(false),
        active_epoch(0),
        rate_hz(0),
        next_output_index(0),
        ever_bound(false),
        eof_published(false),
        eof_delivered(false),
        eof(),
        reset_pending(false),
        reset_consumed(false),
        reset(),
        invalidated(false),
        invalidated_epoch(0),
        closed(false) {
    for (std::size_t i = 0; i < slots.size(); ++i) {
      slots[i].samples.resize(samples_per_block);
    }
  }

  mutable std::mutex mutex;
  std::condition_variable changed;
  std::vector<WaveSlot> slots;
  std::vector<std::size_t> order;
  std::size_t head;
  std::size_t tail;
  std::size_t queued_blocks;
  std::size_t queued_samples;
  std::size_t samples_per_block;
  std::size_t max_queued_samples;
  bool bound;
  bool epoch_valid;
  std::uint64_t active_epoch;
  std::uint32_t rate_hz;
  std::uint64_t next_output_index;
  bool ever_bound;
  bool eof_published;
  bool eof_delivered;
  EndOfInput eof;
  bool reset_pending;
  bool reset_consumed;
  ResetRequest reset;
  bool invalidated;
  std::uint64_t invalidated_epoch;
  bool closed;
};

namespace {

bool HasFreeSlot(const WavePoolState& state) noexcept {
  for (std::size_t i = 0; i < state.slots.size(); ++i) {
    if (state.slots[i].owner == kFree) {
      return true;
    }
  }
  return false;
}

std::size_t FindFreeSlot(const WavePoolState& state) noexcept {
  for (std::size_t i = 0; i < state.slots.size(); ++i) {
    if (state.slots[i].owner == kFree) {
      return i;
    }
  }
  return state.slots.size();
}

bool HasPopEvent(const WavePoolState& state) noexcept {
  return state.reset_pending || state.queued_blocks != 0 ||
         (state.eof_published && !state.eof_delivered &&
          state.queued_blocks == 0);
}

void FreeQueuedSlots(WavePoolState* state) noexcept {
  for (std::size_t i = 0; i < state->queued_blocks; ++i) {
    const std::size_t slot_index =
        state->order[(state->head + i) % state->order.size()];
    WaveSlot& slot = state->slots[slot_index];
    if (slot.owner == kQueued) {
      slot.owner = kFree;
      slot.size = 0;
    }
  }
  state->head = 0;
  state->tail = 0;
  state->queued_blocks = 0;
  state->queued_samples = 0;
}

void MergeReset(WavePoolState* state, const ResetRequest& request) noexcept {
  state->reset.auxiliary_reasons |=
      request.auxiliary_reasons | request.reason;
  state->reset.abort = state->reset.abort || request.abort;
}

}  // namespace

WaveLease::WaveLease() noexcept
    : pool_(), slot_(0), size_(0), epoch_(0), first_index_(0), rate_hz_(0) {}

WaveLease::WaveLease(std::shared_ptr<WavePoolState> pool, std::size_t slot,
                     std::size_t size, std::uint64_t epoch,
                     std::uint64_t first_index,
                     std::uint32_t rate_hz) noexcept
    : pool_(std::move(pool)),
      slot_(slot),
      size_(size),
      epoch_(epoch),
      first_index_(first_index),
      rate_hz_(rate_hz) {}

WaveLease::~WaveLease() noexcept { Release(); }

WaveLease::WaveLease(WaveLease&& other) noexcept
    : pool_(std::move(other.pool_)),
      slot_(other.slot_),
      size_(other.size_),
      epoch_(other.epoch_),
      first_index_(other.first_index_),
      rate_hz_(other.rate_hz_) {
  other.slot_ = 0;
  other.size_ = 0;
  other.epoch_ = 0;
  other.first_index_ = 0;
  other.rate_hz_ = 0;
}

WaveLease& WaveLease::operator=(WaveLease&& other) noexcept {
  if (this != &other) {
    Release();
    pool_ = std::move(other.pool_);
    slot_ = other.slot_;
    size_ = other.size_;
    epoch_ = other.epoch_;
    first_index_ = other.first_index_;
    rate_hz_ = other.rate_hz_;
    other.slot_ = 0;
    other.size_ = 0;
    other.epoch_ = 0;
    other.first_index_ = 0;
    other.rate_hz_ = 0;
  }
  return *this;
}

const float* WaveLease::data() const noexcept {
  if (!pool_ || slot_ >= pool_->slots.size()) {
    return nullptr;
  }
  return pool_->slots[slot_].samples.data();
}

std::size_t WaveLease::size() const noexcept {
  return pool_ ? size_ : 0;
}

void WaveLease::Release() noexcept {
  if (!pool_) {
    return;
  }
  std::shared_ptr<WavePoolState> pool(std::move(pool_));
  {
    std::lock_guard<std::mutex> lock(pool->mutex);
    if (slot_ < pool->slots.size() &&
        pool->slots[slot_].owner == kConsumerOwned) {
      pool->slots[slot_].owner = kFree;
      pool->slots[slot_].size = 0;
    }
  }
  slot_ = 0;
  size_ = 0;
  epoch_ = 0;
  first_index_ = 0;
  rate_hz_ = 0;
  pool->changed.notify_all();
}

AudioEvent::AudioEvent() noexcept
    : kind(EventKind::kData), data(), eof(), reset() {}

WaveQueue::WaveQueue(std::size_t block_slots,
                     std::size_t samples_per_block,
                     std::size_t max_queued_samples)
    : pool_() {
  if (block_slots == 0 || samples_per_block == 0 ||
      max_queued_samples == 0) {
    throw std::invalid_argument("WaveQueue capacities must be positive");
  }
  const std::size_t max_size = (std::numeric_limits<std::size_t>::max)();
  if (block_slots > max_size / sizeof(WaveSlot) ||
      block_slots > max_size / sizeof(std::size_t) ||
      samples_per_block > max_size / block_slots ||
      block_slots * samples_per_block > max_size / sizeof(float)) {
    throw std::length_error("WaveQueue pool capacity overflows size_t");
  }
  pool_.reset(new WavePoolState(block_slots, samples_per_block,
                                max_queued_samples));
}

WaveQueue::~WaveQueue() { Close(); }

AudioStatus WaveQueue::Bind(std::uint64_t epoch, std::uint32_t rate) {
  std::unique_lock<std::mutex> lock(pool_->mutex);
  if (pool_->closed) {
    return AudioStatus::kClosed;
  }
  if (rate == 0) {
    return AudioStatus::kInvalidArgument;
  }
  if (pool_->queued_blocks != 0 || pool_->reset_pending ||
      (pool_->eof_published && !pool_->eof_delivered)) {
    return AudioStatus::kInvalidState;
  }
  if (pool_->ever_bound && epoch <= pool_->active_epoch) {
    return AudioStatus::kStale;
  }

  pool_->bound = true;
  pool_->epoch_valid = true;
  pool_->active_epoch = epoch;
  pool_->rate_hz = rate;
  pool_->next_output_index = 0;
  pool_->ever_bound = true;
  pool_->queued_samples = 0;
  pool_->head = 0;
  pool_->tail = 0;
  pool_->eof_published = false;
  pool_->eof_delivered = false;
  pool_->reset_pending = false;
  pool_->reset_consumed = false;
  pool_->invalidated = false;
  pool_->invalidated_epoch = 0;
  lock.unlock();
  pool_->changed.notify_all();
  return AudioStatus::kOk;
}

AudioStatus WaveQueue::TryPushData(const WaveBlock& block) {
  return PushData(block, false, std::chrono::steady_clock::time_point());
}

AudioStatus WaveQueue::PushDataUntil(
    const WaveBlock& block,
    std::chrono::steady_clock::time_point deadline) {
  return PushData(block, true, deadline);
}

AudioStatus WaveQueue::PushData(const WaveBlock& block, bool wait,
                                std::chrono::steady_clock::time_point deadline) {
  if (block.samples.empty() || block.samples.size() > pool_->samples_per_block) {
    return AudioStatus::kInvalidArgument;
  }
  const std::size_t sample_count = block.samples.size();
  if (sample_count > pool_->max_queued_samples) {
    return AudioStatus::kFull;
  }

  std::unique_lock<std::mutex> lock(pool_->mutex);
  for (;;) {
    if (pool_->closed) {
      return AudioStatus::kClosed;
    }
    if (!pool_->bound || !pool_->epoch_valid ||
        block.epoch != pool_->active_epoch) {
      return AudioStatus::kStale;
    }
    if (block.sample_rate_hz != pool_->rate_hz) {
      return AudioStatus::kDiscontinuity;
    }
    if (pool_->eof_published) {
      return AudioStatus::kInvalidState;
    }
    if (block.first_model_sample_index != pool_->next_output_index) {
      return AudioStatus::kDiscontinuity;
    }
    const std::uint64_t count_u64 =
        static_cast<std::uint64_t>(sample_count);
    if (count_u64 >
        (std::numeric_limits<std::uint64_t>::max)() -
            pool_->next_output_index) {
      return AudioStatus::kDiscontinuity;
    }

    const bool sample_capacity =
        sample_count <= pool_->max_queued_samples - pool_->queued_samples;
    const bool slot_capacity = HasFreeSlot(*pool_);
    if (sample_capacity && slot_capacity) {
      const std::size_t slot_index = FindFreeSlot(*pool_);
      if (slot_index >= pool_->slots.size()) {
        return AudioStatus::kFull;
      }
      WaveSlot& slot = pool_->slots[slot_index];
      std::copy(block.samples.begin(), block.samples.end(),
                slot.samples.begin());
      slot.size = sample_count;
      slot.epoch = block.epoch;
      slot.first_index = block.first_model_sample_index;
      slot.rate_hz = block.sample_rate_hz;
      slot.owner = kQueued;
      pool_->order[pool_->tail] = slot_index;
      pool_->tail = (pool_->tail + 1U) % pool_->order.size();
      ++pool_->queued_blocks;
      pool_->queued_samples += sample_count;
      pool_->next_output_index += count_u64;
      lock.unlock();
      pool_->changed.notify_all();
      return AudioStatus::kOk;
    }

    if (!wait) {
      return AudioStatus::kFull;
    }
    const bool ready = pool_->changed.wait_until(
        lock, deadline, [this, &block, sample_count]() {
      const bool sample_capacity =
          sample_count <=
          pool_->max_queued_samples - pool_->queued_samples;
      const bool slot_capacity = HasFreeSlot(*pool_);
      return pool_->closed || !pool_->epoch_valid ||
             block.epoch != pool_->active_epoch || pool_->eof_published ||
             block.first_model_sample_index != pool_->next_output_index ||
             (sample_capacity && slot_capacity);
        });
    if (!ready) {
      return AudioStatus::kTimeout;
    }
  }
}

AudioStatus WaveQueue::PublishEof(const EndOfInput& eof) {
  std::lock_guard<std::mutex> lock(pool_->mutex);
  if (pool_->closed) {
    return AudioStatus::kClosed;
  }
  if (!pool_->bound || !pool_->epoch_valid || eof.epoch != pool_->active_epoch) {
    return AudioStatus::kStale;
  }
  if (pool_->eof_published) {
    if (pool_->eof.epoch == eof.epoch &&
        pool_->eof.total_source_samples == eof.total_source_samples &&
        pool_->eof.total_output_samples == eof.total_output_samples) {
      return AudioStatus::kOk;
    }
    return AudioStatus::kDiscontinuity;
  }
  if (eof.total_output_samples != pool_->next_output_index) {
    return AudioStatus::kDiscontinuity;
  }

  pool_->eof = eof;
  pool_->eof_published = true;
  pool_->eof_delivered = false;
  pool_->changed.notify_all();
  return AudioStatus::kOk;
}

AudioStatus WaveQueue::RequestReset(const ResetRequest& request) {
  std::lock_guard<std::mutex> lock(pool_->mutex);
  if (pool_->closed) {
    return AudioStatus::kClosed;
  }
  if (pool_->invalidated &&
      pool_->invalidated_epoch == request.old_epoch) {
    MergeReset(pool_.get(), request);
    pool_->changed.notify_all();
    return AudioStatus::kOk;
  }
  if (!pool_->bound || !pool_->epoch_valid ||
      request.old_epoch != pool_->active_epoch) {
    return AudioStatus::kStale;
  }

  pool_->epoch_valid = false;
  pool_->invalidated = true;
  pool_->invalidated_epoch = request.old_epoch;
  FreeQueuedSlots(pool_.get());
  pool_->eof_published = false;
  pool_->eof_delivered = false;
  pool_->reset = request;
  pool_->reset_pending = true;
  pool_->reset_consumed = false;
  pool_->changed.notify_all();
  return AudioStatus::kOk;
}

AudioStatus WaveQueue::TryPop(AudioEvent* output) {
  return Pop(output, false, std::chrono::steady_clock::time_point());
}

AudioStatus WaveQueue::PopUntil(
    AudioEvent* output,
    std::chrono::steady_clock::time_point deadline) {
  return Pop(output, true, deadline);
}

AudioStatus WaveQueue::Pop(AudioEvent* output, bool wait,
                           std::chrono::steady_clock::time_point deadline) {
  if (output == nullptr) {
    return AudioStatus::kInvalidArgument;
  }

  // Move any previous lease out only after an event is available. The old
  // lease is released after unlocking, so reusing output from this pool cannot
  // recursively acquire the queue mutex.
  AudioEvent replaced;
  AudioEvent staged;
  std::unique_lock<std::mutex> lock(pool_->mutex);
  if (wait) {
    const bool ready = pool_->changed.wait_until(lock, deadline, [this]() {
      return HasPopEvent(*pool_) || pool_->closed;
    });
    if (!ready) {
      return AudioStatus::kTimeout;
    }
  }

  if (!HasPopEvent(*pool_)) {
    return pool_->closed ? AudioStatus::kClosed : AudioStatus::kEmpty;
  }

  if (pool_->reset_pending) {
    staged.kind = pool_->reset.abort ? EventKind::kAbort : EventKind::kReset;
    staged.reset = pool_->reset;
    pool_->reset_pending = false;
    pool_->reset_consumed = true;
  } else if (pool_->queued_blocks != 0) {
    const std::size_t slot_index = pool_->order[pool_->head];
    pool_->head = (pool_->head + 1U) % pool_->order.size();
    --pool_->queued_blocks;
    WaveSlot& slot = pool_->slots[slot_index];
    pool_->queued_samples -= slot.size;
    slot.owner = kConsumerOwned;
    staged.kind = EventKind::kData;
    staged.data = WaveLease(pool_, slot_index, slot.size, slot.epoch,
                            slot.first_index, slot.rate_hz);
  } else {
    staged.kind = EventKind::kEof;
    staged.eof = pool_->eof;
    pool_->eof_delivered = true;
  }

  replaced = std::move(*output);
  *output = std::move(staged);
  lock.unlock();
  pool_->changed.notify_all();
  replaced.data.Release();
  return AudioStatus::kOk;
}

void WaveQueue::Close() {
  {
    std::lock_guard<std::mutex> lock(pool_->mutex);
    pool_->closed = true;
  }
  pool_->changed.notify_all();
}

}  // namespace audio
}  // namespace asr
