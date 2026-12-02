#pragma once

#include <array>
#include <cstdint>
#include <deque>
#include <mutex>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace asr::voice {

enum class Mode : uint8_t {
  kBoot,
  kReady,
  kAsrStarting,
  kAsrActive,
  kAsrDraining,
  kTtsPreparing,
  kTtsActive,
  kOutputDraining,
  kFault,
  kStopping,
  kStopped,
};

enum class Owner : uint8_t { kNone, kAsr, kTts, kOutput };

enum class Status : uint8_t {
  kAccepted,
  kBusy,
  kNotReady,
  kNotFound,
  kStale,
  kInvalid,
  kFault,
  kCounterExhausted,
};

enum class ActionKind : uint8_t {
  kInitAsr,
  kInitTts,
  kStartAsr,
  kDrainAsr,
  kPrepareTts,
  kConfigureOutput,
  kGenerateSegment,
  kPublishSegment,
  kFinishInput,
  kCancelTts,
  kCancelOutput,
  kShutdownOwner,
};

enum class AsrFact : uint8_t {
  kSourceEof,
  kFinalHandled,
  kModelQuiescent,
  kDmaSafe,
  kQueueSafe,
  kFailed,
};

enum class Terminal : uint8_t { kDone, kCancelled, kError, kAsrFailed };

struct AsrSession {
  uint64_t session_id = 0;
  uint64_t capture_epoch = 0;
  uint64_t stream_generation = 0;

  bool operator==(const AsrSession& other) const noexcept;
};

struct RequestKey {
  uint64_t instance = 0;
  uint64_t generation = 0;
  std::string request_id;

  bool operator==(const RequestKey& other) const noexcept;
  bool operator!=(const RequestKey& other) const noexcept {
    return !(*this == other);
  }
};

class VoiceModeController;

class OwnerToken {
 public:
  OwnerToken() = default;
  bool valid() const noexcept { return serial_ != 0; }
  Owner owner() const noexcept { return owner_; }
  const RequestKey& request() const noexcept { return request_; }
  const AsrSession& asr_session() const noexcept { return asr_session_; }

 private:
  friend class VoiceModeController;
  uint64_t instance_ = 0;
  uint64_t serial_ = 0;
  uint64_t parent_serial_ = 0;
  Owner owner_ = Owner::kNone;
  RequestKey request_;
  AsrSession asr_session_;
};

struct Action {
  ActionKind kind = ActionKind::kDrainAsr;
  Owner owner = Owner::kNone;
  RequestKey request;
  AsrSession asr_session;
  uint32_t segment_seq = 0;
  uint32_t total_segments = 0;
  uint64_t handoff_serial = 0;
  uint64_t native_frames = 0;
  bool native_frames_known = true;
  OwnerToken owner_token;
  OwnerToken borrow_token;
  std::string text;
};

struct SubmitResult {
  Status status = Status::kInvalid;
  RequestKey request;
};

struct SegmentSendAck {
  bool backend_observed = false;
  bool frames_known = false;
  uint64_t physical_frames = 0;
};

struct OutputDrainEvidence {
  bool backend_observed = false;
  bool dma_no_further_read = false;
  bool fifo_empty = false;
  bool final_frame_observed = false;
  bool guard_elapsed = false;
  bool callbacks_released = false;
  bool no_frames_submitted = false;
  bool no_route_or_dma_action = false;
  bool prior_silence_still_valid = false;
  uint64_t physical_frames_sent = 0;
  uint64_t frames_unknown = 0;
};

struct TerminalRecord {
  RequestKey request;
  Terminal terminal = Terminal::kError;
  uint64_t frames_sent = 0;
  uint64_t frames_unknown = 0;
  bool delivered = false;
};

struct Snapshot {
  Mode mode = Mode::kBoot;
  Owner compute_owner = Owner::kNone;
  AsrSession asr_session;
  std::optional<RequestKey> active_request;
  std::optional<RequestKey> pending_request;
  bool asr_source_eof = false;
  bool asr_final_handled = false;
  bool asr_model_quiescent = false;
  bool asr_dma_safe = false;
  bool asr_queue_safe = false;
  bool cancel_accepted = false;
  bool finish_input_sent = false;
  uint32_t expected_segment_seq = 0;
  uint32_t enqueued_segments = 0;
  uint64_t frames_enqueued = 0;
  uint64_t frames_sent = 0;
  uint64_t frames_unknown = 0;
  size_t terminal_count = 0;
  bool asr_initialized = false;
  bool tts_initialized = false;
  bool output_started = false;
  bool faulted = false;
};

// Host/mock M9.V01 core for DUAL_RESIDENT_SERIAL only. Actions transfer work
// to existing owners; this class never calls a model, playback device, or DMA.
class VoiceModeController {
 public:
  explicit VoiceModeController(uint64_t instance_id);

  Status Boot();
  SubmitResult RequestSpeak(std::string text,
                            std::optional<AsrSession> asr_session = {});
  Status RequestCancel(const RequestKey& request);
  Status RequestStartAsr(const AsrSession& session, std::string profile);
  Status RequestShutdown();

  std::optional<Action> TakeNextAction();

