#include "voice_mode_controller.h"

#include <algorithm>
#include <limits>
#include <utility>

namespace asr::voice {
namespace {

bool IsUnicodeWhitespace(uint32_t cp) {
  return cp == 0x20 || (cp >= 0x09 && cp <= 0x0D) || cp == 0x85 || cp == 0xA0 ||
      cp == 0x1680 || (cp >= 0x2000 && cp <= 0x200A) || cp == 0x2028 ||
      cp == 0x2029 || cp == 0x202F || cp == 0x205F || cp == 0x3000;
}

bool IsControl(uint32_t cp) {
  return cp <= 0x1F || (cp >= 0x7F && cp <= 0x9F);
}

bool ValidTtsText(const std::string& text) {
  if (text.empty() || text.size() > 1024) return false;
  size_t scalars = 0;
  bool any_non_whitespace = false;
  for (size_t i = 0; i < text.size();) {
    const uint8_t first = static_cast<uint8_t>(text[i]);
    uint32_t cp = 0;
    size_t width = 0;
    if (first <= 0x7F) { cp = first; width = 1; }
    else if (first >= 0xC2 && first <= 0xDF) { cp = first & 0x1F; width = 2; }
    else if (first >= 0xE0 && first <= 0xEF) { cp = first & 0x0F; width = 3; }
    else if (first >= 0xF0 && first <= 0xF4) { cp = first & 0x07; width = 4; }
    else return false;
    if (i + width > text.size()) return false;
    for (size_t j = 1; j < width; ++j) {
      const uint8_t next = static_cast<uint8_t>(text[i + j]);
      if ((next & 0xC0) != 0x80) return false;
      cp = (cp << 6) | (next & 0x3F);
    }
    if ((width == 2 && cp < 0x80) || (width == 3 && cp < 0x800) ||
        (width == 4 && cp < 0x10000) || cp > 0x10FFFF ||
        (cp >= 0xD800 && cp <= 0xDFFF) || IsControl(cp)) return false;
    if (++scalars > 200) return false;
    any_non_whitespace = any_non_whitespace || !IsUnicodeWhitespace(cp);
    i += width;
  }
  return any_non_whitespace;
}

}  // namespace

bool AsrSession::operator==(const AsrSession& other) const noexcept {
  return session_id == other.session_id && capture_epoch == other.capture_epoch &&
         stream_generation == other.stream_generation;
}

bool RequestKey::operator==(const RequestKey& other) const noexcept {
  return instance == other.instance && generation == other.generation &&
         request_id == other.request_id;
}

VoiceModeController::VoiceModeController(uint64_t instance_id)
    : instance_id_(instance_id) {}

Status VoiceModeController::Boot() {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!instance_id_ || boot_started_ || mode_ != Mode::kBoot) return Status::kInvalid;
  boot_started_ = true;
  Action init; init.kind = ActionKind::kInitAsr; init.owner = Owner::kAsr;
  actions_.push_back(std::move(init));
  return Status::kAccepted;
}

SubmitResult VoiceModeController::RequestSpeak(
    std::string text, std::optional<AsrSession> asr_session) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (faulted_ || shutdown_requested_) return {Status::kFault, {}};
  if (!asr_initialized_ || !tts_initialized_) return {Status::kNotReady, {}};
  if (!ValidTtsText(text)) return {Status::kInvalid, {}};
  const size_t live = (active_ ? 1U : 0U) + (pending_ ? 1U : 0U);
  ReapDeliveredTerminalsLocked();
  const size_t terminal_count = std::count_if(
      terminals_.begin(), terminals_.end(), [](const auto& r) { return r.has_value(); });
  if (live + terminal_count >= terminals_.size()) return {Status::kBusy, {}};
  if (next_generation_ == 0 || next_generation_ == std::numeric_limits<uint64_t>::max()) {
    return {Status::kCounterExhausted, {}};
  }
  if (mode_ == Mode::kAsrStarting || mode_ == Mode::kAsrActive ||
      mode_ == Mode::kAsrDraining) {
    if (!asr_session || !(*asr_session == asr_session_)) return {Status::kInvalid, {}};
    if (active_ && active_->waiting_for_asr) return {Status::kBusy, {}};
  } else if (asr_session) {
    return {Status::kInvalid, {}};
  }
  RequestKey key{instance_id_, next_generation_++, "tts-" + std::to_string(next_generation_ - 1)};
  for (const auto& terminal : terminals_) {
    if (terminal && terminal->request.request_id == key.request_id) return {Status::kBusy, {}};
  }
  RequestState request;
  request.key = key;
  request.text = std::move(text);
  request.bound_asr = asr_session;
  request.waiting_for_asr = asr_session.has_value();
  if (request.waiting_for_asr) {
    active_ = std::move(request);
    return {Status::kAccepted, key};
  }
  if (active_) {
    if (pending_) return {Status::kBusy, {}};
    pending_ = std::move(request);
    return {Status::kAccepted, key};
  }
  active_ = std::move(request);
  StartActiveRequestLocked();
  return {Status::kAccepted, key};
}

