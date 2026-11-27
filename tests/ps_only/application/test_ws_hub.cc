#include "ws_hub.h"

#include <filesystem>
#include <functional>
#include <iostream>
#include <stdexcept>
#include <utility>

namespace {
using namespace asr::service;
using nlohmann::json;

constexpr const char* kDevice = "asr-board-test";
constexpr const char* kJournalId = "11111111-1111-4111-8111-111111111111";
constexpr const char* kBootId = "22222222-2222-4222-8222-222222222222";
constexpr const char* kEpoch = "33333333-3333-4333-8333-333333333333";
constexpr const char* kConsumer = "summary-node-01";
constexpr const char* kOldLease = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
constexpr const char* kNewLease = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
constexpr const char* kThirdLease = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";
constexpr const char* kFourthLease = "dddddddd-dddd-4ddd-8ddd-dddddddddddd";
constexpr EventLimits kLimits{16 * 1024, 128 * 1024};
constexpr std::size_t kReadBytes = 256 * 1024;
constexpr std::size_t kMessageBytes = 1024;

void Check(bool ok, const char* message) {
  if (!ok) throw std::runtime_error(message);
}

std::string Id(const char* prefix, unsigned value) {
  return std::string(prefix) + std::to_string(value);
}

SessionConfig Config(unsigned i) {
  return {Id("44444444-4444-4444-8444-44444444444", i),
          {"mock-short", "CPU_ONLY", "mock-bundle", std::string(64, '5'), SourceKind::kMock,
           StopPolicy::kFinishFiniteWindow, 16000, 1000, 16000}, 1000};
}

void Start(EventJournal& journal, unsigned i) {
  auto config = Config(i);
  Command command{};
  command.kind = CommandKind::kStart;
  command.key = {"controller-1", kEpoch, Id("55555555-5555-4555-8555-55555555555", i)};
  command.source_id = config.source.source_id;
  command.runtime_mode = config.source.runtime_mode;
  command.bundle_id = config.source.bundle_id;
  command.max_input_ms = config.max_input_ms;
  command.body_sha256 = std::string(64, '6');
  const CommandRecord record{command, config.session_id, CommandOutcome::kAccepted};
  Check(journal.CommitIntent({record, config}, {kDevice, kJournalId, kBootId, i * 1000}, kLimits) ==
            CommitOutcome::kCommitted, "could not append accepted fixture row");
}

void Complete(EventJournal& journal, unsigned i) {
  const auto config = Config(i);
  const RunIdentity run{config.session_id, i, 1};
  const TerminalEvidence evidence{run, SourceKind::kMock, config.source.runtime_mode,
      config.source.bundle_id, EndReason::kEof, 16000, 15999, true, true, Proof::kConfirmed,
      Proof::kNotApplicable, Proof::kNotApplicable, Proof::kConfirmed, {}};
  const RuntimeResult result{run, RuntimeResult::Kind::kFinal, "内容相同也必须逐序补传。", 15999};
  const TerminalRecord terminal{config.session_id, SessionState::kCompleted, "EOF", evidence, result};
  Check(journal.CommitTerminal(terminal, config, {kDevice, kJournalId, kBootId, i * 1000 + 10},
                               2, 16000, kLimits) == CommitOutcome::kCommitted,
        "could not append fixture final and ended");
}

std::unique_ptr<EventJournal> Seed(const std::filesystem::path& path) {
  auto journal = EventJournal::Create(path.string(), {kDevice, kJournalId});
  Check(journal != nullptr, "could not initialize fixture journal");
  for (unsigned session = 1; session <= 3; ++session) {
    Start(*journal, session);
    if (session < 3) Complete(*journal, session);
  }
  Check(journal->Acknowledge(4, 4) == CommitOutcome::kCommitted,
        "failed to initialize acknowledged prefix");
  return journal;
}

std::vector<SerializedEvent> Durable(const EventJournal& journal, std::size_t count) {
  auto rows = journal.ReadAfter(0, 16, kReadBytes);
  Check(rows.status == JournalReadStatus::kOk && rows.events.size() == count,
        "unexpected independent journal fixture");
  return std::move(rows.events);
}

JournalBounds Bounds(const EventJournal& journal) {
  const auto bounds = journal.Bounds();
  Check(bounds.has_value(), "fixture journal became unavailable");
  return *bounds;
}

std::string Subscribe(std::string_view cursor, const char* journal_id = kJournalId,
                      const char* consumer = kConsumer) {
  return json{{"type", "subscribe"}, {"schema_version", 1}, {"role", "primary"},
              {"consumer_id", consumer}, {"journal_id", journal_id}, {"after_seq", cursor}}.dump();
}

std::string Ack(std::string_view cursor, const char* lease, const char* consumer = kConsumer) {
  return json{{"type", "ack"}, {"schema_version", 1}, {"consumer_id", consumer},
              {"journal_id", kJournalId}, {"subscription_id", lease}, {"through_seq", cursor}}.dump();
}

json Body(const WsReply& reply) {
  Check(!reply.json.empty(), "expected a structured WebSocket reply");
  return json::parse(reply.json);
}

void CheckSubscription(const WsReply& reply, const char* lease, const char* requested,
                       const char* effective, const char* high) {
  Check(reply.close_code == 0, "valid primary subscription was closed");
  const auto payload = Body(reply);
  Check(payload.at("type") == "subscribed" && payload.at("schema_version") == 1 &&
        payload.at("subscription_id") == lease && payload.at("journal_id") == kJournalId &&
        payload.at("requested_after_seq") == requested && payload.at("effective_after_seq") == effective &&
        payload.at("replay_high_seq") == high && payload.at("low_seq") == "1" &&
        payload.at("acked_seq") == "4", "subscribed reply did not reflect the frozen cursor");
}

SendResult SendNext(WsHub& hub, std::uint64_t connection,
                    const std::function<bool(std::string_view)>& transport) {
  const auto delivery = hub.PrepareNext(connection);
  if (delivery.status != SendResult::kReady) return delivery.status;
  const bool accepted = transport(delivery.json);
  Check(hub.CompleteSend(connection, delivery.ticket, accepted), "matching completion ticket refused");
  return accepted ? SendResult::kReady : SendResult::kBlocked;
}

std::string Send(WsHub& hub, std::uint64_t connection) {
  std::vector<std::string> frames;
  Check(SendNext(hub, connection, [&](std::string_view wire) {
          frames.emplace_back(wire);
          return true;
        }) == SendResult::kReady, "send did not report successful transfer");
  Check(frames.size() == 1, "one pump must hand off exactly one message");
  return std::move(frames.front());
}

void CheckReplayComplete(const std::string& message, const char* high) {
  const auto fields = json::parse(message);
  Check(fields.at("type") == "replay_complete" && fields.at("schema_version") == 1 &&
        fields.at("through_seq") == high, "replay_complete failed to name the frozen cutoff");
}

void CheckAck(const WsReply& reply, const char* cursor) {
  Check(reply.close_code == 0, "valid ACK returned a close");
  const auto payload = Body(reply);
  Check(payload.at("type") == "ack.accepted" && payload.at("schema_version") == 1 &&
        payload.at("acked_seq") == cursor, "ACK response did not name the persisted watermark");
}

void LostAckAtIdleTailCanBeRecovered(const std::filesystem::path& directory) {
  const auto path = directory / "lost-ack.sqlite";
  auto journal = Seed(path);
  const auto expected = Durable(*journal, 7);
  {
    WsHub hub(*journal, kJournalId, kConsumer, kMessageBytes, 2, kReadBytes);
    CheckSubscription(hub.Subscribe(1, WsRole::kPrimary, kConsumer, kOldLease, Subscribe("7")),
                      kOldLease, "7", "4", "7");
    Check(hub.RetainFrom() == 5, "subscription did not pin the start of unconfirmed replay");
    const auto pending = hub.PrepareNext(1);
    Check(pending.status == SendResult::kReady && pending.json == expected[4].json &&
          hub.PrepareNext(1).status == SendResult::kBlocked,
          "outstanding delivery did not reserve the expected stored frame");
    Check(hub.CompleteSend(1, pending.ticket, false) &&
          !hub.CompleteSend(1, pending.ticket, true),
          "failed transport did not release the ticket exactly once");
    Check(hub.RetainFrom() == 5 && Bounds(*journal).acked_seq == 4,
          "blocked transport moved the retained cursor or persistent ACK");
    for (const auto* event : {&expected[4], &expected[5], &expected[6]}) {
      Check(Send(hub, 1) == event->json, "lost ACK replay changed stored bytes or replay order");
    }
    CheckReplayComplete(Send(hub, 1), "7");
    Check(SendNext(hub, 1, [](std::string_view) {
            throw std::runtime_error("idle tail produced unexpected output"); return false;
          }) == SendResult::kIdle, "empty live tail did not idle");
    Check(Bounds(*journal).acked_seq == 4, "successful transport implicitly advanced durable ACK");
    CheckAck(hub.Acknowledge(1, Ack("7", kOldLease)), "7");
    CheckAck(hub.Acknowledge(1, Ack("6", kOldLease)), "7");
    CheckAck(hub.Acknowledge(1, Ack("7", kOldLease)), "7");
    Check(Bounds(*journal).high_seq == 7 && Bounds(*journal).acked_seq == 7,
          "lost final ACK was not recovered without a fictitious eighth event");
  }
  journal.reset();
  journal = EventJournal::Open(path.string(), {kDevice, kJournalId});
  Check(journal && Bounds(*journal).acked_seq == 7, "ACK success was reported before persistence");
}

void FenceReplacedAndUnsentAcknowledgements(const std::filesystem::path& directory) {
  auto journal = Seed(directory / "fence.sqlite");
  const auto expected = Durable(*journal, 7);
  WsHub hub(*journal, kJournalId, kConsumer, kMessageBytes, 2, kReadBytes);
  CheckSubscription(hub.Subscribe(5, WsRole::kPrimary, kConsumer, kOldLease, Subscribe("4")),
                    kOldLease, "4", "4", "7");
  Check(Send(hub, 5) == expected[4].json, "old primary did not receive sequence 5");
  const auto pending_old = hub.PrepareNext(5);
  Check(pending_old.status == SendResult::kReady && pending_old.json == expected[5].json,
        "replacement fixture did not have an in-flight old frame");
  CheckSubscription(hub.Subscribe(6, WsRole::kPrimary, kConsumer, kNewLease, Subscribe("4")),
                    kNewLease, "4", "4", "7");
  Check(hub.Acknowledge(5, Ack("5", kOldLease)).close_code == 1008 &&
        hub.PrepareNext(5).status == SendResult::kStale &&
        !hub.CompleteSend(5, pending_old.ticket, true),
        "new primary did not fence the older lease");
  hub.Disconnect(5);
  Check(hub.RetainFrom() == 5, "late old disconnect invalidated the current primary");
  Check(Send(hub, 6) == expected[4].json, "replacement primary did not accept sequence 5");
  Check(SendNext(hub, 6, [](std::string_view) { return false; }) == SendResult::kBlocked,
        "could not force a blocked handoff for sequence 6");
  Check(hub.Acknowledge(6, Ack("6", kNewLease)).close_code == 1008,
        "primary confirmed a frame its current transport had not accepted");
  Check(hub.Acknowledge(6, Ack("5", kNewLease)).close_code == 1008 && !hub.RetainFrom(),
        "queued valid ACK remained authorized after a close decision");
  Check(Bounds(*journal).acked_seq == 4, "stale or ahead ACK changed durable state");

  Check(hub.Subscribe(7, WsRole::kPrimary, kConsumer, kThirdLease, Subscribe("4")).close_code == 0,
        "valid reconnect failed after rejected ACK");
  Check(Send(hub, 7) == expected[4].json, "reconnect lost data after an invalid ACK");
  Check(hub.Acknowledge(7, Ack("5", kOldLease)).close_code == 1008,
        "old subscription identifier was accepted on the replacement connection");
  Check(hub.Subscribe(8, WsRole::kPrimary, kConsumer, kFourthLease, Subscribe("4")).close_code == 0 &&
        Send(hub, 8) == expected[4].json, "could not establish a subscription for repeat-subscribe test");
  Check(hub.Subscribe(8, WsRole::kPrimary, kConsumer, kOldLease, Subscribe("4")).close_code == 1008 &&
        hub.Acknowledge(8, Ack("5", kFourthLease)).close_code == 1008 && !hub.RetainFrom(),
        "repeat subscribe did not revoke its connection's existing lease");
  Check(Bounds(*journal).acked_seq == 4, "wrong lease advanced durable ACK");
}

void FreezeReplayCutoffAndFollowLiveAcrossPrune(const std::filesystem::path& directory) {
  auto journal = Seed(directory / "cutoff.sqlite");
  const auto first = Durable(*journal, 7);
  WsHub hub(*journal, kJournalId, kConsumer, kMessageBytes, 1, kReadBytes);
  CheckSubscription(hub.Subscribe(10, WsRole::kPrimary, kConsumer, kNewLease, Subscribe("2")),
                    kNewLease, "2", "2", "7");
  Check(hub.RetainFrom() == 3, "cursor behind ACK was rounded up instead of pinning seq3");
  Check(journal->PruneAcknowledged(hub.RetainFrom()) == CommitOutcome::kCommitted &&
        Bounds(*journal).low_seq == 3, "prune deleted an outstanding replay prefix");
  Check(Send(hub, 10) == first[2].json, "pinned row did not remain replayable");
  Complete(*journal, 3);
  const auto tail = journal->ReadAfter(7, 2, kReadBytes);
  Check(tail.status == JournalReadStatus::kOk && tail.events.size() == 2,
        "live pair fixture did not append at sequence 8 and 9");
  for (std::size_t i = 3; i < first.size(); ++i) {
    Check(Send(hub, 10) == first[i].json, "replay/live transition skipped or reordered a stored row");
  }
  CheckReplayComplete(Send(hub, 10), "7");
  for (const auto& row : tail.events) {
    Check(Send(hub, 10) == row.json, "newly committed live row did not follow replay_complete");
  }
  CheckAck(hub.Acknowledge(10, Ack("9", kNewLease)), "9");
  hub.Disconnect(10);
  Check(!hub.RetainFrom(), "closed subscription retained a stale journal pin");
}

void InvalidMessagesAndBoundedBatches(const std::filesystem::path& directory) {
  auto journal = Seed(directory / "reject.sqlite");
  const auto expected = Durable(*journal, 7);
  WsHub hub(*journal, kJournalId, kConsumer, kMessageBytes, 2, expected[4].json.size() - 1);
  const auto mismatched_journal = hub.Subscribe(20, WsRole::kPrimary, kConsumer, kNewLease,
      Subscribe("4", "99999999-9999-4999-8999-999999999999"));
  const auto ahead = hub.Subscribe(20, WsRole::kPrimary, kConsumer, kNewLease, Subscribe("8"));
  Check(mismatched_journal.close_code == 4009 &&
        Body(mismatched_journal).at("type") == "resync_required" &&
        Body(mismatched_journal).at("code") == "JOURNAL_MISMATCH" &&
        ahead.close_code == 4009 && Body(ahead).at("code") == "CURSOR_AHEAD",
        "cursor or lineage mismatch was silently clipped into the ACK prefix");
  Check(hub.Subscribe(20, WsRole::kPrimary, "wrong-auth", kNewLease, Subscribe("4")).close_code == 1008 &&
        hub.Subscribe(20, WsRole::kPrimary, kConsumer, kNewLease,
                      Subscribe("4", kJournalId, "wrong-body")).close_code == 1008 &&
        hub.Subscribe(20, WsRole::kObserver, kConsumer, kNewLease, Subscribe("4")).close_code == 1008 &&
        hub.Subscribe(20, WsRole::kController, kConsumer, kNewLease, Subscribe("4")).close_code == 1008,
        "primary lease granted to an unauthorized identity or role");
  Check(hub.Subscribe(20, WsRole::kPrimary, kConsumer, kNewLease, "{").close_code == 1007 &&
        hub.Subscribe(20, WsRole::kPrimary, kConsumer, kNewLease,
                      std::string(kMessageBytes + 1, ' ')).close_code == 1009,
        "malformed or oversized WebSocket message received the wrong boundary outcome");
  Check(journal->PruneAcknowledged(std::nullopt) == CommitOutcome::kCommitted &&
        Bounds(*journal).low_seq == 5, "could not create expired cursor fixture");
  const auto expired = hub.Subscribe(20, WsRole::kPrimary, kConsumer, kNewLease, Subscribe("3"));
  Check(expired.close_code == 4009 && Body(expired).at("code") == "HISTORY_EXPIRED",
        "expired cursor did not receive an explicit resync");
  Check(hub.Subscribe(20, WsRole::kPrimary, kConsumer, kNewLease, Subscribe("4")).close_code == 0,
        "cursor immediately preceding low watermark rejected");
  bool visited = false;
  Check(SendNext(hub, 20, [&](std::string_view) { visited = true; return true; }) == SendResult::kLimit &&
        !visited && Bounds(*journal).acked_seq == 4,
        "event larger than configured batch budget was partially sent or acknowledged");
}
}  // namespace

int main(int argc, char** argv) {
  try {
    Check(argc == 2 && std::filesystem::is_directory(argv[1]), "provide a fixture output directory");
    const std::filesystem::path directory(argv[1]);
    LostAckAtIdleTailCanBeRecovered(directory);
    FenceReplacedAndUnsentAcknowledgements(directory);
    FreezeReplayCutoffAndFollowLiveAcrossPrune(directory);
    InvalidMessagesAndBoundedBatches(directory);
    std::cout << "PASS P8-004 primary replay, fencing and durable ACK\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "FAIL P8-004 hub: " << error.what() << '\n';
    return 1;
  }
}