  Status ReportBootInit(const OwnerToken& token, bool success);
  Status ReportShutdownOwner(const OwnerToken& token, bool resources_safe);
  Status ReportAsrStarted(const OwnerToken& token, bool success);
  Status ReportAsrFact(const OwnerToken& token, AsrFact fact);
  Status ReportTtsPlanReady(const OwnerToken& token, uint32_t total_segments);
  Status ReportTtsPlanFailed(const OwnerToken& token);
  // Success means the adapter already owns an independent PCM block from M10.
  // A PublishSegment action subsequently authorizes offering that block to M11.
  Status ReportSegmentGenerated(const OwnerToken& borrow, uint32_t seq,
                                bool success);
  Status ReportOutputConfigured(const OwnerToken& output_token);
  Status ReportOutputEnqueued(uint64_t handoff_serial, const RequestKey& request,
                              uint32_t seq, bool accepted, uint64_t native_frames,
                              bool frames_known);
  Status ReportSegmentSent(const OwnerToken& output_token,
                           const RequestKey& request, uint32_t seq,
                           const SegmentSendAck& ack);
  Status ReportModelQuiescent(const OwnerToken& token);
  Status ReportOutputQuiescent(const OwnerToken& token,
                               const OutputDrainEvidence& evidence);
  Status ReportTimeout(const OwnerToken& token);
  Status ReportTerminalDelivered(const RequestKey& request);

  Snapshot QueryState() const;
  std::vector<TerminalRecord> TerminalRecords() const;

 private:
  struct RequestState {
    RequestKey key;
    std::string text;
    std::optional<AsrSession> bound_asr;
    OwnerToken model_token;
    OwnerToken output_token;
    bool waiting_for_asr = false;
    bool cancel_accepted = false;
    bool model_granted = false;
    bool model_not_started = false;
    bool model_quiescent = false;
    bool model_cancel_queued = false;
    bool output_granted = false;
    bool output_not_started = false;
    bool output_quiescent = false;
    bool plan_ready = false;
    bool generate_in_flight = false;
    bool generated_ready = false;
    bool output_configured = false;
    bool finish_input_sent = false;
    bool output_cancel_queued = false;
    bool output_configure_reported = false;
    bool terminal_committed = false;
    Terminal terminal = Terminal::kDone;
    uint32_t total_segments = 0;
    uint32_t expected_segment_seq = 0;
    uint32_t generated_segment_seq = 0;
    uint32_t enqueued_segments = 0;
    uint32_t sent_segments = 0;
    uint64_t frames_enqueued = 0;
    bool frames_enqueued_known = true;
    uint64_t frames_sent = 0;
    uint64_t frames_unknown = 0;
    bool last_segment_enqueued = false;
    bool segment_awaiting_send_ack = false;
  };

  struct PendingHandoff {
    uint64_t serial = 0;
    RequestKey request;
    uint32_t seq = 0;
    bool final_segment = false;
    bool fenced = false;
  };

  OwnerToken NewTokenLocked(Owner owner, const RequestKey& request,
                            const AsrSession& session,
                            uint64_t parent_serial = 0);
  bool IsCurrentLocked(const RequestKey& request) const;
  bool IsActiveTokenLocked(const OwnerToken& token, Owner owner) const;
  bool CanCompletePlanLocked(const OwnerToken& token) const;
  bool IsAsrTokenLocked(const OwnerToken& token) const;
  bool TokenMatchesLocked(const OwnerToken& a, const OwnerToken& b) const;
  void QueueLocked(Action action);
  void StartActiveRequestLocked();
  void BeginCancelLocked(RequestState& request);
  void ReconcileRequestLocked();
  void CommitTerminalLocked(RequestState& request, Terminal terminal);
  void EnterFaultLocked();
  void PromotePendingLocked();
  void TryBecomeReadyLocked();
  void ScheduleShutdownLocked();
  void UpdateAsrDrainLocked();
  void ReapDeliveredTerminalsLocked();

  const uint64_t instance_id_;
  mutable std::mutex mutex_;
  Mode mode_ = Mode::kBoot;
  Owner compute_owner_ = Owner::kNone;
  uint64_t next_generation_ = 1;
  uint64_t next_token_serial_ = 1;
  uint64_t next_handoff_serial_ = 1;
  bool boot_started_ = false;
  bool asr_initialized_ = false;
  bool tts_initialized_ = false;
  bool shutdown_requested_ = false;
  bool faulted_ = false;
  std::string asr_profile_;
  AsrSession asr_session_;
  std::array<bool, 6> asr_facts_{};
  bool asr_failed_ = false;
  bool asr_session_active_ = false;
  AsrSession last_asr_session_;
  OwnerToken boot_token_;
  OwnerToken asr_token_;
  std::array<OwnerToken, 3> shutdown_tokens_{};
  std::array<bool, 3> shutdown_done_{};
  std::optional<RequestState> active_;
  std::optional<RequestState> pending_;
  std::optional<PendingHandoff> handoff_;
  std::optional<std::pair<OwnerToken, uint32_t>> active_borrow_;
  std::deque<Action> actions_;
  std::array<std::optional<TerminalRecord>, 2> terminals_;
  bool output_started_ = false;
};

}  // namespace asr::voice