Status VoiceModeController::RequestCancel(const RequestKey& request) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!IsCurrentLocked(request)) return Status::kNotFound;
  if (pending_ && pending_->key == request) {
    RequestState cancelled = std::move(*pending_);
    pending_.reset();
    cancelled.model_not_started = true;
    cancelled.output_not_started = true;
    cancelled.model_quiescent = true;
    cancelled.output_quiescent = true;
    CommitTerminalLocked(cancelled, Terminal::kCancelled);
    return Status::kAccepted;
  }
  if (!active_ || active_->key != request) return Status::kNotFound;
  if (active_->terminal_committed) return Status::kStale;
  BeginCancelLocked(*active_);
  ReconcileRequestLocked();
  return Status::kAccepted;
}

Status VoiceModeController::RequestStartAsr(const AsrSession& session,
                                             std::string profile) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (faulted_ || shutdown_requested_) return Status::kFault;
  if (!asr_initialized_ || !tts_initialized_ || mode_ != Mode::kReady || active_ || pending_)
    return Status::kBusy;
  if (!session.session_id || !session.capture_epoch || !session.stream_generation ||
      (profile != "navigator_mic_finite" && profile != "finite")) return Status::kInvalid;
  if (session.session_id <= last_asr_session_.session_id ||
      session.capture_epoch <= last_asr_session_.capture_epoch ||
      session.stream_generation <= last_asr_session_.stream_generation) return Status::kStale;
  asr_session_ = session;
  last_asr_session_ = session;
  asr_session_active_ = true;
  asr_profile_ = std::move(profile);
  asr_facts_.fill(false);
  asr_failed_ = false;
  mode_ = Mode::kAsrStarting;
  Action action;
  action.kind = ActionKind::kStartAsr;
  action.owner = Owner::kAsr;
  action.asr_session = session;
  action.text = asr_profile_;
  QueueLocked(std::move(action));
  return Status::kAccepted;
}

Status VoiceModeController::RequestShutdown() {
  std::lock_guard<std::mutex> lock(mutex_);
  if (mode_ == Mode::kStopped) return Status::kAccepted;
  shutdown_requested_ = true;
  if (mode_ == Mode::kAsrStarting && !asr_token_.valid()) asr_session_active_ = false;
  mode_ = Mode::kStopping;
  actions_.erase(std::remove_if(actions_.begin(), actions_.end(), [](const Action& action) {
    return action.kind != ActionKind::kCancelTts && action.kind != ActionKind::kCancelOutput &&
           action.kind != ActionKind::kDrainAsr && action.kind != ActionKind::kShutdownOwner;
  }), actions_.end());
  if (pending_) {
    RequestState r = std::move(*pending_);
    pending_.reset();
    r.model_not_started = r.output_not_started = true;
    r.model_quiescent = r.output_quiescent = true;
    CommitTerminalLocked(r, Terminal::kCancelled);
  }
  if (active_) BeginCancelLocked(*active_);
  if (asr_token_.valid() && !asr_facts_[static_cast<size_t>(AsrFact::kModelQuiescent)]) {
    const bool queued = std::any_of(actions_.begin(), actions_.end(), [this](const Action& a) {
      return a.kind == ActionKind::kDrainAsr && TokenMatchesLocked(a.owner_token, asr_token_);
    });
    if (!queued) { Action a; a.kind = ActionKind::kDrainAsr; a.owner = Owner::kAsr;
      a.owner_token = asr_token_; a.asr_session = asr_session_; QueueLocked(std::move(a)); }
  }
  ReconcileRequestLocked();
  if (!boot_token_.valid() && !active_ && !asr_token_.valid() && compute_owner_ == Owner::kNone)
    ScheduleShutdownLocked();
  return Status::kAccepted;
}

