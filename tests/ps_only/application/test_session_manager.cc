#include "session_manager.h"

#include <algorithm>
#include <deque>
#include <iostream>
#include <stdexcept>
#include <utility>

namespace {
using namespace asr::service;

constexpr const char* kEpoch = "test-command-epoch";
constexpr std::uint64_t kWindowSamples = 16000;

void Check(bool ok, const char* message) {
  if (!ok) throw std::runtime_error(message);
}

bool SameKey(const CommandKey& a, const CommandKey& b) {
  return a.controller_id == b.controller_id && a.epoch == b.epoch &&
         a.request_id == b.request_id;
}

class Journal : public SessionJournal {
 public:
  struct Pending { std::uint64_t ticket; JournalMutation mutation; };

  std::optional<CommandRecord> Lookup(const CommandKey& key) const override {
    const auto it = std::find_if(commands.begin(), commands.end(), [&](const auto& item) {
      return SameKey(item.command.key, key);
    });
    if (it != commands.end()) return *it;
    return std::nullopt;
  }

  bool Terminal(const std::string& id) const override {
    return std::any_of(terminals.begin(), terminals.end(), [&](const auto& item) {
      return item.session_id == id;
    });
  }

  std::size_t CommandCount(const std::string& epoch) const override {
    return static_cast<std::size_t>(std::count_if(commands.begin(), commands.end(),
        [&](const auto& item) { return item.command.key.epoch == epoch; }));
  }

  bool Submit(std::uint64_t ticket, JournalMutation mutation) override {
    pending.push_back({ticket, std::move(mutation)});
    return true;
  }

  void Complete(SessionManager& owner, CommitOutcome outcome = CommitOutcome::kCommitted) {
    Check(!pending.empty(), "expected a pending journal transaction");
    const auto item = std::move(pending.front());
    pending.pop_front();
    if (outcome == CommitOutcome::kCommitted) {
      // The acknowledgement follows the durable projection update.
      if (const auto* intent = std::get_if<Intent>(&item.mutation)) {
        Update(intent->record);
      } else if (const auto* command = std::get_if<CommandRecord>(&item.mutation)) {
        Update(*command);
      } else {
        terminals.push_back(std::get<TerminalRecord>(item.mutation));
      }
    }
    owner.OnCommit(item.ticket, outcome);
  }

  void CommitAll(SessionManager& owner) {
    for (int count = 0; !pending.empty(); ++count) {
      Check(count < 16, "unexpected journal transaction loop");
      Complete(owner);
    }
  }

  void Update(const CommandRecord& record) {
    const auto it = std::find_if(commands.begin(), commands.end(), [&](const auto& item) {
      return SameKey(item.command.key, record.command.key);
    });
    if (it == commands.end()) commands.push_back(record);
    else *it = record;
  }

  std::deque<Pending> pending;
  std::vector<TerminalRecord> terminals;
  std::vector<CommandRecord> commands;
};

class Runtime : public RuntimeBridge {
 public:
  explicit Runtime(const Journal& journal) : journal_(journal) {}

  bool Start(SessionConfig config) override {
    const auto committed = std::find_if(journal_.commands.begin(), journal_.commands.end(),
        [&](const auto& record) {
          return record.command.kind == CommandKind::kStart && record.session_id == config.session_id;
        });
    Check(committed != journal_.commands.end(), "runtime start preceded durable command acceptance");
    ++starts;
    return true;
  }
  bool EnableInput(const std::string&) override { ++enables; return true; }
  bool GracefulStop(const std::string&, const std::string&) override { ++stops; return true; }
  bool Abort(const std::string&, const std::string&, const std::string&) override {
    ++aborts;
    return true;
  }

  int starts = 0;
  int enables = 0;
  int stops = 0;
  int aborts = 0;

