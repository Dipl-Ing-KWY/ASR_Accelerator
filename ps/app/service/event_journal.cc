#include "event_journal.h"

#include <sqlite3.h>

#include <algorithm>
#include <fcntl.h>
#include <unistd.h>
#include <utility>

namespace asr::service {
namespace {
constexpr char kSchema[] = R"sql(
CREATE TABLE journal_meta (
    id INTEGER PRIMARY KEY CHECK(id=1), device_id TEXT NOT NULL, journal_id TEXT NOT NULL,
    low_seq INTEGER NOT NULL CHECK(low_seq>0),
    high_seq INTEGER NOT NULL CHECK(high_seq>=0),
    acked_seq INTEGER NOT NULL CHECK(acked_seq>=0 AND acked_seq<=high_seq),
    CHECK(low_seq-1<=acked_seq)
);
CREATE TABLE reliable_events (seq INTEGER PRIMARY KEY CHECK(seq>0), body TEXT NOT NULL);
CREATE TABLE sessions (
    id TEXT PRIMARY KEY NOT NULL, config TEXT NOT NULL, terminal_state INTEGER,
    final_seq INTEGER, ended_seq INTEGER
);
CREATE UNIQUE INDEX single_active_session ON sessions((1)) WHERE ended_seq IS NULL;
CREATE TABLE commands (
    controller_id TEXT NOT NULL, epoch TEXT NOT NULL, request_id TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(id), body_sha256 TEXT NOT NULL,
    kind INTEGER NOT NULL, outcome INTEGER NOT NULL,
    PRIMARY KEY(controller_id,epoch,request_id)
);
CREATE INDEX commands_session ON commands(session_id);
PRAGMA user_version=1;
)sql";

class Statement {
 public:
  Statement(sqlite3* db, const char* sql) {
    sqlite3_prepare_v2(db, sql, -1, &statement, nullptr);
  }
  ~Statement() { sqlite3_finalize(statement); }
  Statement(const Statement&) = delete;
  Statement& operator=(const Statement&) = delete;

  bool Bind(int i, const std::string& value) {
    return statement && sqlite3_bind_text64(statement, i, value.data(), value.size(),
        SQLITE_TRANSIENT, SQLITE_UTF8) == SQLITE_OK;
  }
  bool Bind(int i, std::uint64_t value) {
    return statement && value <= kMaxJournalSequence &&
           sqlite3_bind_int64(statement, i, static_cast<sqlite3_int64>(value)) == SQLITE_OK;
  }
  bool Bind(int i, std::optional<std::uint64_t> value) {
    if (value) return Bind(i, *value);
    return statement && sqlite3_bind_null(statement, i) == SQLITE_OK;
  }
  template <class... Args>
  bool BindAll(const Args&... args) {
    int i = 0;
    return statement && (Bind(++i, args) && ...);
  }
  int Step() { return statement ? sqlite3_step(statement) : SQLITE_ERROR; }
  std::string Text(int i) const {
    const auto* text = sqlite3_column_text(statement, i);
    if (!text) return {};
    return {reinterpret_cast<const char*>(text),
            static_cast<std::size_t>(sqlite3_column_bytes(statement, i))};
  }
  std::uint64_t Integer(int i) const { return sqlite3_column_int64(statement, i); }
  std::size_t Bytes(int i) const { return sqlite3_column_bytes(statement, i); }

 private:
  sqlite3_stmt* statement = nullptr;
};

bool Exec(sqlite3* db, const char* sql) {
  return sqlite3_exec(db, sql, nullptr, nullptr, nullptr) == SQLITE_OK;
}

template <class... Args>
bool Run(sqlite3* db, const char* sql, const Args&... args) {
  Statement statement(db, sql);
  return statement.BindAll(args...) && statement.Step() == SQLITE_DONE;
}

class Transaction {
 public:
  Transaction(sqlite3* db, bool& fenced)
      : db_(db), fenced_(fenced), begun_(Exec(db, "BEGIN IMMEDIATE")) {}
  ~Transaction() {
    if (begun_ && !sqlite3_get_autocommit(db_) && !Exec(db_, "ROLLBACK")) fenced_ = true;
  }
  explicit operator bool() const { return begun_; }