std::optional<Action> VoiceModeController::TakeNextAction() {
  std::lock_guard<std::mutex> lock(mutex_);
  if (actions_.empty()) return {};
  Action action = std::move(actions_.front());
  actions_.pop_front();
  if (faulted_ && action.kind != ActionKind::kCancelTts &&
      action.kind != ActionKind::kCancelOutput && action.kind != ActionKind::kDrainAsr &&
      action.kind != ActionKind::kShutdownOwner) return {};
  if (action.kind == ActionKind::kInitAsr || action.kind == ActionKind::kInitTts) {
    if (shutdown_requested_) return {};
    if (compute_owner_ != Owner::kNone) { EnterFaultLocked(); return {}; }
    action.owner_token = NewTokenLocked(action.owner, {}, {});
    if (!action.owner_token.valid()) { EnterFaultLocked(); return {}; }
    action.owner_token.parent_serial_ = 0;
    compute_owner_ = action.owner;
    boot_token_ = action.owner_token;
  } else if (action.kind == ActionKind::kStartAsr) {
    if (compute_owner_ != Owner::kNone) { EnterFaultLocked(); return {}; }
    action.owner_token = NewTokenLocked(Owner::kAsr, {}, action.asr_session);
    if (!action.owner_token.valid()) { EnterFaultLocked(); return {}; }
    asr_token_ = action.owner_token;
    compute_owner_ = Owner::kAsr;
    mode_ = Mode::kAsrActive;
  } else if (action.kind == ActionKind::kPrepareTts) {
    if (!active_ || active_->cancel_accepted || compute_owner_ != Owner::kNone) return {};
    action.owner_token = NewTokenLocked(Owner::kTts, active_->key, {});
    if (!action.owner_token.valid()) { EnterFaultLocked(); return {}; }
    active_->model_token = action.owner_token;
    active_->model_granted = true;
    compute_owner_ = Owner::kTts;
    mode_ = Mode::kTtsPreparing;
  } else if (action.kind == ActionKind::kConfigureOutput) {
    if (!active_ || active_->cancel_accepted || active_->output_granted) return {};
    action.owner_token = NewTokenLocked(Owner::kOutput, active_->key, {});
    if (!action.owner_token.valid()) { EnterFaultLocked(); return {}; }
    active_->output_token = action.owner_token;
    active_->output_granted = true;
    output_started_ = true;
  } else if (action.kind == ActionKind::kGenerateSegment) {
    if (!active_ || active_->cancel_accepted || compute_owner_ != Owner::kTts ||
        active_borrow_ ||
        !active_->plan_ready || active_->segment_awaiting_send_ack || active_->generated_ready)
      return {};
    action.borrow_token = NewTokenLocked(Owner::kTts, active_->key, {},
                                         active_->model_token.serial_);
    if (!action.borrow_token.valid()) { EnterFaultLocked(); return {}; }
    active_borrow_ = std::make_pair(action.borrow_token, action.segment_seq);
    active_->generate_in_flight = true;
    compute_owner_ = Owner::kTts;
  } else if (action.kind == ActionKind::kPublishSegment) {
    if (!active_ || active_->cancel_accepted || handoff_ || !active_->generated_ready ||
        active_->generated_segment_seq != action.segment_seq || !active_->output_configured)
      return {};
    if (next_handoff_serial_ == 0 || next_handoff_serial_ == std::numeric_limits<uint64_t>::max()) {
      EnterFaultLocked(); return {};
    }
    action.handoff_serial = next_handoff_serial_++;
    handoff_ = PendingHandoff{action.handoff_serial, active_->key, action.segment_seq,
                              action.segment_seq + 1 == active_->total_segments};
    active_->generated_ready = false;
  } else if (action.kind == ActionKind::kFinishInput) {
    if (!active_ || active_->cancel_accepted || !active_->last_segment_enqueued ||
        active_->finish_input_sent) return {};
    active_->finish_input_sent = true;
    action.owner_token = active_->output_token;
    action.native_frames = active_->frames_enqueued;
    action.native_frames_known = active_->frames_enqueued_known;
  } else if (action.kind == ActionKind::kCancelOutput) {
    if (!active_ || action.request != active_->key || !active_->output_granted ||
        !TokenMatchesLocked(action.owner_token, active_->output_token) || active_->output_quiescent) return {};
    active_->output_cancel_queued = true;
  } else if (action.kind == ActionKind::kCancelTts) {
    if (!active_ || action.request != active_->key || !active_->model_granted ||
        !TokenMatchesLocked(action.owner_token, active_->model_token) || active_->model_quiescent) return {};
  } else if (action.kind == ActionKind::kDrainAsr) {
    if (!IsAsrTokenLocked(asr_token_)) return {};
    action.owner_token = asr_token_;
  } else if (action.kind == ActionKind::kShutdownOwner) {
    const size_t index = static_cast<size_t>(action.owner);
    if (index >= shutdown_tokens_.size() || shutdown_done_[index] ||
        shutdown_tokens_[index].valid() || compute_owner_ != Owner::kNone) return {};
    action.owner_token = NewTokenLocked(action.owner, {}, {});
    if (!action.owner_token.valid()) { EnterFaultLocked(); return {}; }
    shutdown_tokens_[index] = action.owner_token;
    compute_owner_ = action.owner;
  }
  return action;
}

Status VoiceModeController::ReportBootInit(const OwnerToken& token, bool success) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!TokenMatchesLocked(token, boot_token_) || compute_owner_ != token.owner()) return Status::kStale;
  compute_owner_ = Owner::kNone;
  boot_token_ = {};
  if (!success) { EnterFaultLocked(); return Status::kFault; }
  if (token.owner() == Owner::kAsr) asr_initialized_ = true;
  else if (token.owner() == Owner::kTts) tts_initialized_ = true;
  else return Status::kInvalid;
  if (faulted_) { mode_ = Mode::kFault; return Status::kFault; }
  if (shutdown_requested_) { ScheduleShutdownLocked(); return Status::kAccepted; }
  if (token.owner() == Owner::kAsr) {
    Action a; a.kind = ActionKind::kInitTts; a.owner = Owner::kTts; QueueLocked(std::move(a));
  } else if (token.owner() == Owner::kTts) {
    TryBecomeReadyLocked();
  }
  return Status::kAccepted;
}

