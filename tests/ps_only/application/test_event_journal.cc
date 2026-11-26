#include "event_journal.h"

#include <sqlite3.h>

#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <utility>

namespace {
using namespace asr::service;
using nlohmann::json;

const JournalIdentity kIdentity{"board-01", "73dde573-ee4f-471f-9ad1-4c6d0bbf61df"};
const EventOrigin kOrigin{kIdentity.device_id, kIdentity.journal_id,
                          "c5978513-fd7a-4e1e-944c-67deafa15ff0", 91902};
constexpr const char* kSession = "9ee585ea-fc4d-46f0-a405-6453c58f9042";
constexpr const char* kNextSession = "4de7ed8c-571b-4676-adfe-ca6083b7b993";
constexpr const char* kStart = "454329ca-2056-4c4c-9ad7-739e1d7e95f6";
constexpr const char* kStop = "49b02562-a29a-4ac2-b401-834ef469ad38";
constexpr const char* kAbort = "aeee4f15-6d16-4011-99c9-fbb3be0ac365";
constexpr const char* kNextStart = "7ea18f1b-f4d6-462c-959f-de76bb966836";
constexpr EventLimits kLimits{16384, 131072};
constexpr std::size_t kBatchBytes = 256 * 1024;
constexpr std::uint64_t kSequenceCeiling = UINT64_C(9223372036854775807);

void Check(bool ok, const char* message) {
  if (!ok) throw std::runtime_error(message);
}

class IndependentSqlite {
 public:
  explicit IndependentSqlite(const std::filesystem::path& path) {
    sqlite3* db = nullptr;
    const auto result = sqlite3_open_v2(path.c_str(), &db, SQLITE_OPEN_READWRITE, nullptr);
    db_.reset(db);
    Check(result == SQLITE_OK, "independent SQLite connection failed");
  }

  void Exec(const char* sql) {
    if (sqlite3_exec(db_.get(), sql, nullptr, nullptr, nullptr) != SQLITE_OK) {
      throw std::runtime_error(sqlite3_errmsg(db_.get()));
    }
  }

  std::string Scalar(const char* sql) {
    sqlite3_stmt* raw = nullptr;
    const auto result = sqlite3_prepare_v2(db_.get(), sql, -1, &raw, nullptr);
    std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> stmt(raw, sqlite3_finalize);
    Check(result == SQLITE_OK && sqlite3_step(stmt.get()) == SQLITE_ROW,
          "independent SQLite query failed");
    const auto* value = sqlite3_column_text(stmt.get(), 0);
    Check(value != nullptr, "unexpected SQL NULL");
    return reinterpret_cast<const char*>(value);
  }