 private:
  sqlite3* db_;
  bool& fenced_;
  bool begun_;
};

bool Pragma(sqlite3* db, const char* sql, const char* expected) {
  Statement statement(db, sql);
  return statement.Step() == SQLITE_ROW && statement.Text(0) == expected;
}

bool Record(sqlite3* db, const SerializedEvent& event) {
  return Run(db, "INSERT INTO reliable_events(seq,body) VALUES(?,?)", event.seq, event.json) &&
         Run(db, "UPDATE journal_meta SET high_seq=? WHERE id=1", event.seq);
}

std::optional<std::string> Snapshot(const SessionConfig& c) {
  const auto& s = c.source;
  try {
    return nlohmann::json{
        {"source_id", s.source_id}, {"runtime_mode", s.runtime_mode}, {"bundle_id", s.bundle_id},
        {"config_sha256", s.config_sha256}, {"kind", static_cast<unsigned>(s.kind)},
        {"stop_policy", static_cast<unsigned>(s.stop_policy)}, {"sample_rate", s.sample_rate},
        {"source_limit_ms", s.max_input_ms}, {"max_input_ms", c.max_input_ms},
        {"window_samples", std::to_string(s.window_samples)},
    }.dump();
  } catch (const nlohmann::json::exception&) {
    return std::nullopt;
  }
}
}  // namespace

EventJournal::EventJournal(sqlite3* db, JournalIdentity identity)
    : db_(db), identity_(std::move(identity)) {}
EventJournal::~EventJournal() { sqlite3_close(db_); }

std::unique_ptr<EventJournal> EventJournal::Create(const std::string& path,
                                                    JournalIdentity identity) {
  if (path.empty() || identity.device_id.empty() || identity.journal_id.empty()) return {};
  const int fd = open(path.c_str(), O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC, 0600);
  if (fd < 0) return {};
  close(fd);
  return Connect(path, std::move(identity), true);
}

std::unique_ptr<EventJournal> EventJournal::Open(const std::string& path,
                                                  JournalIdentity identity) {
  return Connect(path, std::move(identity), false);
}

std::unique_ptr<EventJournal> EventJournal::Connect(const std::string& path,
                                                     JournalIdentity identity, bool create) {
  if (path.empty() || identity.device_id.empty() || identity.journal_id.empty()) return {};
  sqlite3* db = nullptr;
  if (sqlite3_open_v2(path.c_str(), &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_PRIVATECACHE,
                      nullptr) != SQLITE_OK) {
    sqlite3_close(db);
    return {};
  }
  auto journal = std::unique_ptr<EventJournal>(new EventJournal(db, std::move(identity)));
  if (!Pragma(db, create ? "PRAGMA journal_mode=WAL" : "PRAGMA journal_mode", "wal") ||
      !Exec(db, "PRAGMA synchronous=FULL; PRAGMA foreign_keys=ON;") ||
      !Pragma(db, "PRAGMA synchronous", "2") || !Pragma(db, "PRAGMA foreign_keys", "1")) return {};
  if (create) {
    Transaction transaction(db, journal->fenced_);
    if (!transaction || !Exec(db, kSchema) ||
        !Run(db, "INSERT INTO journal_meta VALUES(1,?,?,1,0,0)",
             journal->identity_.device_id, journal->identity_.journal_id) ||
        journal->Finish() != CommitOutcome::kCommitted) return {};
  }
  if (!Pragma(db, "PRAGMA user_version", "1") || !Pragma(db, "PRAGMA quick_check", "ok")) return {};
  Statement references(db, "PRAGMA foreign_key_check");
  if (references.Step() != SQLITE_DONE) return {};
  Statement stored(db, "SELECT device_id,journal_id FROM journal_meta WHERE id=1");
  if (stored.Step() != SQLITE_ROW || stored.Text(0) != journal->identity_.device_id ||
      stored.Text(1) != journal->identity_.journal_id) return {};
  Statement single_active(db, "SELECT sql FROM sqlite_schema WHERE type='index' "
                               "AND name='single_active_session' AND tbl_name='sessions'");
  if (single_active.Step() != SQLITE_ROW ||
      single_active.Text(0) != "CREATE UNIQUE INDEX single_active_session ON sessions((1)) WHERE ended_seq IS NULL") {
    return {};
  }
  Statement sessions(db, "SELECT id,config,terminal_state,final_seq,ended_seq FROM sessions LIMIT 0");
  Statement commands(db, "SELECT controller_id,epoch,request_id,session_id,body_sha256,kind,outcome "
                         "FROM commands LIMIT 0");
  if (sessions.Step() != SQLITE_DONE || commands.Step() != SQLITE_DONE) return {};
  const auto bounds = journal->Bounds();
  Statement range(db, "SELECT count(*), min(seq), max(seq) FROM reliable_events");
  if (!bounds || !bounds->low_seq || bounds->high_seq > kMaxJournalSequence ||
      bounds->low_seq - 1 > bounds->acked_seq || bounds->acked_seq > bounds->high_seq ||
      range.Step() != SQLITE_ROW) return {};
  if (bounds->low_seq > bounds->high_seq) {
    if (range.Integer(0) != 0 || bounds->high_seq == kMaxJournalSequence) return {};
  } else if (range.Integer(0) != bounds->high_seq - bounds->low_seq + 1 ||
             range.Integer(1) != bounds->low_seq || range.Integer(2) != bounds->high_seq) {
    return {};
  }
  return journal;
}