Status VoiceModeController::ReportShutdownOwner(const OwnerToken& token,
                                                 bool resources_safe) {
  std::lock_guard<std::mutex> lock(mutex_);
  const size_t index = static_cast<size_t>(token.owner());
  if (index >= shutdown_tokens_.size() || !TokenMatchesLocked(token, shutdown_tokens_[index]) ||
      !shutdown_requested_) return Status::kStale;
  if (!resources_safe) { EnterFaultLocked(); return Status::kFault; }
  shutdown_tokens_[index] = {};
  shutdown_done_[index] = true;
  if (compute_owner_ == token.owner()) compute_owner_ = Owner::kNone;
  if (shutdown_done_[static_cast<size_t>(Owner::kAsr)] &&
      shutdown_done_[static_cast<size_t>(Owner::kTts)]) mode_ = Mode::kStopped;
  else ScheduleShutdownLocked();
  return Status::kAccepted;
}

Status VoiceModeController::ReportAsrStarted(const OwnerToken& token, bool success) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!IsAsrTokenLocked(token) || compute_owner_ != Owner::kAsr) return Status::kStale;
  if (!success) {
    asr_failed_ = true;
    asr_facts_[static_cast<size_t>(AsrFact::kFailed)] = true;
    if (!shutdown_requested_ && !faulted_) mode_ = Mode::kAsrDraining;
    return Status::kFault;
  }
  if (!shutdown_requested_ && !faulted_) mode_ = Mode::kAsrActive;
  return Status::kAccepted;
}

Status VoiceModeController::ReportAsrFact(const OwnerToken& token, AsrFact fact) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!IsAsrTokenLocked(token)) return Status::kStale;
  const size_t index = static_cast<size_t>(fact);
  if (index >= asr_facts_.size()) return Status::kInvalid;
  asr_facts_[index] = true;
  if (fact == AsrFact::kFailed) asr_failed_ = true;
  if (fact == AsrFact::kSourceEof && !shutdown_requested_ && !faulted_) mode_ = Mode::kAsrDraining;
  UpdateAsrDrainLocked();
  return Status::kAccepted;
}

bool VoiceModeController::CanCompletePlanLocked(const OwnerToken& token) const {
  return active_ && mode_ == Mode::kTtsPreparing && !faulted_ && !shutdown_requested_ &&
         compute_owner_ == Owner::kTts && !active_borrow_ && !active_->cancel_accepted &&
         !active_->plan_ready && IsActiveTokenLocked(token, Owner::kTts) &&
         token.serial_ == active_->model_token.serial_;
}

Status VoiceModeController::ReportTtsPlanReady(const OwnerToken& token,
                                                uint32_t total_segments) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!CanCompletePlanLocked(token)) return Status::kStale;
  if (!total_segments) { active_->terminal = Terminal::kError; BeginCancelLocked(*active_); ReconcileRequestLocked(); return Status::kInvalid; }
  active_->plan_ready = true;
  active_->total_segments = total_segments;
  mode_ = Mode::kTtsPreparing;
  Action configure; configure.kind = ActionKind::kConfigureOutput; configure.owner = Owner::kOutput;
  configure.request = active_->key; configure.total_segments = total_segments;
  QueueLocked(std::move(configure));
  return Status::kAccepted;
}

Status VoiceModeController::ReportTtsPlanFailed(const OwnerToken& token) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!CanCompletePlanLocked(token)) return Status::kStale;
  active_->terminal = Terminal::kError;
  BeginCancelLocked(*active_);
  ReconcileRequestLocked();
  return Status::kAccepted;
}

Status VoiceModeController::ReportSegmentGenerated(const OwnerToken& borrow,
                                                    uint32_t seq, bool success) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!active_ || !active_borrow_ || active_borrow_->first.serial_ != borrow.serial_ ||
      !TokenMatchesLocked(borrow, active_borrow_->first) || active_borrow_->second != seq)
    return Status::kStale;
  active_borrow_.reset();
  active_->generate_in_flight = false;
  if (active_->cancel_accepted) { ReconcileRequestLocked(); return Status::kStale; }
  if (!success) {
    active_->terminal = Terminal::kError;
    BeginCancelLocked(*active_);
    ReconcileRequestLocked();
    return Status::kFault;
  }
  if (seq != active_->expected_segment_seq || seq >= active_->total_segments) return Status::kInvalid;
  active_->generated_ready = true;
  active_->generated_segment_seq = seq;
  Action publish; publish.kind = ActionKind::kPublishSegment; publish.owner = Owner::kOutput;
  publish.request = active_->key; publish.segment_seq = seq;
  QueueLocked(std::move(publish));
  mode_ = Mode::kTtsActive;
  return Status::kAccepted;
}