 private:
  std::unique_ptr<sqlite3, decltype(&sqlite3_close)> db_{nullptr, sqlite3_close};
};

SessionConfig Config(const char* id = kSession) {
  return {id, {"mock-finite-1s", "CPU_ONLY", "mock-runtime-v1", std::string(64, 'a'),
               SourceKind::kMock, StopPolicy::kFinishFiniteWindow, 16000, 1000, 16000}, 1000};
}

CommandRecord Record(CommandKind kind, const char* request, const char* id) {
  Command command{};
  command.key = {"controller", "3722d2e5-c5ca-4a39-949f-9f00f3e13c46", request};
  command.kind = kind;
  command.body_sha256 = std::string(64, kind == CommandKind::kStart ? 'b' : 'c');
  if (kind == CommandKind::kStart) {
    command.source_id = "mock-finite-1s";
    command.runtime_mode = "CPU_ONLY";
    command.bundle_id = "mock-runtime-v1";
    command.max_input_ms = 1000;
  } else {
    command.session_id = id;
  }
  return {std::move(command), id, CommandOutcome::kAccepted};
}

Intent Start(const char* id = kSession, const char* request = kStart) {
  return {Record(CommandKind::kStart, request, id), Config(id)};
}

TerminalRecord Completed() {
  const RunIdentity run{kSession, 42, 43};
  const TerminalEvidence evidence{run, SourceKind::kMock, "CPU_ONLY", "mock-runtime-v1",
      EndReason::kUserStop, 16000, 15999, true, true, Proof::kConfirmed,
      Proof::kNotApplicable, Proof::kNotApplicable, Proof::kConfirmed, {}};
  return {kSession, SessionState::kCompleted, "USER_STOP", evidence,
          RuntimeResult{run, RuntimeResult::Kind::kFinal, "中文\n定稿", 15999}};
}

void CheckBounds(const EventJournal& journal, std::uint64_t low, std::uint64_t high,
                 std::uint64_t acked) {
  const auto bounds = journal.Bounds();
  Check(bounds && bounds->low_seq == low && bounds->high_seq == high && bounds->acked_seq == acked,
        "durable journal bounds differ from the oracle");
}

std::vector<SerializedEvent> Read(const EventJournal& journal, std::uint64_t cursor,
                                  std::size_t expected_count) {
  auto batch = journal.ReadAfter(cursor, 16, kBatchBytes);
  Check(batch.status == JournalReadStatus::kOk && batch.events.size() == expected_count,
        "replay returned a different number of events");
  for (const auto& event : batch.events) {
    Check(event.seq == ++cursor, "replay contains a sequence gap or reordered event");
  }
  return std::move(batch.events);
}

void IdentityAndExplicitInitialization(const std::filesystem::path& directory) {
  const auto path = directory / "identity.sqlite";
  Check(!EventJournal::Open(path.string(), kIdentity) && !std::filesystem::exists(path),
        "open silently initialized a missing journal");
  auto journal = EventJournal::Create(path.string(), kIdentity);
  Check(journal != nullptr, "create failed on a new journal");
  CheckBounds(*journal, 1, 0, 0);
  using Perm = std::filesystem::perms;
  Check((std::filesystem::status(path).permissions() & (Perm::group_all | Perm::others_all)) == Perm::none,
        "created journal readable or writable by unrelated users");
  Check(!EventJournal::Create(path.string(), kIdentity), "duplicate create replaced a journal");
  journal.reset();
  Check(!EventJournal::Open(path.string(), {"other-board", kIdentity.journal_id}),
        "wrong board identity opened the same journal");
  Check(!EventJournal::Open(path.string(), {kIdentity.device_id, "different lineage"}),
        "wrong journal identity opened the same journal");
  journal = EventJournal::Open(path.string(), kIdentity);
  Check(journal != nullptr, "correct identity could not open a journal after mismatch");
  CheckBounds(*journal, 1, 0, 0);
}

void VerifyFinalAndEnded(const std::vector<SerializedEvent>& events) {
  const auto accepted = json::parse(events[0].json);
  const auto final = json::parse(events[1].json);
  const auto ended = json::parse(events[2].json);
  Check(accepted["type"] == "session.accepted" && accepted["seq"] == "1" &&
        accepted["payload"]["request_id"] == kStart, "first event did not preserve accepted intent");
  Check(final["type"] == "transcript.final" && final["seq"] == "2" &&
        final["payload"]["text"] == "中文\n定稿" && final["payload"]["last_sample_index"] == "15999",
        "normal final has wrong sequence, text, or sample identity");
  Check(ended["type"] == "session.ended" && ended["seq"] == "3" &&
        ended["payload"]["status"] == "completed" && ended["payload"]["final_seq"] == "2",
        "ended did not reference its adjacent persisted final");
  for (const auto* record : {&accepted, &final, &ended}) {
    Check((*record)["session_id"] == kSession && (*record)["device_id"] == kIdentity.device_id &&
          (*record)["journal_id"] == kIdentity.journal_id && (*record)["boot_id"] == kOrigin.boot_id &&
          (*record)["emitted_mono_us"] == "91902", "reliable event lost its original identity");
  }
}

void AtomicTerminalReplayAckAndPrune(const std::filesystem::path& directory) {
  const auto path = directory / "atomic.sqlite";
  auto journal = EventJournal::Create(path.string(), kIdentity);
  Check(journal != nullptr, "create failed for transaction fixture");
  IndependentSqlite sql(path);
  Check(sql.Scalar("PRAGMA journal_mode") == "wal", "journal was not opened in WAL mode");

  auto start = Start();
  Check(journal->CommitIntent(start, kOrigin, kLimits) == CommitOutcome::kCommitted, "start failed");
  CheckBounds(*journal, 1, 1, 0);
  Check(journal->CommitIntent({Record(CommandKind::kStart, kNextStart, kSession), std::nullopt},
                              kOrigin, kLimits) == CommitOutcome::kRejected,
        "start without config snapshot persisted");
  auto wrong_target = Record(CommandKind::kStop, kStop, kNextSession);
  wrong_target.session_id = kSession;
  Check(journal->CommitIntent({wrong_target, std::nullopt}, kOrigin, kLimits) == CommitOutcome::kRejected,
        "stop persisted for a different session than the command target");
  Check(journal->CommitIntent(Start(kNextSession, kNextStart), kOrigin, kLimits) == CommitOutcome::kRejected,
        "storage admitted a second active session");
  Check(sql.Scalar("SELECT count(*) FROM sessions") == "1", "rejected start left session metadata");
  Check(journal->CommitIntent(start, kOrigin, kLimits) == CommitOutcome::kRejected,
        "duplicate start wrote another accepted record");
  CheckBounds(*journal, 1, 1, 0);

  start.record.outcome = CommandOutcome::kSucceeded;
  Check(journal->CommitCommand(start.record) == CommitOutcome::kCommitted, "could not record READY");
  Check(journal->CommitIntent({Record(CommandKind::kStop, kStop, kSession), std::nullopt},
                              kOrigin, kLimits) == CommitOutcome::kCommitted,
        "could not persist stop intent");
  const auto accepted = static_cast<unsigned>(CommandOutcome::kAccepted);
  Check(sql.Scalar("SELECT outcome FROM commands WHERE kind=1") == std::to_string(accepted),
        "stop intent was already completed before terminal");
  const auto abort = Record(CommandKind::kAbort, kAbort, kSession);
  Check(journal->CommitIntent({abort, std::nullopt}, kOrigin, kLimits) == CommitOutcome::kCommitted,
        "could not persist the pending abort intent");

  sql.Exec("CREATE TRIGGER fail_ended BEFORE INSERT ON reliable_events WHEN NEW.seq=3 "
           "BEGIN SELECT RAISE(ABORT, 'injected ended write failure'); END;");
  Check(journal->CommitTerminal(Completed(), Config(), kOrigin, 1, 16000, kLimits) ==
            CommitOutcome::kRejected,
        "trigger did not reject the terminal transaction");
  CheckBounds(*journal, 1, 1, 0);
  Check(Read(*journal, 0, 1).front().seq == 1 &&
        sql.Scalar("SELECT count(*) FROM reliable_events WHERE seq>1") == "0" &&
        sql.Scalar("SELECT count(*) FROM sessions WHERE ended_seq IS NOT NULL OR terminal_state IS NOT NULL") == "0" &&
        sql.Scalar("SELECT outcome FROM commands WHERE kind=1") == std::to_string(accepted),
        "failed ended left a partial final, session state, or command outcome");
  sql.Exec("DROP TRIGGER fail_ended;");
  Check(journal->CommitTerminal(Completed(), Config(), kOrigin, 1, 16000, kLimits) ==
            CommitOutcome::kCommitted,
        "healthy terminal retry failed");
  const auto succeeded = static_cast<unsigned>(CommandOutcome::kSucceeded);
  Check(sql.Scalar("SELECT ended_seq FROM sessions") == "3" &&
        sql.Scalar("SELECT outcome FROM commands WHERE kind=1") == std::to_string(succeeded),
        "successful terminal transaction did not persist session and stop outcome");
  const auto abort_result = journal->ReadCommand(abort.command.key);
  Check(abort_result.status == JournalCommandStatus::kFound && abort_result.record &&
        abort_result.record->outcome == CommandOutcome::kRuntimeFinalAlreadyPublished,
        "pending abort lost M4's final publication outcome");
  auto stale = start.record;
  stale.outcome = CommandOutcome::kAccepted;
  Check(journal->CommitCommand(stale) == CommitOutcome::kRejected,
        "completed start command regressed to accepted");
  Check(journal->CommitTerminal(Completed(), Config(), kOrigin, 1, 16000, kLimits) ==
            CommitOutcome::kRejected,
        "same terminal event pair was committed twice");
  CheckBounds(*journal, 1, 3, 0);
  const auto history = Read(*journal, 0, 3);
  VerifyFinalAndEnded(history);
  Check(journal->ReadAfter(0, 16, history[0].json.size() - 1).status == JournalReadStatus::kLimit,
        "replay sent a first event exceeding the batch byte limit");
  Check(journal->ReadAfter(0, 16, history[0].json.size()).events.size() == 1 &&
        journal->ReadAfter(0, 1, kBatchBytes).events.size() == 1,
        "replay exceeded its byte or entry budget");
  Check(journal->ReadAfter(4, 16, kBatchBytes).status == JournalReadStatus::kAhead,
        "future cursor did not fail explicitly");

  Check(journal->Acknowledge(3, 2) == CommitOutcome::kRejected &&
        journal->Acknowledge(4, 4) == CommitOutcome::kRejected,
        "ACK accepted an unsent or uncommitted sequence");
  CheckBounds(*journal, 1, 3, 0);
  Check(journal->Acknowledge(2, 3) == CommitOutcome::kCommitted &&
        journal->Acknowledge(1, 3) == CommitOutcome::kCommitted,
        "ACK failed to commit idempotently");
  CheckBounds(*journal, 1, 3, 2);
  journal.reset();
  journal = EventJournal::Open(path.string(), kIdentity);
  Check(journal != nullptr, "journal with unacked events could not reopen");
  CheckBounds(*journal, 1, 3, 2);
  const auto replay = Read(*journal, 0, 3);
  for (std::size_t i = 0; i < history.size(); ++i) {
    Check(replay[i].json == history[i].json, "reopen rewrote stored event bytes");
  }

  Check(journal->PruneAcknowledged(2) == CommitOutcome::kCommitted, "pinned prefix prune failed");
  CheckBounds(*journal, 2, 3, 2);
  const auto retained = Read(*journal, 1, 2);
  Check(retained.front().json == history[1].json && retained.back().json == history[2].json,
        "prefix prune removed pinned or unacked bytes");
  Check(journal->ReadAfter(0, 16, kBatchBytes).status == JournalReadStatus::kExpired,
        "stale cursor silently skipped the pruned prefix");
  Check(journal->PruneAcknowledged(std::nullopt) == CommitOutcome::kCommitted,
        "prune without a retention pin failed");
  CheckBounds(*journal, 3, 3, 2);
  Check(Read(*journal, 2, 1).front().json == history[2].json, "prune removed unacknowledged event");
  Check(journal->Acknowledge(3, 3) == CommitOutcome::kCommitted &&
        journal->PruneAcknowledged(std::nullopt) == CommitOutcome::kCommitted,
        "acknowledged tail could not be reclaimed");
  CheckBounds(*journal, 4, 3, 3);
  Read(*journal, 3, 0);
  Check(journal->CommitIntent(Start(kNextSession, kNextStart), kOrigin, kLimits) ==
            CommitOutcome::kCommitted,
        "new start after pruning failed");
  Check(Read(*journal, 3, 1).front().seq == 4, "pruning reused a committed sequence");
}

void MissingReliableRowPreventsReopen(const std::filesystem::path& directory) {
  const auto path = directory / "missing-event.sqlite";
  auto journal = EventJournal::Create(path.string(), kIdentity);
  Check(journal && journal->CommitIntent(Start(), kOrigin, kLimits) == CommitOutcome::kCommitted &&
        journal->CommitTerminal(Completed(), Config(), kOrigin, 1, 16000, kLimits) == CommitOutcome::kCommitted,
        "could not prepare journal integrity fixture");
  journal.reset();
  IndependentSqlite sql(path);
  sql.Exec("DELETE FROM reliable_events WHERE seq=2");
  Check(sql.Scalar("PRAGMA quick_check") == "ok", "fixture accidentally corrupted SQLite itself");
  Check(!EventJournal::Open(path.string(), kIdentity), "missing reliable event passed journal startup checks");
}

void ExhaustionReservesThreeSequences(const std::filesystem::path& directory) {
  const auto path = directory / "exhaustion.sqlite";
  auto journal = EventJournal::Create(path.string(), kIdentity);
  Check(journal != nullptr, "create failed for exhaustion fixture");
  IndependentSqlite sql(path);
  // Set up a consistent ledger from which the previously acknowledged prefix
  // was reclaimed. Two unused sequence values are insufficient for a start.
  sql.Exec("UPDATE journal_meta SET low_seq=9223372036854775806,"
           "high_seq=9223372036854775805,acked_seq=9223372036854775805;");
  Check(journal->CommitIntent(Start(), kOrigin, kLimits) == CommitOutcome::kRejected,
        "start accepted without room for accepted, final and ended");
  Check(sql.Scalar("SELECT count(*) FROM sessions") == "0", "exhausted start left metadata");
  sql.Exec("UPDATE journal_meta SET low_seq=9223372036854775805,"
           "high_seq=9223372036854775804,acked_seq=9223372036854775804;");
  Check(journal->CommitIntent(Start(), kOrigin, kLimits) == CommitOutcome::kCommitted &&
        journal->CommitTerminal(Completed(), Config(), kOrigin, 1, 16000, kLimits) ==
            CommitOutcome::kCommitted,
        "last three usable sequence values could not finish a healthy session");
  CheckBounds(*journal, kSequenceCeiling - 2, kSequenceCeiling, kSequenceCeiling - 3);
  const auto events = Read(*journal, kSequenceCeiling - 3, 3);
  Check(json::parse(events.back().json)["seq"] == "9223372036854775807",
        "last event sequence wrapped, truncated, or lost string encoding");
  Check(journal->Acknowledge(kSequenceCeiling, kSequenceCeiling) == CommitOutcome::kCommitted &&
        journal->PruneAcknowledged(std::nullopt) == CommitOutcome::kCommitted,
        "ACK and prune at the sequence ceiling failed");
  CheckBounds(*journal, kSequenceCeiling, kSequenceCeiling, kSequenceCeiling);
  Check(Read(*journal, kSequenceCeiling - 1, 1).front().json == events.back().json,
        "pruning past the last representable low watermark lost the terminal record");
}
}  // namespace

int main(int argc, char** argv) {
  try {
    Check(argc == 2 && std::filesystem::is_directory(argv[1]),
          "provide an empty test-output directory");
    const std::filesystem::path directory(argv[1]);
    IdentityAndExplicitInitialization(directory);
    AtomicTerminalReplayAckAndPrune(directory);
    MissingReliableRowPreventsReopen(directory);
    ExhaustionReservesThreeSequences(directory);
    std::cout << "PASS P8-003 SQLite journal identity, atomicity, replay, ACK and pruning\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "FAIL P8-003 journal: " << error.what() << '\n';
    return 1;
  }
}