std::optional<JournalBounds> EventJournal::Bounds() const {
  if (fenced_) return std::nullopt;
  Statement row(db_, "SELECT low_seq,high_seq,acked_seq FROM journal_meta WHERE id=1");
  if (row.Step() != SQLITE_ROW) return std::nullopt;
  return JournalBounds{row.Integer(0), row.Integer(1), row.Integer(2)};
}

JournalCommand EventJournal::ReadCommand(const CommandKey& key) const {
  if (fenced_) return {JournalCommandStatus::kUnavailable, std::nullopt};
  Statement row(db_, "SELECT session_id,body_sha256,kind,outcome FROM commands "
                     "WHERE controller_id=? AND epoch=? AND request_id=?");
  if (!row.BindAll(key.controller_id, key.epoch, key.request_id)) {
    return {JournalCommandStatus::kUnavailable, std::nullopt};
  }
  const auto step = row.Step();
  if (step == SQLITE_DONE) return {JournalCommandStatus::kAbsent, std::nullopt};
  if (step != SQLITE_ROW ||
      row.Integer(2) > static_cast<unsigned>(CommandKind::kAbort) ||
      row.Integer(3) > static_cast<unsigned>(CommandOutcome::kRuntimeFinalAlreadyPublished)) {
    return {JournalCommandStatus::kUnavailable, std::nullopt};
  }
  auto id = row.Text(0);
  Command command{};
  command.key = key;
  command.kind = static_cast<CommandKind>(row.Integer(2));
  command.body_sha256 = row.Text(1);
  if (command.kind != CommandKind::kStart) command.session_id = id;
  return {JournalCommandStatus::kFound, CommandRecord{
      std::move(command), std::move(id), static_cast<CommandOutcome>(row.Integer(3))}};
}