Status VoiceModeController::ReportOutputConfigured(const OwnerToken& token) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!active_ || !active_->output_granted || !TokenMatchesLocked(token, active_->output_token) ||
      token.owner() != Owner::kOutput) return Status::kStale;
  if (active_->output_configure_reported || !active_->plan_ready) return Status::kStale;
  if (active_->cancel_accepted) return Status::kStale;
  active_->output_configure_reported = true;
  active_->output_configured = true;
  if (active_->generated_ready) {
    Action a; a.kind = ActionKind::kPublishSegment; a.owner = Owner::kOutput;
    a.request = active_->key; a.segment_seq = active_->generated_segment_seq; QueueLocked(std::move(a));
  } else if (active_->plan_ready && !active_->cancel_accepted) {
    Action a; a.kind = ActionKind::kGenerateSegment; a.owner = Owner::kTts;
    a.request = active_->key; a.segment_seq = active_->expected_segment_seq;
    a.total_segments = active_->total_segments; a.owner_token = active_->model_token;
    QueueLocked(std::move(a));
  }
  return Status::kAccepted;
}

Status VoiceModeController::ReportOutputEnqueued(uint64_t handoff_serial,
                                                  const RequestKey& request,
                                                  uint32_t seq,
                                                  bool accepted,
                                                  uint64_t native_frames,
                                                  bool frames_known) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!handoff_ || handoff_->serial != handoff_serial || !active_ ||
      !(handoff_->request == active_->key) || !(handoff_->request == request) ||
      handoff_->seq != seq) return Status::kStale;
  const PendingHandoff h = *handoff_;
  if (h.fenced || active_->cancel_accepted) {
    if (accepted) { EnterFaultLocked(); return Status::kFault; }
    handoff_.reset();
    active_->generated_ready = false;
    ReconcileRequestLocked();
    return Status::kAccepted;
  }
  handoff_.reset();
  if (!accepted) {
    active_->terminal = Terminal::kError;
    BeginCancelLocked(*active_);
    ReconcileRequestLocked();
    return Status::kFault;
  }
  active_->enqueued_segments++;
  if (!frames_known || std::numeric_limits<uint64_t>::max() - active_->frames_enqueued < native_frames) {
    active_->frames_enqueued = 0;
    active_->frames_enqueued_known = false;
  } else {
    active_->frames_enqueued += native_frames;
  }
  if (h.final_segment) {
    active_->last_segment_enqueued = true;
    if (!active_->cancel_accepted) {
      Action finish; finish.kind = ActionKind::kFinishInput; finish.owner = Owner::kOutput;
      finish.request = active_->key; QueueLocked(std::move(finish));
    }
    mode_ = Mode::kOutputDraining;
  } else {
    active_->segment_awaiting_send_ack = true;
  }
  return Status::kAccepted;
}

Status VoiceModeController::ReportSegmentSent(const OwnerToken& output_token,
                                               const RequestKey& request,
                                               uint32_t seq,
                                               const SegmentSendAck& ack) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!active_ || active_->key != request || !active_->output_granted ||
      !TokenMatchesLocked(output_token, active_->output_token) || !ack.backend_observed ||
      seq >= active_->total_segments || seq >= active_->enqueued_segments ||
      seq != active_->sent_segments ||
      (seq + 1 < active_->total_segments && !active_->segment_awaiting_send_ack) ||
      active_->output_quiescent) return Status::kStale;
  if (seq + 1 < active_->total_segments) active_->segment_awaiting_send_ack = false;
  ++active_->sent_segments;
  if (ack.frames_known && std::numeric_limits<uint64_t>::max() - active_->frames_sent >= ack.physical_frames)
    active_->frames_sent += ack.physical_frames;
  else
    active_->frames_unknown++;
  if (!active_->cancel_accepted && seq + 1 < active_->total_segments) {
    active_->expected_segment_seq = seq + 1;
    Action generate; generate.kind = ActionKind::kGenerateSegment; generate.owner = Owner::kTts;
    generate.request = active_->key; generate.segment_seq = active_->expected_segment_seq;
    generate.total_segments = active_->total_segments; generate.owner_token = active_->model_token;
    QueueLocked(std::move(generate));
  }
  return Status::kAccepted;
}

Status VoiceModeController::ReportModelQuiescent(const OwnerToken& token) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!active_ || !active_->model_granted || !TokenMatchesLocked(token, active_->model_token))
    return Status::kStale;
  if (active_borrow_ || active_->generate_in_flight ||
      (!active_->cancel_accepted && !active_->last_segment_enqueued &&
       !(handoff_ && handoff_->request == active_->key &&
         handoff_->seq + 1 == active_->total_segments)))
    return Status::kStale;
  active_->model_quiescent = true;
  ReconcileRequestLocked();
  return Status::kAccepted;
}

