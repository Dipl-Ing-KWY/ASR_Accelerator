#ifndef ASR_ACCELERATOR_PS_APP_SERVICE_EVENT_JOURNAL_H_
#define ASR_ACCELERATOR_PS_APP_SERVICE_EVENT_JOURNAL_H_

#include "event_codec.h"

#include <memory>
#include <vector>

struct sqlite3;

namespace asr::service {

struct JournalIdentity {
  std::string device_id;
  std::string journal_id;
};

struct JournalBounds {
  std::uint64_t low_seq;
  std::uint64_t high_seq;
  std::uint64_t acked_seq;
};

enum class JournalReadStatus { kOk, kAhead, kExpired, kLimit, kUnavailable };
struct JournalBatch {
  JournalReadStatus status;
  std::vector<SerializedEvent> events;
};
enum class JournalCommandStatus { kFound, kAbsent, kUnavailable };
struct JournalCommand {
  JournalCommandStatus status;
  std::optional<CommandRecord> record;
};

// Synchronous SQLite operations for the exclusive writer owner. The session
// owner must use SessionJournal's asynchronous command/confirmation boundary.
class EventJournal {
 public:
  static std::unique_ptr<EventJournal> Create(const std::string& path,
                                              JournalIdentity identity);
  static std::unique_ptr<EventJournal> Open(const std::string& path,
                                            JournalIdentity identity);
  ~EventJournal();
  EventJournal(const EventJournal&) = delete;
  EventJournal& operator=(const EventJournal&) = delete;

  const JournalIdentity& identity() const noexcept { return identity_; }
  std::optional<JournalBounds> Bounds() const;
  JournalCommand ReadCommand(const CommandKey&) const;
  JournalBatch ReadAfter(std::uint64_t cursor, std::size_t max_entries,
                         std::size_t max_bytes) const;
  CommitOutcome CommitIntent(const Intent&, const EventOrigin&, EventLimits);
  CommitOutcome CommitCommand(const CommandRecord&);
  CommitOutcome CommitTerminal(const TerminalRecord&, const SessionConfig&,
                               const EventOrigin&, std::uint64_t final_revision,
                               std::uint32_t model_rate_hz, EventLimits);
  CommitOutcome Acknowledge(std::uint64_t through_seq, std::uint64_t highest_sent);
  // The caller supplies the earliest sequence pinned by any valid cursor.
  CommitOutcome PruneAcknowledged(std::optional<std::uint64_t> retain_from);

 private:
  EventJournal(sqlite3* db, JournalIdentity identity);
  static std::unique_ptr<EventJournal> Connect(const std::string&, JournalIdentity, bool create);
  bool SameOrigin(const EventOrigin&) const;
  CommitOutcome Finish();

  sqlite3* db_;
  const JournalIdentity identity_;
  bool fenced_ = false;
};

}  // namespace asr::service

#endif
