#ifndef ASR_ACCELERATOR_PS_APP_SERVICE_SESSION_MANAGER_H_
#define ASR_ACCELERATOR_PS_APP_SERVICE_SESSION_MANAGER_H_

#include "runtime_bridge.h"

#include <functional>
#include <vector>

namespace asr::service {

enum class SessionState {
  kStarting, kRunning, kStopping, kDraining, kFinalizing, kAborting,
  kCompleted, kAborted, kInterrupted, kFailed
};
enum class Availability { kReady, kFault, kShuttingDown };

enum class CommandKind { kStart, kStop, kAbort };
struct CommandKey {
  std::string controller_id;
  std::string epoch;
  std::string request_id;
};
struct Command {
  CommandKey key;
  CommandKind kind;
  std::string body_sha256;  // Canonical, validated body from the control adapter.
  std::string session_id;
  std::string source_id;
  std::string runtime_mode;
  std::string bundle_id;
  std::uint32_t max_input_ms = 0;
  std::string reason;
};

enum class CommandOutcome {
  kAccepted, kRunning, kSucceeded, kFailed, kApplied,
  kAlreadyTerminal, kRuntimeFinalAlreadyPublished
};
struct CommandRecord {
  Command command;
  std::string session_id;
  CommandOutcome outcome;
};

enum class CommandStatus {
  kAwaitCommit, kExisting, kInvalid, kConflict, kStaleEpoch, kBusy,
  kUnsupported, kNotFound, kNotReady, kStorageUnavailable, kCapacity
};
struct CommandReply {
  CommandStatus status;
  std::optional<CommandRecord> record;
};

struct TerminalRecord {
  std::string session_id;
  SessionState state;
  std::string reason;
  TerminalEvidence evidence;
  std::optional<RuntimeResult> final;
};

struct Intent {
  CommandRecord record;
  std::optional<SessionConfig> new_session;
};
using JournalMutation = std::variant<Intent, CommandRecord, TerminalRecord>;
enum class CommitOutcome { kCommitted, kRejected, kUnknown };

class SessionJournal {
 public:
  virtual ~SessionJournal() = default;
  // These queries read the serialized owner's in-memory durable projection.
  virtual std::optional<CommandRecord> Lookup(const CommandKey&) const = 0;
  virtual bool Terminal(const std::string& session_id) const = 0;
  virtual std::size_t CommandCount(const std::string& epoch) const = 0;
  // Enqueue only. P8-003 owns commit, reservation and durable projection updates.
  // A start Intent is atomic with session.accepted. TerminalRecord is atomic
  // with final (if present), ended and applicable command outcomes.
  virtual bool Submit(std::uint64_t ticket, JournalMutation mutation) = 0;
};

struct SessionSnapshot {
  SessionConfig config;
  SessionState state;
  bool stop_pending = false;
  bool capture_stopped = false;
  std::optional<std::uint64_t> stop_observed_sample;
  std::optional<RuntimeResult> partial;
  std::string first_error;
};

// Single, serialized owner. Callbacks from storage/runtime are posted here;
// neither port may call back inline or block on I/O.
class SessionManager {
 public:
  SessionManager(SessionJournal& journal, RuntimeBridge& runtime,
                 std::vector<SourceProfile> sources, std::string command_epoch,
                 std::function<std::string()> new_session_id,
                 std::size_t max_commands, std::size_t max_text_bytes);

  CommandReply Submit(Command command);
  void OnCommit(std::uint64_t ticket, CommitOutcome outcome);
  void OnRuntime(RuntimeEvent event);
  void OnStartDeadline(const std::string& session_id);
  void OnDrainDeadline(const std::string& session_id);
  void RetryTerminalCommit();  // Invoke only after storage recovery and writer fencing.
  void Shutdown();
  bool ActivateCommittedCommandEpoch(std::string epoch);

  const std::optional<SessionSnapshot>& active() const noexcept { return active_; }
  Availability availability() const noexcept { return availability_; }
  bool storage_outcome_unknown() const noexcept { return storage_unknown_; }

 private:
  struct Write { std::uint64_t ticket; JournalMutation mutation; };
  bool WriteJournal(JournalMutation mutation);
  void Apply(Intent intent);
  void OnReady(const RuntimeReady& ready);
  void OnInputEnded(const InputEnded& eof);
  void OnResult(RuntimeResult result);
  void OnTerminal(TerminalEvidence evidence);
  void OnAbort(const RuntimeAbort& abort);
  void PumpJournal();
  void AbortRun(const std::string& request_id, const std::string& reason);
  void Fail(const std::string& reason, bool service_failure = true);
  bool IsActive(const std::string& session_id) const;
  bool IsCurrent(const RunIdentity& run) const;

  SessionJournal& journal_;
  RuntimeBridge& runtime_;
  const std::vector<SourceProfile> sources_;
  std::string epoch_;
  const std::function<std::string()> new_id_;
  const std::size_t max_commands_;
  const std::size_t max_text_bytes_;
  Availability availability_ = Availability::kReady;
  bool storage_unknown_ = false;
  bool service_failed_ = false;
  bool shutdown_ = false;
  bool stop_requested_ = false;
  bool stop_command_written_ = false;
  bool abort_command_written_ = false;
  bool capture_started_ = false;
  bool terminal_inflight_ = false;
  bool abort_inflight_ = false;
  bool abort_applied_ = false;
  bool runtime_final_published_ = false;
  std::uint64_t next_ticket_ = 1;
  std::optional<Write> write_;
  std::optional<SessionSnapshot> active_;
  std::optional<RunIdentity> run_;
  std::optional<InputEnded> input_end_;
  std::optional<RuntimeResult> final_;
  std::optional<TerminalEvidence> terminal_waiting_for_abort_;
  std::optional<CommandRecord> start_command_;
  std::optional<CommandRecord> abort_command_;
  std::optional<CommandRecord> start_update_;
  std::optional<CommandRecord> abort_update_;
  std::optional<TerminalRecord> terminal_;
};

}  // namespace asr::service

#endif