Status VoiceModeController::ReportOutputQuiescent(const OwnerToken& token,
                                                   const OutputDrainEvidence& evidence) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!active_ || !active_->output_granted || !TokenMatchesLocked(token, active_->output_token))
    return Status::kStale;
  if ((!active_->cancel_accepted && (active_borrow_ || active_->generate_in_flight)) || handoff_ ||
      (!active_->cancel_accepted && (!active_->last_segment_enqueued || !active_->finish_input_sent)))
    return Status::kStale;
  const bool no_frames = evidence.backend_observed && evidence.no_frames_submitted && evidence.dma_no_further_read &&
      evidence.no_route_or_dma_action && evidence.prior_silence_still_valid &&
      evidence.fifo_empty && evidence.guard_elapsed && evidence.callbacks_released;
  const bool drained = evidence.backend_observed && evidence.dma_no_further_read &&
      evidence.fifo_empty && evidence.final_frame_observed && evidence.guard_elapsed &&
      evidence.callbacks_released;
  if (!no_frames && !drained) { EnterFaultLocked(); return Status::kFault; }
  if (no_frames && (!active_->cancel_accepted || evidence.final_frame_observed ||
      evidence.physical_frames_sent != 0 || evidence.frames_unknown != 0 ||
      active_->frames_sent != 0 || active_->frames_unknown != 0)) return Status::kInvalid;
  if (evidence.physical_frames_sent < active_->frames_sent ||
      evidence.frames_unknown < active_->frames_unknown) return Status::kInvalid;
  active_->output_quiescent = true;
  active_->frames_sent = evidence.physical_frames_sent;
  active_->frames_unknown = evidence.frames_unknown;
  ReconcileRequestLocked();
  return Status::kAccepted;
}

Status VoiceModeController::ReportTimeout(const OwnerToken& token) {
  std::lock_guard<std::mutex> lock(mutex_);
  bool live = TokenMatchesLocked(token, boot_token_) || TokenMatchesLocked(token, asr_token_);
  if (active_) {
    live = live || TokenMatchesLocked(token, active_->model_token) ||
        TokenMatchesLocked(token, active_->output_token) ||
        (active_borrow_ && TokenMatchesLocked(token, active_borrow_->first));
  }
  for (const auto& shutdown : shutdown_tokens_) live = live || TokenMatchesLocked(token, shutdown);
  if (!live) return Status::kStale;
  EnterFaultLocked();
  return Status::kFault;
}

Status VoiceModeController::ReportTerminalDelivered(const RequestKey& request) {
  std::lock_guard<std::mutex> lock(mutex_);
  for (auto& terminal : terminals_) {
    if (terminal && terminal->request == request) { terminal->delivered = true; return Status::kAccepted; }
  }
  return Status::kNotFound;
}

Snapshot VoiceModeController::QueryState() const {
  std::lock_guard<std::mutex> lock(mutex_);
  Snapshot s;
  s.mode = mode_; s.compute_owner = compute_owner_; s.asr_session = asr_session_;
  if (active_) s.active_request = active_->key;
  if (pending_) s.pending_request = pending_->key;
  s.asr_source_eof = asr_facts_[static_cast<size_t>(AsrFact::kSourceEof)];
  s.asr_final_handled = asr_facts_[static_cast<size_t>(AsrFact::kFinalHandled)];
  s.asr_model_quiescent = asr_facts_[static_cast<size_t>(AsrFact::kModelQuiescent)];
  s.asr_dma_safe = asr_facts_[static_cast<size_t>(AsrFact::kDmaSafe)];
  s.asr_queue_safe = asr_facts_[static_cast<size_t>(AsrFact::kQueueSafe)];
  if (active_) {
    s.cancel_accepted = active_->cancel_accepted;
    s.finish_input_sent = active_->finish_input_sent;
    s.expected_segment_seq = active_->expected_segment_seq;
    s.enqueued_segments = active_->enqueued_segments;
    s.frames_enqueued = active_->frames_enqueued;
    s.frames_sent = active_->frames_sent;
    s.frames_unknown = active_->frames_unknown;
  }
  s.terminal_count = std::count_if(terminals_.begin(), terminals_.end(), [](const auto& r) { return r.has_value(); });
  s.asr_initialized = asr_initialized_; s.tts_initialized = tts_initialized_;
  s.output_started = output_started_; s.faulted = faulted_;
  return s;
}

std::vector<TerminalRecord> VoiceModeController::TerminalRecords() const {
  std::lock_guard<std::mutex> lock(mutex_);
  std::vector<TerminalRecord> result;
  for (const auto& record : terminals_) if (record) result.push_back(*record);
  return result;
}

OwnerToken VoiceModeController::NewTokenLocked(Owner owner,
                                                const RequestKey& request,
                                                const AsrSession& session,
                                                uint64_t parent_serial) {
  OwnerToken token;
  if (next_token_serial_ == 0 || next_token_serial_ == std::numeric_limits<uint64_t>::max()) {
    return token;
  }
  token.instance_ = instance_id_; token.serial_ = next_token_serial_++;
  token.parent_serial_ = parent_serial; token.owner_ = owner;
  token.request_ = request; token.asr_session_ = session;
  return token;
}

bool VoiceModeController::IsCurrentLocked(const RequestKey& request) const {
  if (request.instance != instance_id_) return false;
  if ((active_ && active_->key == request) || (pending_ && pending_->key == request)) return true;
  for (const auto& t : terminals_) if (t && t->request == request) return true;
  return false;
}

