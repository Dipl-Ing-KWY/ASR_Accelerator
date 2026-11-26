#include "runtime_bridge.h"

#include <utility>

namespace asr::service {

bool operator==(const RunIdentity& a, const RunIdentity& b) {
  return a.session_id == b.session_id && a.capture_epoch == b.capture_epoch &&
         a.stream_generation == b.stream_generation;
}

bool MatchesModelTail(const TerminalEvidence& evidence, const RuntimeResult& final) {
  auto samples = evidence.model_samples;
  if (!samples && evidence.source_kind == SourceKind::kMock) samples = evidence.input_samples;
  if (!samples || evidence.last_sample_index != final.last_sample_index) return false;
  if (*samples == 0) return !final.last_sample_index && final.text.empty();
  return final.last_sample_index == *samples - 1;
}

MockRuntimeBridge::MockRuntimeBridge(std::size_t max_text_bytes)
    : max_text_bytes_(max_text_bytes) {}

bool MockRuntimeBridge::Start(SessionConfig config) {
  if (config_ || config.source.kind != SourceKind::kMock) return false;
  config_ = std::move(config);
  return true;
}

bool MockRuntimeBridge::EnableInput(const std::string& id) {
  if (!run_ || run_->session_id != id || stop_requested_ || cancelled_ ||
      input_ended_ || terminal_) return false;
  input_enabled_ = true;
  return true;
}

bool MockRuntimeBridge::GracefulStop(const std::string& id, const std::string&) {
  if (!config_ || config_->session_id != id) return false;
  stop_requested_ = true;
  return true;
}

bool MockRuntimeBridge::Abort(const std::string& id, const std::string&,
                             const std::string&) {
  if (!config_ || config_->session_id != id || abort_) return false;
  if (final_published_) {
    abort_ = RuntimeAbort{id, AbortOutcome::kFinalAlreadyPublished};
  } else {
    abort_ = RuntimeAbort{id, AbortOutcome::kApplied};
    cancelled_ = true;
    partial_.reset();
  }
  return true;
}

bool MockRuntimeBridge::Ready(std::uint64_t epoch, std::uint64_t generation) {
  if (!config_ || run_ || cancelled_ || terminal_) return false;
  run_ = RunIdentity{config_->session_id, epoch, generation};
  ready_ = RuntimeReady{*run_};
  return true;
}

bool MockRuntimeBridge::CloseInput(EndReason reason, std::uint64_t samples,
                                   std::optional<std::uint64_t> observed,
                                   bool contiguous) {
  if (!run_ || input_ended_ || terminal_ || (!input_enabled_ && samples != 0) ||
      (!input_enabled_ && !stop_requested_ && !cancelled_)) return false;
  input_enabled_ = false;
  input_ended_ = true;
  eof_ = InputEnded{*run_, reason, samples, observed, contiguous, Proof::kConfirmed};
  return true;
}

bool MockRuntimeBridge::Publish(RuntimeResult::Kind kind, std::string text,
                                std::optional<std::uint64_t> last_sample_index) {
  if (!run_ || cancelled_ || final_published_ || terminal_ ||
      kind == RuntimeResult::Kind::kFinalTextLimit) return false;
  const bool oversized = text.size() > max_text_bytes_;
  if (kind == RuntimeResult::Kind::kPartial) {
    if (oversized || (!input_enabled_ && !input_ended_)) return false;
    partial_ = RuntimeResult{*run_, kind, std::move(text), last_sample_index};
  } else {
    if (!input_ended_) return false;
    final_published_ = true;
    final_ = RuntimeResult{*run_, oversized ? RuntimeResult::Kind::kFinalTextLimit : kind,
                           oversized ? std::string{} : std::move(text), last_sample_index};
  }
  return true;
}

bool MockRuntimeBridge::Finish(TerminalEvidence evidence) {
  if (!config_ || terminal_ || evidence.run.session_id != config_->session_id ||
      (run_ && !(*run_ == evidence.run)) ||
      evidence.final_published != final_published_) return false;
  terminal_ = std::move(evidence);
  return true;
}

std::optional<RuntimeEvent> MockRuntimeBridge::Poll() {
  const auto take = [](auto& slot) -> std::optional<RuntimeEvent> {
    RuntimeEvent event = std::move(*slot);
    slot.reset();
    return event;
  };
  if (ready_) return take(ready_);
  if (abort_) return take(abort_);
  if (eof_) return take(eof_);
  if (partial_) return take(partial_);
  if (final_) return take(final_);
  if (!terminal_) return std::nullopt;
  config_.reset();
  run_.reset();
  stop_requested_ = input_enabled_ = input_ended_ = final_published_ = cancelled_ = false;
  return take(terminal_);
}

}  // namespace asr::service