JournalBatch EventJournal::ReadAfter(std::uint64_t cursor, std::size_t max_entries,
                                     std::size_t max_bytes) const {
  const auto bounds = Bounds();
  if (!bounds) return {JournalReadStatus::kUnavailable, {}};
  if (cursor > bounds->high_seq) return {JournalReadStatus::kAhead, {}};
  if (cursor < bounds->low_seq - 1) return {JournalReadStatus::kExpired, {}};
  if (cursor == bounds->high_seq) return {JournalReadStatus::kOk, {}};
  if (!max_entries || !max_bytes) return {JournalReadStatus::kLimit, {}};
  const auto entry_limit = std::min<std::size_t>(max_entries, 16);
  Statement rows(db_, "SELECT seq,body FROM reliable_events WHERE seq>? ORDER BY seq LIMIT ?");
  if (!rows.BindAll(cursor, entry_limit)) {
    return {JournalReadStatus::kUnavailable, {}};
  }
  JournalBatch batch{JournalReadStatus::kOk, {}};
  int step;
  while ((step = rows.Step()) == SQLITE_ROW) {
    const auto seq = rows.Integer(0);
    if (seq != cursor + 1) return {JournalReadStatus::kUnavailable, {}};
    const auto bytes = rows.Bytes(1);
    if (!bytes) return {JournalReadStatus::kUnavailable, {}};
    if (bytes > max_bytes) {
      if (batch.events.empty()) return {JournalReadStatus::kLimit, {}};
      return batch;
    }
    auto wire = rows.Text(1);
    if (wire.size() != bytes) return {JournalReadStatus::kUnavailable, {}};
    max_bytes -= bytes;
    batch.events.push_back({seq, std::move(wire)});
    cursor = seq;
  }
  if (step != SQLITE_DONE || (cursor < bounds->high_seq && batch.events.size() < entry_limit)) {
    return {JournalReadStatus::kUnavailable, {}};
  }
  return batch;
}

bool EventJournal::SameOrigin(const EventOrigin& origin) const {
  return origin.device_id == identity_.device_id && origin.journal_id == identity_.journal_id;
}

CommitOutcome EventJournal::Finish() {
  if (Exec(db_, "COMMIT")) return CommitOutcome::kCommitted;
  if (!sqlite3_get_autocommit(db_) && Exec(db_, "ROLLBACK")) return CommitOutcome::kRejected;
  fenced_ = true;
  return CommitOutcome::kUnknown;
}

CommitOutcome EventJournal::CommitIntent(const Intent& intent, const EventOrigin& origin,
                                         EventLimits limits) {
  const auto& record = intent.record;
  const auto& command = record.command;
  const bool start = command.kind == CommandKind::kStart;
  if (fenced_ || !SameOrigin(origin) || start != intent.new_session.has_value() ||
      (start ? !command.session_id.empty() : command.session_id != record.session_id) ||
      command.key.controller_id.empty() || command.key.epoch.empty() ||
      command.key.request_id.empty() || command.body_sha256.empty()) return CommitOutcome::kRejected;
  Transaction transaction(db_, fenced_);
  if (!transaction) return CommitOutcome::kRejected;
  if (intent.new_session) {
    const auto bounds = Bounds();
    if (!bounds || bounds->high_seq > kMaxJournalSequence - 3) return CommitOutcome::kRejected;
    const auto event = EncodeAccepted(intent, origin, bounds->high_seq + 1, limits);
    const auto snapshot = Snapshot(*intent.new_session);
    if (!event || !snapshot || !Run(db_, "INSERT INTO sessions(id,config) VALUES(?,?)",
                                    record.session_id, *snapshot) || !Record(db_, *event)) {
      return CommitOutcome::kRejected;
    }
  }
  if (!Run(db_, "INSERT INTO commands VALUES(?,?,?,?,?,?,?)",
           command.key.controller_id, command.key.epoch, command.key.request_id,
           record.session_id, command.body_sha256, static_cast<unsigned>(command.kind),
           static_cast<unsigned>(record.outcome))) return CommitOutcome::kRejected;
  return Finish();
}

CommitOutcome EventJournal::CommitCommand(const CommandRecord& record) {
  if (fenced_ || record.outcome == CommandOutcome::kAccepted) return CommitOutcome::kRejected;
  Transaction transaction(db_, fenced_);
  if (!transaction) return CommitOutcome::kRejected;
  const auto& command = record.command;
  if (!Run(db_, "UPDATE commands SET outcome=? WHERE controller_id=? AND epoch=? "
                "AND request_id=? AND session_id=? AND body_sha256=? AND kind=? AND outcome IN (?,?,?)",
           static_cast<unsigned>(record.outcome), command.key.controller_id, command.key.epoch,
           command.key.request_id, record.session_id, command.body_sha256,
           static_cast<unsigned>(command.kind), static_cast<unsigned>(record.outcome),
           static_cast<unsigned>(CommandOutcome::kAccepted),
           static_cast<unsigned>(CommandOutcome::kRunning)) || sqlite3_changes(db_) != 1) {
    return CommitOutcome::kRejected;
  }
  return Finish();
}