bool VoiceModeController::IsActiveTokenLocked(const OwnerToken& token, Owner owner) const {
  return token.valid() && token.instance_ == instance_id_ && token.owner_ == owner &&
         active_ && token.request_ == active_->key;
}

bool VoiceModeController::IsAsrTokenLocked(const OwnerToken& token) const {
  return token.valid() && token.instance_ == instance_id_ && token.owner_ == Owner::kAsr &&
         token.serial_ == asr_token_.serial_ && token.asr_session_ == asr_session_;
}

bool VoiceModeController::TokenMatchesLocked(const OwnerToken& a, const OwnerToken& b) const {
  return a.valid() && b.valid() && a.instance_ == instance_id_ && b.instance_ == instance_id_ &&
      a.serial_ == b.serial_ && a.parent_serial_ == b.parent_serial_ && a.owner_ == b.owner_ &&
      a.request_ == b.request_ && a.asr_session_ == b.asr_session_;
}

void VoiceModeController::QueueLocked(Action action) { actions_.push_back(std::move(action)); }

void VoiceModeController::StartActiveRequestLocked() {
  if (!active_ || active_->cancel_accepted || active_->waiting_for_asr ||
      compute_owner_ != Owner::kNone || faulted_) return;
  mode_ = Mode::kTtsPreparing;
  Action prepare; prepare.kind = ActionKind::kPrepareTts; prepare.owner = Owner::kTts;
  prepare.request = active_->key; prepare.text = active_->text; QueueLocked(std::move(prepare));
}

void VoiceModeController::BeginCancelLocked(RequestState& request) {
  if (request.cancel_accepted) return;
  request.cancel_accepted = true;
  if (request.terminal == Terminal::kDone) request.terminal = Terminal::kCancelled;
  if (!request.model_granted) request.model_not_started = true;
  if (!request.output_granted) request.output_not_started = true;
  // Remove queued work for this request; work already taken is fenced by token/handoff.
  actions_.erase(std::remove_if(actions_.begin(), actions_.end(), [&request](const Action& action) {
    return action.request == request.key && action.kind != ActionKind::kCancelOutput &&
           action.kind != ActionKind::kCancelTts;
  }), actions_.end());
  if (handoff_ && handoff_->request == request.key) handoff_->fenced = true;
  request.generated_ready = false;
  if (request.model_granted && !request.model_quiescent && !request.model_cancel_queued) {
    Action cancel; cancel.kind = ActionKind::kCancelTts; cancel.owner = Owner::kTts;
    cancel.request = request.key; cancel.owner_token = request.model_token;
    request.model_cancel_queued = true; QueueLocked(std::move(cancel));
  }
  if (request.output_granted && !request.output_cancel_queued) {
    Action cancel; cancel.kind = ActionKind::kCancelOutput; cancel.owner = Owner::kOutput;
    cancel.request = request.key; cancel.owner_token = request.output_token;
    request.output_cancel_queued = true; QueueLocked(std::move(cancel));
  }
}

void VoiceModeController::ReconcileRequestLocked() {
  if (!active_) return;
  RequestState& r = *active_;
  const bool model_safe = r.model_quiescent || r.model_not_started;
  const bool output_safe = r.output_quiescent || r.output_not_started;
  if (!model_safe || !output_safe) {
    mode_ = faulted_ ? Mode::kFault :
        (shutdown_requested_ ? Mode::kStopping :
         (r.output_granted ? Mode::kOutputDraining : Mode::kTtsPreparing));
    return;
  }
  const Terminal outcome = r.terminal;
  CommitTerminalLocked(r, outcome);
  actions_.erase(std::remove_if(actions_.begin(), actions_.end(), [&r](const Action& action) {
    return action.request == r.key;
  }), actions_.end());
  if (compute_owner_ == Owner::kTts) compute_owner_ = Owner::kNone;
  if (active_borrow_ && active_borrow_->first.request_ == r.key) active_borrow_.reset();
  active_.reset();
  if (faulted_) { mode_ = Mode::kFault; return; }
  if (shutdown_requested_) { ScheduleShutdownLocked(); return; }
  if (pending_) PromotePendingLocked();
  else TryBecomeReadyLocked();
}

void VoiceModeController::CommitTerminalLocked(RequestState& r, Terminal terminal) {
  if (r.terminal_committed) return;
  for (auto& slot : terminals_) {
    if (!slot) {
      slot = TerminalRecord{r.key, terminal, r.frames_sent, r.frames_unknown, false};
      r.terminal_committed = true;
      return;
    }
  }
  faulted_ = true;
  mode_ = Mode::kFault;
}