 private:
  const Journal& journal_;
};

SourceProfile Profile(SourceKind kind = SourceKind::kMock) {
  return {"finite", "CPU_ONLY", "bundle-v1", std::string(64, '1'), kind,
          StopPolicy::kFinishFiniteWindow, 16000, 1000, kWindowSamples};
}

Command Start(std::string request = "start", std::string epoch = kEpoch) {
  Command command{};
  command.key = {"operator", std::move(epoch), std::move(request)};
  command.kind = CommandKind::kStart;
  command.body_sha256 = std::string(64, '2');
  command.source_id = "finite";
  command.bundle_id = "bundle-v1";
  command.runtime_mode = "CPU_ONLY";
  command.max_input_ms = 1000;
  return command;
}

Command Control(CommandKind kind, const std::string& id) {
  Command command{};
  command.key = {"operator", kEpoch, kind == CommandKind::kStop ? "stop" : "abort"};
  command.kind = kind;
  command.body_sha256 = std::string(64, '3');
  command.session_id = id;
  if (kind == CommandKind::kAbort) command.reason = "user requested abort";
  return command;
}

std::optional<std::uint64_t> Last(std::uint64_t count) {
  if (count == 0) return std::nullopt;
  return count - 1;
}

TerminalEvidence Evidence(const RunIdentity& run, EndReason reason,
                          std::uint64_t count, bool final_published) {
  return {run, SourceKind::kMock, "CPU_ONLY", "bundle-v1", reason, count,
          Last(count), true, final_published, Proof::kConfirmed, Proof::kNotApplicable,
          Proof::kNotApplicable, Proof::kConfirmed, {}};
}

struct Fixture {
  explicit Fixture(SourceKind kind = SourceKind::kMock, std::size_t max_commands = 12)
      : owner(journal, runtime, {Profile(kind)}, kEpoch,
              [this] { return "session-" + std::to_string(++session_number); }, max_commands, 16384) {}

  RunIdentity Begin(bool emit_ready = true, const std::string& request = "start") {
    Check(owner.Submit(Start(request)).status == CommandStatus::kAwaitCommit, "start not queued");
    journal.CommitAll(owner);
    Check(owner.active().has_value(), "accepted session did not occupy a slot");
    const RunIdentity run{owner.active()->config.session_id, 2, 7};
    if (emit_ready) Ready(run);
    return run;
  }

  void Ready(const RunIdentity& run) {
    owner.OnRuntime(RuntimeReady{run});
    journal.CommitAll(owner);
  }

  void Eof(const RunIdentity& run, EndReason reason, std::uint64_t count) {
    owner.OnRuntime(InputEnded{run, reason, count, Last(count), true, Proof::kConfirmed});
  }

  void Final(const RunIdentity& run, std::uint64_t count) {
    owner.OnRuntime(RuntimeResult{run, RuntimeResult::Kind::kFinal,
                                 count == 0 ? "" : "独立结果", Last(count)});
  }