CommitOutcome EventJournal::CommitTerminal(const TerminalRecord& terminal,
                                            const SessionConfig& config,
                                            const EventOrigin& origin,
                                            std::uint64_t revision, std::uint32_t rate,
                                            EventLimits limits) {
  if (fenced_ || !SameOrigin(origin)) return CommitOutcome::kRejected;
  Transaction transaction(db_, fenced_);
  if (!transaction) return CommitOutcome::kRejected;
  const auto bounds = Bounds();
  if (!bounds || bounds->high_seq == kMaxJournalSequence) return CommitOutcome::kRejected;
  const auto encoded = EncodeTerminal(terminal, config, origin, bounds->high_seq + 1,
                                      revision, rate, limits);
  const auto snapshot = Snapshot(config);
  if (!encoded || !snapshot) return CommitOutcome::kRejected;
  const std::optional<std::uint64_t> final_seq =
      encoded->final ? std::optional<std::uint64_t>{encoded->final->seq} : std::nullopt;
  if (!Run(db_, "UPDATE sessions SET terminal_state=?,final_seq=?,ended_seq=? "
                "WHERE id=? AND config=? AND ended_seq IS NULL",
           static_cast<unsigned>(terminal.state), final_seq, encoded->ended.seq, terminal.session_id,
           *snapshot) || sqlite3_changes(db_) != 1 ||
      (encoded->final && !Record(db_, *encoded->final)) || !Record(db_, encoded->ended)) {
    return CommitOutcome::kRejected;
  }
  const auto failed = static_cast<unsigned>(CommandOutcome::kFailed);
  const auto stop = terminal.state == SessionState::kCompleted
      ? CommandOutcome::kSucceeded : CommandOutcome::kFailed;
  const auto abort = terminal.state == SessionState::kAborted
      ? CommandOutcome::kApplied : terminal.evidence.final_published
          ? CommandOutcome::kRuntimeFinalAlreadyPublished : CommandOutcome::kAlreadyTerminal;
  if (!Run(db_, "UPDATE commands SET outcome=CASE kind WHEN ? THEN ? WHEN ? THEN ? ELSE ? END "
                "WHERE session_id=? AND outcome IN (?,?)",
           static_cast<unsigned>(CommandKind::kStop), static_cast<unsigned>(stop),
           static_cast<unsigned>(CommandKind::kAbort), static_cast<unsigned>(abort), failed,
           terminal.session_id, static_cast<unsigned>(CommandOutcome::kAccepted),
           static_cast<unsigned>(CommandOutcome::kRunning))) return CommitOutcome::kRejected;
  return Finish();
}

CommitOutcome EventJournal::Acknowledge(std::uint64_t through, std::uint64_t sent) {
  if (fenced_) return CommitOutcome::kRejected;
  Transaction transaction(db_, fenced_);
  const auto bounds = Bounds();
  if (!transaction || !bounds || through > sent || through > bounds->high_seq) {
    return CommitOutcome::kRejected;
  }
  if (!Run(db_, "UPDATE journal_meta SET acked_seq=max(acked_seq,?) WHERE id=1", through)) {
    return CommitOutcome::kRejected;
  }
  return Finish();
}

CommitOutcome EventJournal::PruneAcknowledged(std::optional<std::uint64_t> retain_from) {
  if (fenced_ || (retain_from && *retain_from == 0)) return CommitOutcome::kRejected;
  Transaction transaction(db_, fenced_);
  const auto bounds = Bounds();
  if (!transaction || !bounds) return CommitOutcome::kRejected;
  auto through = std::min(bounds->acked_seq, kMaxJournalSequence - 1);
  if (retain_from) through = std::min(through, *retain_from - 1);
  if (through >= bounds->low_seq &&
      (!Run(db_, "DELETE FROM reliable_events WHERE seq<=?", through) ||
       !Run(db_, "UPDATE journal_meta SET low_seq=? WHERE id=1", through + 1))) {
    return CommitOutcome::kRejected;
  }
  return Finish();
}

}  // namespace asr::service