void VoiceModeController::EnterFaultLocked() {
  faulted_ = true;
  actions_.erase(std::remove_if(actions_.begin(), actions_.end(), [](const Action& action) {
    return action.kind != ActionKind::kCancelTts && action.kind != ActionKind::kCancelOutput &&
           action.kind != ActionKind::kDrainAsr;
  }), actions_.end());
  if (pending_) {
    RequestState rejected = std::move(*pending_);
    pending_.reset();
    rejected.model_not_started = rejected.output_not_started = true;
    rejected.model_quiescent = rejected.output_quiescent = true;
    CommitTerminalLocked(rejected, Terminal::kError);
  }
  if (active_) {
    if (!active_->cancel_accepted && active_->terminal == Terminal::kDone)
      active_->terminal = Terminal::kError;
    BeginCancelLocked(*active_);
    ReconcileRequestLocked();
  }
  if (asr_token_.valid() && !asr_facts_[static_cast<size_t>(AsrFact::kModelQuiescent)]) {
    const bool queued = std::any_of(actions_.begin(), actions_.end(), [this](const Action& action) {
      return action.kind == ActionKind::kDrainAsr && TokenMatchesLocked(action.owner_token, asr_token_);
    });
    if (!queued) { Action drain; drain.kind = ActionKind::kDrainAsr; drain.owner = Owner::kAsr;
      drain.owner_token = asr_token_; drain.asr_session = asr_session_; QueueLocked(std::move(drain)); }
  }
  mode_ = Mode::kFault;
}

void VoiceModeController::PromotePendingLocked() {
  if (!pending_ || active_) return;
  active_ = std::move(pending_);
  pending_.reset();
  StartActiveRequestLocked();
}

void VoiceModeController::TryBecomeReadyLocked() {
  if (shutdown_requested_) { ScheduleShutdownLocked(); return; }
  if (faulted_) { mode_ = Mode::kFault; return; }
  if (asr_session_active_) {
    if (mode_ != Mode::kAsrStarting && mode_ != Mode::kAsrDraining) mode_ = Mode::kAsrActive;
    return;
  }
  mode_ = Mode::kReady;
}

void VoiceModeController::UpdateAsrDrainLocked() {
  const bool source = asr_facts_[static_cast<size_t>(AsrFact::kSourceEof)];
  const bool final = asr_facts_[static_cast<size_t>(AsrFact::kFinalHandled)];
  const bool model = asr_facts_[static_cast<size_t>(AsrFact::kModelQuiescent)];
  const bool dma = asr_facts_[static_cast<size_t>(AsrFact::kDmaSafe)];
  const bool queue = asr_facts_[static_cast<size_t>(AsrFact::kQueueSafe)];
  if (!source || !model || !dma || !queue || (!asr_failed_ && !final)) return;
  asr_token_ = {};
  asr_session_active_ = false;
  if (compute_owner_ == Owner::kAsr) compute_owner_ = Owner::kNone;
  if (asr_failed_) {
    if (active_ && active_->waiting_for_asr) {
      RequestState failed = std::move(*active_); active_.reset();
      failed.model_not_started = failed.output_not_started = true;
      failed.model_quiescent = failed.output_quiescent = true;
      CommitTerminalLocked(failed, Terminal::kAsrFailed);
    }
    if (pending_) { RequestState failed = std::move(*pending_); pending_.reset();
      failed.model_not_started = failed.output_not_started = true;
      failed.model_quiescent = failed.output_quiescent = true;
      CommitTerminalLocked(failed, Terminal::kAsrFailed); }
    if (shutdown_requested_) ScheduleShutdownLocked(); else TryBecomeReadyLocked();
    return;
  }
  if (active_ && active_->waiting_for_asr) {
    active_->waiting_for_asr = false;
    StartActiveRequestLocked();
  } else if (pending_) PromotePendingLocked();
  else if (shutdown_requested_) ScheduleShutdownLocked();
  else TryBecomeReadyLocked();
}

void VoiceModeController::ScheduleShutdownLocked() {
  if (!shutdown_requested_ || active_ || asr_token_.valid() ||
      boot_token_.valid() || compute_owner_ != Owner::kNone) return;
  const Owner owners[] = {Owner::kAsr, Owner::kTts};
  const bool initialized[] = {asr_initialized_, tts_initialized_};
  for (size_t i = 0; i < 2; ++i) {
    const size_t index = static_cast<size_t>(owners[i]);
    if (!initialized[i]) { shutdown_done_[index] = true; continue; }
    if (shutdown_done_[index] || shutdown_tokens_[index].valid()) continue;
    const bool queued = std::any_of(actions_.begin(), actions_.end(), [owners, i](const Action& action) {
      return action.kind == ActionKind::kShutdownOwner && action.owner == owners[i];
    });
    if (!queued) { Action action; action.kind = ActionKind::kShutdownOwner; action.owner = owners[i]; QueueLocked(std::move(action)); }
    return;  // destroy initialized owners sequentially under the same permit
  }
  if (shutdown_done_[static_cast<size_t>(Owner::kAsr)] &&
      shutdown_done_[static_cast<size_t>(Owner::kTts)]) mode_ = Mode::kStopped;
}

void VoiceModeController::ReapDeliveredTerminalsLocked() {
  for (auto& t : terminals_) if (t && t->delivered) t.reset();
}

}  // namespace asr::voice