  unsigned session_number = 0;
  Journal journal;
  Runtime runtime{journal};
  SessionManager owner;
};

void DurableStartAndIdempotency() {
  Fixture f;
  const auto start = Start();
  Check(f.owner.Submit(start).status == CommandStatus::kAwaitCommit, "start acceptance not pending");
  Check(f.runtime.starts == 0 && f.journal.commands.empty(), "start became visible before durability");
  Check(f.owner.Submit(Start("parallel")).status != CommandStatus::kAwaitCommit,
        "parallel start queued a second active session");
  Check(f.journal.pending.size() == 1, "extra start wrote a journal transaction");
  f.journal.CommitAll(f.owner);
  Check(f.runtime.starts == 1, "accepted start did not run exactly once");
  Check(f.owner.active() && f.owner.active()->state == SessionState::kStarting,
        "accepted session must wait for Ready");
  Check(f.runtime.enables == 0, "input enabled before Ready");

  const auto duplicate = f.owner.Submit(start);
  Check(duplicate.status == CommandStatus::kExisting && duplicate.record.has_value(),
        "identical retry lost the accepted command");
  auto conflict = start;
  conflict.body_sha256 = std::string(64, '4');
  Check(f.owner.Submit(conflict).status == CommandStatus::kConflict,
        "same key with changed body did not conflict");
  const auto old = Start("old", "retired-epoch");
  Check(f.owner.Submit(old).status == CommandStatus::kStaleEpoch, "stale command epoch escaped");
  f.journal.Update({old, "retained-session", CommandOutcome::kSucceeded});
  Check(f.owner.Submit(old).status == CommandStatus::kExisting,
        "retained old command was not looked up before rejecting its epoch");
  Check(f.runtime.starts == 1 && f.journal.pending.empty(), "retry repeated the start side effect");
}

void StopWhileStartingAndHealthyEmptyFinal() {
  Fixture f;
  const auto run = f.Begin(false);
  const auto stop = Control(CommandKind::kStop, run.session_id);
  Check(f.owner.Submit(stop).status == CommandStatus::kAwaitCommit, "stop not queued");
  Check(f.runtime.stops == 0, "stop reached runtime before its durable intent");
  f.journal.CommitAll(f.owner);
  f.Ready(run);
  Check(f.owner.active() && f.owner.active()->state == SessionState::kStopping,
        "previously accepted stop did not prevent RUNNING");
  Check(f.runtime.enables == 0 && f.runtime.stops == 1, "stop before Ready allowed input or repeated stop");
  Check(f.owner.Submit(stop).status == CommandStatus::kExisting, "stop retry was not idempotent");
  f.Eof(run, EndReason::kUserStop, 0);
  Check(f.owner.active()->state == SessionState::kDraining, "healthy empty EOF did not enter drain");
  auto old_run = run;
  --old_run.stream_generation;
  f.Final(old_run, 0);
  Check(f.owner.active()->state == SessionState::kDraining, "an old generation final changed the new run");
  f.Final(run, 0);
  Check(f.owner.active()->state == SessionState::kFinalizing, "final did not wait for proof");
  Check(f.journal.pending.empty() && f.journal.terminals.empty(), "final persisted before resource evidence");
  f.owner.OnRuntime(Evidence(run, EndReason::kUserStop, 0, true));
  Check(f.journal.terminals.empty() && f.owner.active().has_value(), "active slot released before terminal commit");
  Check(f.owner.Submit(Start("would-race-terminal")).status != CommandStatus::kAwaitCommit,
        "uncommitted terminal let another session start");
  f.journal.CommitAll(f.owner);
  Check(!f.owner.active() && f.journal.terminals.size() == 1, "terminal commit did not retire exactly once");
  const auto& terminal = f.journal.terminals.front();
  Check(terminal.state == SessionState::kCompleted && terminal.final.has_value() &&
        terminal.final->text.empty() && !terminal.final->last_sample_index,
        "healthy empty EOF did not preserve its real empty final");
}

void AbortWinsBeforeFinal() {
  Fixture f;
  const auto run = f.Begin();
  Check(f.owner.Submit(Control(CommandKind::kAbort, run.session_id)).status == CommandStatus::kAwaitCommit,
        "abort intent not queued");
  Check(f.runtime.aborts == 0, "abort reached runtime before journal commit");
  f.journal.CommitAll(f.owner);
  Check(f.runtime.aborts == 1, "abort not submitted exactly once");
  f.owner.OnRuntime(RuntimeAbort{run.session_id, AbortOutcome::kApplied});
  f.journal.CommitAll(f.owner);
  f.Final(run, kWindowSamples);  // Model late delivery after a rejected publication.
  f.owner.OnRuntime(Evidence(run, EndReason::kAbort, kWindowSamples, false));
  f.journal.CommitAll(f.owner);
  Check(f.journal.terminals.size() == 1 && f.journal.terminals.front().state == SessionState::kAborted &&
        !f.journal.terminals.front().final, "accepted abort exposed a normal final");
}

void FinalWinsEvenWhenAbortResultArrivesFirst() {
  Fixture f;
  const auto run = f.Begin();
  f.Eof(run, EndReason::kEof, kWindowSamples);
  const auto abort = Control(CommandKind::kAbort, run.session_id);
  Check(f.owner.Submit(abort).status == CommandStatus::kAwaitCommit, "abort request not queued");
  f.journal.CommitAll(f.owner);
  f.owner.OnRuntime(RuntimeAbort{run.session_id, AbortOutcome::kFinalAlreadyPublished});
  f.journal.CommitAll(f.owner);
  const auto recorded = f.journal.Lookup(abort.key);
  Check(recorded && recorded->outcome == CommandOutcome::kRuntimeFinalAlreadyPublished,
        "abort outcome guessed from delivery instead of the M4 owner decision");
  f.Final(run, kWindowSamples);
  f.owner.OnRuntime(Evidence(run, EndReason::kEof, kWindowSamples, true));
  f.journal.CommitAll(f.owner);
  Check(f.journal.terminals.size() == 1 && f.journal.terminals.front().state == SessionState::kCompleted &&
        f.journal.terminals.front().final && f.journal.terminals.front().final->text == "独立结果",
        "late abort erased the already-published final");
}

void CleanupUnprovedAndUnknownStorageBlockNewStart() {
  {
    Fixture f(SourceKind::kMic);
    const auto run = f.Begin();
    f.Eof(run, EndReason::kEof, kWindowSamples);
    f.Final(run, kWindowSamples);
    auto evidence = Evidence(run, EndReason::kEof, kWindowSamples, true);
    evidence.source_kind = SourceKind::kMic;
    evidence.dma_quiet = Proof::kUnknown;
    evidence.leases_released = Proof::kConfirmed;
    f.owner.OnRuntime(evidence);
    f.journal.CommitAll(f.owner);
    Check(f.owner.availability() == Availability::kFault, "missing DMA proof did not report fault");
    Check(f.owner.Submit(Start("unsafe-next")).status != CommandStatus::kAwaitCommit && f.runtime.starts == 1,
          "missing DMA proof did not hold the next start");
    Check(std::none_of(f.journal.terminals.begin(), f.journal.terminals.end(), [](const auto& terminal) {
            return terminal.state == SessionState::kCompleted || terminal.final.has_value();
          }), "unproved resource cleanup committed a successful outcome");
  }
  {
    Fixture f;
    Check(f.owner.Submit(Start()).status == CommandStatus::kAwaitCommit, "start not queued");
    f.journal.Complete(f.owner, CommitOutcome::kUnknown);
    Check(f.owner.storage_outcome_unknown() && f.owner.availability() == Availability::kFault,
          "unknown commit did not poison the storage outcome");
    Check(f.owner.Submit(Start("uncertain-next")).status != CommandStatus::kAwaitCommit &&
          f.journal.pending.empty() && f.runtime.starts == 0,
          "unknown start commit permitted a new side effect or competing transaction");
  }
}

void RetryTerminalOnlyAfterDefinitiveStorageOutcome() {
  Fixture f;
  const auto run = f.Begin();
  f.Eof(run, EndReason::kEof, kWindowSamples);
  f.Final(run, kWindowSamples);
  f.owner.OnRuntime(Evidence(run, EndReason::kEof, kWindowSamples, true));
  Check(f.journal.pending.size() == 1, "expected the first terminal transaction");
  const auto& first = std::get<TerminalRecord>(f.journal.pending.front().mutation);
  Check(first.state == SessionState::kCompleted && first.final, "valid terminal transaction missing final");
  const auto ticket = f.journal.pending.front().ticket;

  f.journal.Complete(f.owner, CommitOutcome::kUnknown);
  f.owner.RetryTerminalCommit();
  Check(f.owner.storage_outcome_unknown() && f.journal.pending.empty() && f.journal.terminals.empty(),
        "ambiguous storage result allowed a competing terminal write");

  // Simulate the storage owner fencing the old writer and proving that the
  // original transaction did not commit. Its ticket still identifies the outcome.
  f.owner.OnCommit(ticket, CommitOutcome::kRejected);
  Check(!f.owner.storage_outcome_unknown() && f.journal.pending.empty() && f.owner.active(),
        "writer fencing automatically released the active session or wrote too early");
  f.owner.RetryTerminalCommit();
  f.owner.RetryTerminalCommit();
  Check(f.journal.pending.size() == 1, "terminal recovery did not enqueue exactly one transaction");
  const auto& recovered = std::get<TerminalRecord>(f.journal.pending.front().mutation);
  Check(recovered.state == SessionState::kFailed && !recovered.final && recovered.session_id == run.session_id,
        "failed original commit left a publishable final or changed the session");
  f.journal.CommitAll(f.owner);
  Check(!f.owner.active() && f.journal.terminals.size() == 1 && f.runtime.aborts == 0,
        "recovery did not retire the failed session exactly once after safe cleanup");
}

void ActiveControlsKeepBothReservedSlots() {
  Fixture f(SourceKind::kMock, 3);
  const RunIdentity old{"old-session", 1, 1};
  f.journal.terminals.push_back({old.session_id, SessionState::kCompleted, "EOF",
      Evidence(old, EndReason::kEof, 0, true),
      RuntimeResult{old, RuntimeResult::Kind::kFinal, "", std::nullopt}});
  const auto run = f.Begin();
  auto unrelated_stop = Control(CommandKind::kStop, old.session_id);
  unrelated_stop.key.request_id = "old-stop";
  Check(f.owner.Submit(unrelated_stop).status == CommandStatus::kCapacity && f.journal.pending.empty(),
        "older session no-op consumed a reserved control slot");
  Check(f.owner.Submit(Control(CommandKind::kStop, run.session_id)).status == CommandStatus::kAwaitCommit,
        "active stop lost its reserved slot");
  f.journal.CommitAll(f.owner);
  Check(f.owner.Submit(unrelated_stop).status == CommandStatus::kCapacity && f.journal.pending.empty(),
        "older session no-op consumed the remaining abort slot");
  Check(f.owner.Submit(Control(CommandKind::kAbort, run.session_id)).status == CommandStatus::kAwaitCommit,
        "active abort lost its reserved slot");
  f.journal.CommitAll(f.owner);
  Check(f.journal.CommandCount(kEpoch) == 3 && f.runtime.stops == 1 && f.runtime.aborts == 1,
        "reserved control intents did not each produce their one side effect");
}

void PreviousSessionDeadlinesCannotInterruptItsSuccessor() {
  Fixture f;
  const auto old = f.Begin();
  f.Eof(old, EndReason::kEof, kWindowSamples);
  f.Final(old, kWindowSamples);
  f.owner.OnRuntime(Evidence(old, EndReason::kEof, kWindowSamples, true));
  f.journal.CommitAll(f.owner);
  const auto next = f.Begin(false, "next-start");
  Check(next.session_id != old.session_id, "test expected a distinct next session");
  f.owner.OnStartDeadline(old.session_id);
  Check(f.owner.active()->state == SessionState::kStarting && f.owner.availability() == Availability::kReady &&
        f.runtime.aborts == 0, "old start timer affected a new STARTING session");
  f.Ready(next);
  f.Eof(next, EndReason::kEof, kWindowSamples);
  f.owner.OnDrainDeadline(old.session_id);
  Check(f.owner.active()->state == SessionState::kDraining && f.owner.availability() == Availability::kReady &&
        f.runtime.aborts == 0, "old drain timer affected a new DRAINING session");
  f.owner.OnDrainDeadline(next.session_id);
  Check(f.owner.availability() == Availability::kFault && f.runtime.aborts == 1,
        "current drain timer did not request recovery");
}

template <typename Event>
Event Take(MockRuntimeBridge& bridge) {
  auto event = bridge.Poll();
  Check(event && std::holds_alternative<Event>(*event), "unexpected mock runtime event");
  return std::get<Event>(std::move(*event));
}

void MockBridgeUsesThePublicationDecisionPoint() {
  MockRuntimeBridge bridge(16);
  Check(bridge.Start({"bridge-run-1", Profile(), 1000}), "mock start rejected");
  Check(!bridge.EnableInput("bridge-run-1") && !bridge.Poll(), "mock started input before Ready");
  Check(bridge.Ready(10, 20), "mock did not become ready");
  const auto run = Take<RuntimeReady>(bridge).run;
  Check(bridge.EnableInput(run.session_id), "healthy Ready did not allow mock input");
  Check(bridge.Publish(RuntimeResult::Kind::kPartial, "草稿", 10) &&
        bridge.Publish(RuntimeResult::Kind::kPartial, "新稿", 11), "valid partial rejected");
  Check(Take<RuntimeResult>(bridge).text == "新稿" && !bridge.Poll(), "partials did not coalesce");
  Check(!bridge.Publish(RuntimeResult::Kind::kFinal, "early", 11), "mock final can precede EOF");
  Check(bridge.CloseInput(EndReason::kEof, kWindowSamples, Last(kWindowSamples), true),
        "mock EOF rejected");
  Check(bridge.Publish(RuntimeResult::Kind::kFinal, "已定稿", Last(kWindowSamples)),
        "healthy mock final rejected");
  Check(bridge.Abort(run.session_id, "abort", "late request"), "mock rejected abort submission");
  Check(Take<RuntimeAbort>(bridge).outcome == AbortOutcome::kFinalAlreadyPublished,
        "late mock abort did not return the M4 publication decision");
  Check(Take<InputEnded>(bridge).input_samples == kWindowSamples &&
        Take<RuntimeResult>(bridge).text == "已定稿", "late abort erased mock EOF or final");
  Check(bridge.Finish(Evidence(run, EndReason::kEof, kWindowSamples, true)),
        "healthy mock terminal proof rejected");
  Take<TerminalEvidence>(bridge);
  Check(!bridge.Poll() && bridge.Start({"bridge-run-2", Profile(), 1000}),
        "old terminal event was duplicated or prevented mock reuse");

  Check(bridge.Ready(11, 21), "next mock did not become ready");
  const auto next = Take<RuntimeReady>(bridge).run;
  Check(bridge.EnableInput(next.session_id), "next mock input not enabled");
  Check(bridge.Abort(next.session_id, "abort", "early request"), "early mock abort submission rejected");
  Check(Take<RuntimeAbort>(bridge).outcome == AbortOutcome::kApplied,
        "early abort did not win the mock publication race");
  Check(bridge.CloseInput(EndReason::kAbort, 0, std::nullopt, true), "mock abort could not close input");
  Check(!bridge.Publish(RuntimeResult::Kind::kFinal, "", std::nullopt),
        "mock published a final after accepting abort");
}

void OversizedMockFinalStillWinsPublication() {
  MockRuntimeBridge bridge(16);
  Check(bridge.Start({"oversized-final", Profile(), 1000}) && bridge.Ready(12, 22),
        "oversized mock scenario did not start");
  const auto run = Take<RuntimeReady>(bridge).run;
  Check(bridge.EnableInput(run.session_id) &&
        bridge.CloseInput(EndReason::kEof, kWindowSamples, Last(kWindowSamples), true),
        "oversized mock scenario did not reach EOF");
  Check(bridge.Publish(RuntimeResult::Kind::kFinal, std::string(17, 'x'), Last(kWindowSamples)),
        "oversized raw final did not register the publication decision");
  Check(bridge.Abort(run.session_id, "abort", "late request"), "late abort submission rejected");
  Check(Take<RuntimeAbort>(bridge).outcome == AbortOutcome::kFinalAlreadyPublished,
        "oversized final incorrectly lost the publication race");
  Take<InputEnded>(bridge);
  const auto rejected = Take<RuntimeResult>(bridge);
  Check(rejected.kind == RuntimeResult::Kind::kFinalTextLimit && rejected.text.empty() &&
        rejected.run == run && rejected.last_sample_index == Last(kWindowSamples),
        "oversized final was exposed, truncated, or lost its bounded error evidence");
}
}  // namespace

int main() {
  try {
    DurableStartAndIdempotency();
    StopWhileStartingAndHealthyEmptyFinal();
    AbortWinsBeforeFinal();
    FinalWinsEvenWhenAbortResultArrivesFirst();
    CleanupUnprovedAndUnknownStorageBlockNewStart();
    RetryTerminalOnlyAfterDefinitiveStorageOutcome();
    ActiveControlsKeepBothReservedSlots();
    PreviousSessionDeadlinesCannotInterruptItsSuccessor();
    MockBridgeUsesThePublicationDecisionPoint();
    OversizedMockFinalStillWinsPublication();
    std::cout << "PASS P8-002 session manager lifecycle and runtime ordering\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "FAIL P8-002: " << error.what() << '\n';
    return 1;
  }
}
