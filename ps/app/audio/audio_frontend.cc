#include "audio_frontend.h"

#include "pcm_normalizer.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <new>
#include <stdexcept>
#include <utility>
#include <vector>

namespace asr {
namespace audio {

namespace {

AudioFrontendUpdate MakeFrontendUpdate(AudioStatus status,
                                       AudioStatus recovery_status,
                                       std::uint32_t actions) noexcept {
  AudioFrontendUpdate update = {status, recovery_status, actions};
  return update;
}

}  // namespace

AudioFrontend::AudioFrontend(PeriodIngest* ingest,
                             StreamResampler* resampler,
                             WaveQueue* queue,
                             AudioEpochCoordinator* coordinator,
                             const AudioFrontendConfig& config) noexcept
    : ingest_(ingest),
      resampler_(resampler),
      queue_(queue),
      coordinator_(coordinator),
      config_(config),
      eof_completed_(false) {}

AudioFrontendUpdate AudioFrontend::BindInitial(std::uint64_t epoch,
                                               std::uint64_t generation) {
  const AudioStatus config_status = ValidateConfig();
  if (config_status != AudioStatus::kOk) {
    return Update(config_status);
  }

  // Validate the transition on a copy first. A failed local configure must
  // not publish a coordinator binding or make an old READY event current.
  AudioEpochCoordinator candidate = *coordinator_;
  const EpochUpdate staged = candidate.BindInitial(epoch, generation);
  if (staged.status != AudioStatus::kOk) {
    return Update(staged.status);
  }

  AudioStatus status = resampler_->Reset(config_.resampler);
  if (status != AudioStatus::kOk) {
    return Update(status);
  }
  status = ingest_->Configure(epoch, config_.capture_sample_rate_hz,
                              config_.valid_bits);
  if (status != AudioStatus::kOk) {
    return Update(status);
  }
  status = queue_->Bind(epoch, config_.model_sample_rate_hz);
  if (status != AudioStatus::kOk) {
    return Update(status);
  }

  *coordinator_ = candidate;
  eof_completed_ = false;
  return Update(AudioStatus::kOk, AudioStatus::kOk, staged.actions);
}

AudioFrontendUpdate AudioFrontend::BindReserved(std::uint64_t epoch,
                                                std::uint64_t generation) {
  const AudioStatus config_status = ValidateConfig();
  if (config_status != AudioStatus::kOk) {
    return Update(config_status);
  }

  AudioEpochCoordinator candidate = *coordinator_;
  const EpochUpdate staged = candidate.BindReserved(epoch, generation);
  if (staged.status != AudioStatus::kOk) {
    return Update(staged.status);
  }

  AudioStatus status = resampler_->Reset(config_.resampler);
  if (status != AudioStatus::kOk) {
    return Update(status);
  }
  status = ingest_->Configure(epoch, config_.capture_sample_rate_hz,
                              config_.valid_bits);
  if (status != AudioStatus::kOk) {
    return Update(status);
  }
  status = queue_->Bind(epoch, config_.model_sample_rate_hz);
  if (status != AudioStatus::kOk) {
    return Update(status);
  }

  *coordinator_ = candidate;
  eof_completed_ = false;
  return Update(AudioStatus::kOk, AudioStatus::kOk, staged.actions);
}

EpochUpdate AudioFrontend::OnStreamReady(std::uint64_t epoch,
                                         std::uint64_t generation,
                                         bool success) {
  if (coordinator_ == nullptr) {
    EpochUpdate update = {AudioStatus::kInvalidArgument, kNoAction};
    return update;
  }
  return coordinator_->OnStreamReady(epoch, generation, success);
}

EpochUpdate AudioFrontend::OnResetAck(const ResetAck& ack) {
  if (coordinator_ == nullptr) {
    EpochUpdate update = {AudioStatus::kInvalidArgument, kNoAction};
    return update;
  }
  return coordinator_->OnResetAck(ack);
}

EpochUpdate AudioFrontend::OnDmaStopped(std::uint64_t old_epoch) {
  if (coordinator_ == nullptr) {
    EpochUpdate update = {AudioStatus::kInvalidArgument, kNoAction};
    return update;
  }
  return coordinator_->OnDmaStopped(old_epoch);
}

AudioFrontendUpdate AudioFrontend::ProcessPeriod(
    PeriodLease lease, const ResetRequest& failure_request) {
  return ProcessPeriodImpl(std::move(lease), failure_request, false,
                           std::chrono::steady_clock::time_point());
}

AudioFrontendUpdate AudioFrontend::ProcessPeriodUntil(
    PeriodLease lease, const ResetRequest& failure_request,
    std::chrono::steady_clock::time_point deadline) {
  return ProcessPeriodImpl(std::move(lease), failure_request, true, deadline);
}

AudioFrontendUpdate AudioFrontend::ProcessPeriodImpl(
    PeriodLease lease, const ResetRequest& failure_request, bool wait,
    std::chrono::steady_clock::time_point deadline) {
  if (coordinator_ == nullptr || ingest_ == nullptr || resampler_ == nullptr ||
      queue_ == nullptr) {
    return Update(AudioStatus::kInvalidArgument);
  }
  // The request identity is checked before consuming input or advancing any
  // stateful component. A bad caller-supplied ID cannot strand an advanced
  // resampler without a matching RESET path.
  if (failure_request.old_epoch != coordinator_->epoch()) {
    return Update(AudioStatus::kStale);
  }
  if (ValidateConfig() != AudioStatus::kOk) {
    lease.Release();
    return FailAndReset(ValidateConfig(), failure_request);
  }

  if (coordinator_->state() != EpochState::kRunning) {
    lease.Release();
    if (coordinator_->state() == EpochState::kAwaitReady ||
        coordinator_->state() == EpochState::kDraining) {
      return FailAndReset(AudioStatus::kInvalidState, failure_request);
    }
    return Update(AudioStatus::kInvalidState);
  }

  OwnedPcm owned;
  const AudioStatus ingest_status = ingest_->Consume(std::move(lease), &owned);
  if (ingest_status != AudioStatus::kOk) {
    return FailAndReset(ingest_status, failure_request);
  }

  if (owned.bytes.size() !=
      static_cast<std::size_t>(owned.metadata.sample_count) * 4U) {
    return FailAndReset(AudioStatus::kDiscontinuity, failure_request);
  }

  std::vector<float> normalized;
  try {
    normalized.resize(owned.metadata.sample_count);
  } catch (const std::bad_alloc&) {
    return FailAndReset(AudioStatus::kNoMemory, failure_request);
  } catch (const std::length_error&) {
    return FailAndReset(AudioStatus::kNoMemory, failure_request);
  }

  const PcmNormalizeStatus normalize_status = NormalizePcm32Le(
      owned.bytes.data(), owned.bytes.size(), owned.metadata.valid_bits,
      normalized.data(), normalized.size());
  if (normalize_status != PcmNormalizeStatus::kOk) {
    const AudioStatus status =
        normalize_status == PcmNormalizeStatus::kInvalidWidth
            ? AudioStatus::kInvalidArgument
            : AudioStatus::kDiscontinuity;
    return FailAndReset(status, failure_request);
  }

  const std::uint64_t first_output_index = resampler_->output_samples();
  std::vector<float> converted;
  const AudioStatus resample_status = resampler_->Push(
      normalized.data(), normalized.size(), &converted);
  if (resample_status != AudioStatus::kOk) {
    return FailAndReset(resample_status, failure_request);
  }
  if (converted.size() >
      (std::numeric_limits<std::uint64_t>::max)() - first_output_index ||
      first_output_index + static_cast<std::uint64_t>(converted.size()) !=
          resampler_->output_samples()) {
    return FailAndReset(AudioStatus::kDiscontinuity, failure_request);
  }

  return PublishSamples(converted.data(), converted.size(),
                        first_output_index, failure_request, wait, deadline,
                        false);
}

AudioFrontendUpdate AudioFrontend::FinishEof(
    const ResetRequest& failure_request) {
  return FinishEofImpl(failure_request, false,
                       std::chrono::steady_clock::time_point());
}

AudioFrontendUpdate AudioFrontend::FinishEofUntil(
    const ResetRequest& failure_request,
    std::chrono::steady_clock::time_point deadline) {
  return FinishEofImpl(failure_request, true, deadline);
}

AudioFrontendUpdate AudioFrontend::FinishEofImpl(
    const ResetRequest& failure_request, bool wait,
    std::chrono::steady_clock::time_point deadline) {
  if (coordinator_ == nullptr || ingest_ == nullptr || resampler_ == nullptr ||
      queue_ == nullptr) {
    return Update(AudioStatus::kInvalidArgument);
  }
  if (failure_request.old_epoch != coordinator_->epoch()) {
    return Update(AudioStatus::kStale);
  }
  if (eof_completed_) {
    return Update(AudioStatus::kOk);
  }
  const AudioStatus config_status = ValidateConfig();
  if (config_status != AudioStatus::kOk) {
    return FailAndReset(config_status, failure_request);
  }

  const EpochUpdate begin = coordinator_->BeginEof();
  if (begin.status != AudioStatus::kOk) {
    return Update(begin.status, AudioStatus::kOk, begin.actions);
  }

  const std::uint64_t first_tail_index = resampler_->output_samples();
  std::vector<float> tail;
  const AudioStatus finish_status = resampler_->Finish(&tail);
  if (finish_status != AudioStatus::kOk) {
    return FailAndReset(finish_status, failure_request);
  }
  if (tail.size() >
          (std::numeric_limits<std::uint64_t>::max)() - first_tail_index ||
      first_tail_index + static_cast<std::uint64_t>(tail.size()) !=
          resampler_->output_samples()) {
    return FailAndReset(AudioStatus::kDiscontinuity, failure_request);
  }

  AudioFrontendUpdate publish = PublishSamples(
      tail.data(), tail.size(), first_tail_index, failure_request, wait,
      deadline, true);
  if (publish.status != AudioStatus::kOk) {
    return publish;
  }

  EndOfInput eof;
  eof.epoch = coordinator_->epoch();
  eof.total_source_samples = ingest_->source_samples();
  eof.total_output_samples = resampler_->output_samples();
  const AudioStatus eof_status = queue_->PublishEof(eof);
  if (eof_status != AudioStatus::kOk) {
    return FailAndReset(eof_status, failure_request);
  }

  const EpochUpdate complete = coordinator_->CompleteEof();
  if (complete.status != AudioStatus::kOk) {
    return FailAndReset(complete.status, failure_request);
  }
  eof_completed_ = true;
  return Update(AudioStatus::kOk, AudioStatus::kOk,
                begin.actions | complete.actions);
}

AudioFrontendUpdate AudioFrontend::BeginReset(const ResetRequest& request) {
  if (coordinator_ == nullptr || ingest_ == nullptr || queue_ == nullptr) {
    return Update(AudioStatus::kInvalidArgument);
  }
  const EpochUpdate begin = coordinator_->BeginReset(request);
  if (begin.status != AudioStatus::kOk) {
    return Update(begin.status, AudioStatus::kOk, begin.actions);
  }

  ingest_->Invalidate();
  eof_completed_ = false;
  const AudioStatus queue_status = queue_->RequestReset(request);
  return Update(AudioStatus::kOk, queue_status, begin.actions);
}

AudioFrontendUpdate AudioFrontend::PublishSamples(
    const float* samples, std::size_t count, std::uint64_t first_index,
    const ResetRequest& failure_request, bool wait,
    std::chrono::steady_clock::time_point deadline, bool eof_tail) {
  if (count == 0) {
    return Update(AudioStatus::kOk);
  }
  if (samples == nullptr || config_.samples_per_block == 0) {
    return FailAndReset(AudioStatus::kInvalidArgument, failure_request);
  }

  std::size_t offset = 0;
  while (offset < count) {
    const std::size_t block_count =
        (std::min)(config_.samples_per_block, count - offset);
    if (static_cast<std::uint64_t>(offset) >
        (std::numeric_limits<std::uint64_t>::max)() - first_index) {
      return FailAndReset(AudioStatus::kDiscontinuity, failure_request);
    }

    WaveBlock block;
    block.epoch = coordinator_->epoch();
    block.first_model_sample_index =
        first_index + static_cast<std::uint64_t>(offset);
    block.sample_rate_hz = config_.model_sample_rate_hz;
    try {
      block.samples.assign(samples + offset, samples + offset + block_count);
    } catch (const std::bad_alloc&) {
      return FailAndReset(AudioStatus::kNoMemory, failure_request);
    } catch (const std::length_error&) {
      return FailAndReset(AudioStatus::kNoMemory, failure_request);
    }

    const AudioStatus queue_status =
        wait ? queue_->PushDataUntil(block, deadline)
             : queue_->TryPushData(block);
    if (queue_status != AudioStatus::kOk) {
      ResetRequest reset = failure_request;
      if (eof_tail && queue_status == AudioStatus::kTimeout) {
        reset.abort = true;
      }
      return FailAndReset(queue_status, reset);
    }
    offset += block_count;
  }

  return Update(AudioStatus::kOk);
}

AudioFrontendUpdate AudioFrontend::FailAndReset(
    AudioStatus cause, const ResetRequest& request) {
  if (coordinator_ == nullptr || ingest_ == nullptr || queue_ == nullptr) {
    return Update(cause, AudioStatus::kInvalidArgument);
  }
  if (request.old_epoch != coordinator_->epoch()) {
    ingest_->Invalidate();
    return Update(cause, AudioStatus::kStale);
  }

  const EpochUpdate begin = coordinator_->BeginReset(request);
  if (begin.status != AudioStatus::kOk) {
    ingest_->Invalidate();
    return Update(cause, begin.status, begin.actions);
  }

  ingest_->Invalidate();
  eof_completed_ = false;
  const AudioStatus queue_status = queue_->RequestReset(request);
  return Update(cause, queue_status, begin.actions);
}

AudioFrontendUpdate AudioFrontend::Update(
    AudioStatus status, AudioStatus recovery_status,
    std::uint32_t actions) const noexcept {
  return MakeFrontendUpdate(status, recovery_status, actions);
}

AudioStatus AudioFrontend::ValidateConfig() const noexcept {
  if (ingest_ == nullptr || resampler_ == nullptr || queue_ == nullptr ||
      coordinator_ == nullptr || config_.capture_sample_rate_hz == 0 ||
      config_.model_sample_rate_hz == 0 || config_.valid_bits == 0 ||
      config_.valid_bits > 32 || config_.samples_per_block == 0 ||
      config_.resampler.input_rate_hz <= 0 ||
      config_.resampler.output_rate_hz <= 0 ||
      config_.capture_sample_rate_hz > static_cast<std::uint32_t>(
          (std::numeric_limits<std::int32_t>::max)()) ||
      config_.model_sample_rate_hz > static_cast<std::uint32_t>(
          (std::numeric_limits<std::int32_t>::max)()) ||
      config_.resampler.num_zeros <= 0 ||
      !std::isfinite(config_.resampler.cutoff_hz) ||
      config_.resampler.cutoff_hz <= 0.0f ||
      static_cast<std::uint32_t>(config_.resampler.input_rate_hz) !=
          config_.capture_sample_rate_hz ||
      static_cast<std::uint32_t>(config_.resampler.output_rate_hz) !=
          config_.model_sample_rate_hz) {
    return AudioStatus::kInvalidArgument;
  }
  const std::int32_t minimum_rate =
      (std::min)(config_.resampler.input_rate_hz,
                 config_.resampler.output_rate_hz);
  if (2.0 * static_cast<double>(config_.resampler.cutoff_hz) >
      static_cast<double>(minimum_rate)) {
    return AudioStatus::kInvalidArgument;
  }
  return AudioStatus::kOk;
}

}  // namespace audio
}  // namespace asr
