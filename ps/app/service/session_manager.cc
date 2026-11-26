#include "session_manager.h"

#include <algorithm>
#include <type_traits>
#include <utility>

namespace asr::service {
namespace {

bool SameCommand(const Command& a, const Command& b) {
  return a.kind == b.kind && a.session_id == b.session_id &&
         a.body_sha256 == b.body_sha256;
}

bool SameKey(const CommandKey& a, const CommandKey& b) {
  return a.controller_id == b.controller_id && a.epoch == b.epoch &&
         a.request_id == b.request_id;
}

bool Normal(EndReason reason) {
  return reason == EndReason::kEof || reason == EndReason::kUserStop ||
         reason == EndReason::kDurationLimit;
}

bool DmaProof(Proof proof, SourceKind kind) {
  return kind == SourceKind::kMic ? proof == Proof::kConfirmed
                                 : proof == Proof::kNotApplicable;
}

bool RuntimeSafe(const TerminalEvidence& e, bool had_run) {
  return e.owner_exited == Proof::kConfirmed &&
         (e.source_stop == Proof::kConfirmed ||
          (!had_run && e.source_kind != SourceKind::kMic &&
           e.source_stop == Proof::kNotApplicable)) &&
         DmaProof(e.dma_quiet, e.source_kind) && DmaProof(e.leases_released, e.source_kind);
}

bool FinalMatches(const TerminalEvidence& e, const RuntimeResult& final) {
  auto samples = e.model_samples;
  if (!samples && e.source_kind == SourceKind::kMock) samples = e.input_samples;
  if (!samples || e.last_sample_index != final.last_sample_index) return false;
  if (*samples == 0) return !final.last_sample_index && final.text.empty();
  return final.last_sample_index == *samples - 1;
}
}  // namespace

SessionManager::SessionManager(SessionJournal& journal, RuntimeBridge& runtime,
                               std::vector<SourceProfile> sources, std::string command_epoch,
                               std::function<std::string()> new_session_id,
                               std::size_t max_commands, std::size_t max_text_bytes)
    : journal_(journal), runtime_(runtime), sources_(std::move(sources)),
      epoch_(std::move(command_epoch)), new_id_(std::move(new_session_id)),
      max_commands_(max_commands), max_text_bytes_(max_text_bytes) {}

CommandReply SessionManager::Submit(Command command) {
  const auto reply = [](CommandStatus status) { return CommandReply{status, std::nullopt}; };
  if (command.key.request_id.empty() || command.key.controller_id.empty() ||
      command.key.epoch.empty() || command.body_sha256.empty()) return reply(CommandStatus::kInvalid);
  if (auto record = journal_.Lookup(command.key)) {
    if (!SameCommand(record->command, command)) return reply(CommandStatus::kConflict);
    return {CommandStatus::kExisting, std::move(record)};
  }
  if (write_) {
    const auto* pending = std::get_if<Intent>(&write_->mutation);
    if (pending && SameKey(pending->record.command.key, command.key)) {
      if (!SameCommand(pending->record.command, command)) return reply(CommandStatus::kConflict);
      return reply(storage_unknown_ ? CommandStatus::kStorageUnavailable : CommandStatus::kAwaitCommit);
    }
  }
  if (command.key.epoch != epoch_) return reply(CommandStatus::kStaleEpoch);
  if (storage_unknown_) return reply(CommandStatus::kStorageUnavailable);
  if (write_) return reply(CommandStatus::kBusy);

  const bool for_active = IsActive(command.session_id);
  if (command.kind != CommandKind::kStart && !for_active && !journal_.Terminal(command.session_id)) {
    return reply(CommandStatus::kNotFound);
  }

  const auto count = journal_.CommandCount(epoch_);
  if (count >= max_commands_) return reply(CommandStatus::kCapacity);
  if (active_ && command.kind != CommandKind::kStart) {
    const std::size_t reserve =
        (!stop_command_written_ && !(for_active && command.kind == CommandKind::kStop)) +
        (!abort_command_written_ && !(for_active && command.kind == CommandKind::kAbort));
    if (max_commands_ - count <= reserve) return reply(CommandStatus::kCapacity);
  }
  std::optional<SessionConfig> config;
  std::string id = command.session_id;
  auto outcome = CommandOutcome::kAccepted;
  if (command.kind == CommandKind::kStart) {
    if (availability_ != Availability::kReady) return reply(CommandStatus::kNotReady);
    if (active_) return reply(CommandStatus::kBusy);
    if (max_commands_ - count < 3) return reply(CommandStatus::kCapacity);
    const auto source = std::find_if(sources_.begin(), sources_.end(), [&](const auto& entry) {
      return entry.source_id == command.source_id && entry.runtime_mode == command.runtime_mode &&
             entry.bundle_id == command.bundle_id;
    });
    if (source == sources_.end() || command.max_input_ms == 0 ||
        command.max_input_ms > source->max_input_ms || source->sample_rate == 0 ||
        source->window_samples == 0 || source->window_samples >
            (std::uint64_t{source->sample_rate} * command.max_input_ms) / 1000) {
      return reply(CommandStatus::kUnsupported);
    }
    id = new_id_();
    if (id.empty() || journal_.Terminal(id)) return reply(CommandStatus::kNotReady);
    config = SessionConfig{id, *source, command.max_input_ms};
  } else if (!for_active) {
    outcome = CommandOutcome::kAlreadyTerminal;
  } else if (command.kind == CommandKind::kAbort && runtime_final_published_) {
    outcome = CommandOutcome::kRuntimeFinalAlreadyPublished;
  }
  if (!WriteJournal(Intent{{std::move(command), std::move(id), outcome}, std::move(config)})) {
    return reply(CommandStatus::kStorageUnavailable);
  }
  return reply(CommandStatus::kAwaitCommit);
}

bool SessionManager::WriteJournal(JournalMutation mutation) {
  const auto ticket = next_ticket_++;
  if (!journal_.Submit(ticket, mutation)) return false;
  write_ = Write{ticket, std::move(mutation)};
  return true;
}

void SessionManager::OnCommit(std::uint64_t ticket, CommitOutcome outcome) {
  if (!write_ || ticket != write_->ticket) return;
  if (outcome == CommitOutcome::kUnknown) {
    storage_unknown_ = true;
    Fail("STORAGE_OUTCOME_UNKNOWN");
    return;
  }
  // A definitive outcome after UNKNOWN requires the writer to be fenced and
  // the durable projection refreshed by the journal owner.
  storage_unknown_ = false;
  auto mutation = std::move(write_->mutation);
  write_.reset();
  if (outcome == CommitOutcome::kRejected) {
    if (auto* record = std::get_if<TerminalRecord>(&mutation)) {
      terminal_inflight_ = false;
      record->state = SessionState::kFailed;
      record->reason = "STORAGE_UNAVAILABLE";
      record->final.reset();
      terminal_ = std::move(*record);
    }
    Fail("STORAGE_UNAVAILABLE");
    return;
  }
  if (auto* intent = std::get_if<Intent>(&mutation)) {
    Apply(std::move(*intent));
  } else if (std::holds_alternative<TerminalRecord>(mutation)) {
    active_.reset();
    run_.reset();
    input_end_.reset();
    start_command_.reset();
    abort_command_.reset();
    final_.reset();
    terminal_waiting_for_abort_.reset();
    stop_requested_ = capture_started_ = terminal_inflight_ = false;
    stop_command_written_ = abort_command_written_ = false;
    abort_inflight_ = abort_applied_ = runtime_final_published_ = false;
    service_failed_ = false;
  }
  PumpJournal();
}

void SessionManager::Apply(Intent intent) {
  auto& record = intent.record;
  if (intent.new_session) {
    active_ = SessionSnapshot{*intent.new_session, SessionState::kStarting, false,
                              false, std::nullopt, std::nullopt, {}};
    start_command_ = record;
    if (availability_ != Availability::kFault && runtime_.Start(*intent.new_session)) {
      if (shutdown_) {
        stop_requested_ = active_->stop_pending = true;
        active_->state = SessionState::kStopping;
        if (!runtime_.GracefulStop(record.session_id, "service_shutdown")) Fail("STOP_REJECTED");
      }
      return;
    }
    // This bridge operation was never submitted, so there is no runtime
    // object or DMA state to reclaim for this session.
    const auto& source = active_->config.source;
    const auto reason = availability_ == Availability::kFault ? "STORAGE_OUTCOME_UNKNOWN" : "START_REJECTED";
    TerminalEvidence evidence{{record.session_id, 0, 0}, source.kind, source.runtime_mode,
        source.bundle_id, EndReason::kRuntimeError, 0, std::nullopt, false, false,
        Proof::kNotApplicable, Proof::kNotApplicable, Proof::kNotApplicable,
        Proof::kNotApplicable, reason};
    terminal_ = TerminalRecord{record.session_id, SessionState::kFailed, reason,
                               std::move(evidence), std::nullopt};
    return;
  }
  if (!IsActive(record.session_id)) return;
  if (record.command.kind == CommandKind::kStop) stop_command_written_ = true;
  if (record.command.kind == CommandKind::kAbort) abort_command_written_ = true;
  if (record.outcome != CommandOutcome::kAccepted || terminal_ ||
      (write_ && std::holds_alternative<TerminalRecord>(write_->mutation))) return;
  if (record.command.kind == CommandKind::kStop) {
    if (active_->state != SessionState::kStarting && active_->state != SessionState::kRunning) return;
    if (!runtime_.GracefulStop(record.session_id, record.command.key.request_id)) {
      Fail("STOP_REJECTED");
      return;
    }
    stop_requested_ = active_->stop_pending = true;
    active_->state = SessionState::kStopping;
  } else {
    if (abort_inflight_ || abort_applied_) return;
    abort_command_ = std::move(record);
    AbortRun(abort_command_->command.key.request_id, abort_command_->command.reason);
    if (!abort_inflight_) {
      abort_update_ = std::move(abort_command_);
      abort_command_.reset();
      abort_update_->outcome = CommandOutcome::kFailed;
    }
  }
}

void SessionManager::OnRuntime(RuntimeEvent event) {
  std::visit([&](auto& item) {
    using Event = std::decay_t<decltype(item)>;
    if constexpr (std::is_same_v<Event, RuntimeReady>) OnReady(item);
    if constexpr (std::is_same_v<Event, InputEnded>) OnInputEnded(item);
    if constexpr (std::is_same_v<Event, RuntimeResult>) OnResult(std::move(item));
    if constexpr (std::is_same_v<Event, TerminalEvidence>) OnTerminal(std::move(item));
    if constexpr (std::is_same_v<Event, RuntimeAbort>) OnAbort(item);
  }, event);
  PumpJournal();
}

bool SessionManager::IsActive(const std::string& id) const {
  return active_ && active_->config.session_id == id;
}

bool SessionManager::IsCurrent(const RunIdentity& run) const {
  return run_ && *run_ == run;
}

void SessionManager::OnReady(const RuntimeReady& ready) {
  if (!IsActive(ready.run.session_id) || run_ || terminal_) return;
  if (active_->state != SessionState::kStarting && active_->state != SessionState::kStopping &&
      active_->state != SessionState::kAborting) return;
  run_ = ready.run;
  if (start_command_) {
    start_update_ = *start_command_;
    start_update_->outcome = CommandOutcome::kSucceeded;
  }
  if (active_->state != SessionState::kStarting || abort_inflight_ ||
      availability_ == Availability::kFault) return;
  if (!runtime_.EnableInput(ready.run.session_id)) {
    Fail("INPUT_START_REJECTED");
    return;
  }
  capture_started_ = true;
  active_->state = SessionState::kRunning;
}

void SessionManager::OnInputEnded(const InputEnded& eof) {
  if (!IsCurrent(eof.run) || input_end_ || terminal_ || abort_applied_) return;
  const auto state = active_->state;
  if (state != SessionState::kRunning && state != SessionState::kStopping) return;
  const auto& source = active_->config.source;
  if (!Normal(eof.reason) || !eof.contiguous ||
      (eof.reason == EndReason::kUserStop && !stop_requested_) ||
      eof.source_stop != Proof::kConfirmed || eof.input_samples > source.window_samples ||
      (!capture_started_ && eof.input_samples != 0) ||
      (source.kind == SourceKind::kMock && (eof.input_samples == 0 ? eof.stop_observed_sample.has_value()
          : eof.stop_observed_sample != eof.input_samples - 1)) ||
      (source.kind == SourceKind::kMic && !eof.stop_observed_sample) ||
      (source.stop_policy == StopPolicy::kFinishFiniteWindow &&
       state == SessionState::kStopping && capture_started_ && eof.input_samples != source.window_samples)) {
    Fail("UNPROVEN_AUDIO_PREFIX", false);
    return;
  }
  input_end_ = eof;
  active_->capture_stopped = true;
  active_->stop_pending = false;
  active_->stop_observed_sample = eof.stop_observed_sample;
  active_->state = SessionState::kDraining;
}

void SessionManager::OnResult(RuntimeResult result) {
  if (!IsCurrent(result.run) || final_ || terminal_ || abort_applied_ ||
      !active_->first_error.empty()) return;
  if (result.kind == RuntimeResult::Kind::kPartial) {
    const auto state = active_->state;
    if ((state == SessionState::kRunning || state == SessionState::kStopping ||
         state == SessionState::kDraining) && result.text.size() <= max_text_bytes_) {
      active_->partial = std::move(result);
    }
    return;
  }
  if (active_->state != SessionState::kDraining) {
    Fail("UNEXPECTED_RUNTIME_FINAL", false);
    return;
  }
  runtime_final_published_ = true;
  if (result.kind == RuntimeResult::Kind::kFinalTextLimit || result.text.size() > max_text_bytes_) {
    Fail("TEXT_LIMIT_EXCEEDED", false);
    return;
  }
  final_ = std::move(result);
  active_->partial.reset();
  active_->state = SessionState::kFinalizing;
}

void SessionManager::OnTerminal(TerminalEvidence evidence) {
  if (!IsActive(evidence.run.session_id) || (run_ && !IsCurrent(evidence.run)) ||
      terminal_ || terminal_inflight_) return;
  if (abort_inflight_) {
    terminal_waiting_for_abort_ = std::move(evidence);
    return;
  }
  const auto& source = active_->config.source;
  if (evidence.source_kind != source.kind || evidence.runtime_mode != source.runtime_mode ||
      evidence.bundle_id != source.bundle_id || !RuntimeSafe(evidence, run_.has_value())) {
    if (active_->first_error.empty()) active_->first_error = "UNPROVEN_RUNTIME_CLEANUP";
    availability_ = Availability::kFault;
    return;
  }

  auto state = run_ && !service_failed_ ? SessionState::kInterrupted : SessionState::kFailed;
  std::string reason = active_->first_error.empty() ? evidence.error : active_->first_error;
  std::optional<RuntimeResult> accepted_final;
  if (abort_applied_ && reason.empty() && evidence.reason == EndReason::kAbort &&
      !evidence.final_published) {
    state = SessionState::kAborted;
    reason = "USER_ABORT";
  } else if (reason.empty() && final_ && input_end_ && evidence.final_published &&
             evidence.contiguous && Normal(evidence.reason) &&
             evidence.reason == input_end_->reason &&
             evidence.input_samples == input_end_->input_samples &&
             FinalMatches(evidence, *final_)) {
    state = SessionState::kCompleted;
    reason = evidence.reason == EndReason::kEof ? "EOF" :
        evidence.reason == EndReason::kUserStop ? "USER_STOP" : "DURATION_LIMIT";
    accepted_final = std::move(final_);
  } else if (reason.empty()) {
    reason = "INCOMPLETE_TERMINAL_EVIDENCE";
  }
  active_->capture_stopped = true;
  active_->stop_pending = false;
  terminal_ = TerminalRecord{active_->config.session_id, state, std::move(reason),
                             std::move(evidence), std::move(accepted_final)};
}

void SessionManager::OnAbort(const RuntimeAbort& abort) {
  if (!IsActive(abort.session_id) || !abort_inflight_) return;
  abort_inflight_ = false;
  if (abort.outcome == AbortOutcome::kApplied) {
    abort_applied_ = true;
    active_->state = SessionState::kAborting;
    active_->stop_pending = !active_->capture_stopped;
    active_->partial.reset();
  } else if (abort.outcome == AbortOutcome::kRejected) {
    if (active_->first_error.empty()) active_->first_error = "ABORT_REJECTED";
    availability_ = Availability::kFault;
    service_failed_ = true;
  } else {
    runtime_final_published_ = true;
  }
  if (abort_command_) {
    abort_update_ = std::move(abort_command_);
    abort_command_.reset();
    abort_update_->outcome = abort.outcome == AbortOutcome::kApplied ? CommandOutcome::kApplied :
        abort.outcome == AbortOutcome::kFinalAlreadyPublished
            ? CommandOutcome::kRuntimeFinalAlreadyPublished : CommandOutcome::kFailed;
  }
  if (terminal_waiting_for_abort_) {
    auto evidence = std::move(*terminal_waiting_for_abort_);
    terminal_waiting_for_abort_.reset();
    OnTerminal(std::move(evidence));
  }
}

void SessionManager::PumpJournal() {
  if (write_ || storage_unknown_) return;
  if (start_update_) {
    if (WriteJournal(*start_update_)) start_update_.reset();
    else Fail("STORAGE_UNAVAILABLE");
  } else if (abort_update_) {
    if (WriteJournal(*abort_update_)) abort_update_.reset();
    else Fail("STORAGE_UNAVAILABLE");
  } else if (terminal_ && !abort_inflight_) {
    if (WriteJournal(*terminal_)) {
      terminal_.reset();
      terminal_inflight_ = true;
    } else {
      Fail("STORAGE_UNAVAILABLE");
    }
  }
}

void SessionManager::AbortRun(const std::string& request_id, const std::string& reason) {
  if (abort_inflight_ || abort_applied_ || terminal_ || terminal_inflight_) return;
  abort_inflight_ = runtime_.Abort(active_->config.session_id, request_id, reason);
  if (!abort_inflight_) {
    if (active_->first_error.empty()) active_->first_error = "ABORT_REJECTED";
    availability_ = Availability::kFault;
    service_failed_ = true;
  }
}

void SessionManager::Fail(const std::string& reason, bool service_failure) {
  availability_ = Availability::kFault;
  if (!active_) return;
  service_failed_ = service_failed_ || service_failure;
  if (active_->first_error.empty()) active_->first_error = reason;
  if (terminal_ && terminal_->state == SessionState::kCompleted) {
    terminal_->state = SessionState::kFailed;
    terminal_->reason = active_->first_error;
    terminal_->final.reset();
  }
  AbortRun("service_recovery", reason);
}

void SessionManager::OnDrainDeadline(const std::string& id) {
  if (!IsActive(id) || (active_->state != SessionState::kStopping &&
                   active_->state != SessionState::kDraining)) return;
  Fail("DRAIN_TIMEOUT", false);
}

void SessionManager::OnStartDeadline(const std::string& id) {
  if (!IsActive(id) || run_ || (active_->state != SessionState::kStarting &&
                           active_->state != SessionState::kStopping)) return;
  Fail("START_TIMEOUT");
}

void SessionManager::RetryTerminalCommit() {
  if (terminal_ && !storage_unknown_) PumpJournal();
}

void SessionManager::Shutdown() {
  shutdown_ = true;
  if (availability_ == Availability::kFault) return;
  availability_ = Availability::kShuttingDown;
  if (!active_ || (active_->state != SessionState::kStarting &&
                   active_->state != SessionState::kRunning)) return;
  if (!runtime_.GracefulStop(active_->config.session_id, "service_shutdown")) {
    Fail("STOP_REJECTED");
    return;
  }
  stop_requested_ = active_->stop_pending = true;
  active_->state = SessionState::kStopping;
}

bool SessionManager::ActivateCommittedCommandEpoch(std::string epoch) {
  if (epoch.empty() || active_ || write_ || availability_ != Availability::kReady) return false;
  epoch_ = std::move(epoch);
  return true;
}

}  // namespace asr::service
