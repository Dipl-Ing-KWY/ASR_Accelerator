#include "ws_hub.h"

#include <algorithm>
#include <stdexcept>
#include <utility>

namespace asr::service {
namespace {
using Json = nlohmann::json;

std::string_view Text(const Json& message, const char* key) {
  const auto value = message.find(key);
  return value != message.end() && value->is_string()
      ? std::string_view(value->get_ref<const std::string&>()) : std::string_view{};
}

bool IsMessage(const Json& message, std::string_view type) {
  if (!message.is_object() || message.size() != 6 || Text(message, "type") != type) return false;
  const auto version = message.find("schema_version");
  return version != message.end() && version->is_number_integer() && *version == 1;
}

std::optional<std::uint64_t> Sequence(const Json& message, const char* key) {
  const auto seq = DecodeUint64(Text(message, key));
  return seq && *seq <= kMaxJournalSequence ? seq : std::nullopt;
}

WsReply Error(int close, const char* code, const char* message) {
  return {Json{{"type", "error"}, {"schema_version", 1},
               {"code", code}, {"message", message}}.dump(), close};
}

WsReply DecodeError(JsonError error) {
  if (error == JsonError::kTooLarge) return Error(1009, "MESSAGE_LIMIT", "Message exceeds limit.");
  return Error(1007, "INVALID_JSON", "Expected a single UTF-8 JSON message.");
}

WsReply Resync(const char* code) {
  return {Json{{"type", "resync_required"}, {"schema_version", 1}, {"code", code}}.dump(), 4009};
}

WsReply StorageError() {
  return Error(1011, "STORAGE_UNAVAILABLE", "Unable to confirm the journal state.");
}
}  // namespace

WsHub::WsHub(EventJournal& journal, std::string journal_id, std::string consumer_id,
             std::size_t max_message_bytes, std::size_t batch_entries, std::size_t batch_bytes)
    : journal_(journal), journal_id_(std::move(journal_id)), consumer_id_(std::move(consumer_id)),
      max_message_bytes_(max_message_bytes), batch_entries_(batch_entries), batch_bytes_(batch_bytes) {
  if (journal_id_ != journal_.identity().journal_id || !IsUuid(journal_id_) || consumer_id_.empty() ||
      !max_message_bytes_ || !batch_entries_ || !batch_bytes_) {
    throw std::invalid_argument("invalid primary subscription configuration");
  }
}

WsReply WsHub::Subscribe(std::uint64_t connection, WsRole role,
                         std::string_view authenticated_consumer, std::string subscription_id,
                         std::string_view wire) {
  if (lease_ && lease_->connection == connection) {
    Disconnect(connection);
    return Error(1008, "ALREADY_SUBSCRIBED", "Connection already subscribed.");
  }
  const auto request = DecodeJson(wire, max_message_bytes_);
  if (request.error != JsonError::kNone) return DecodeError(request.error);
  const auto& message = request.value;
  const auto cursor = Sequence(message, "after_seq");
  const auto journal_id = Text(message, "journal_id");
  if (!IsMessage(message, "subscribe") || !cursor || !IsUuid(journal_id)) {
    return Error(1008, "INVALID_SUBSCRIBE", "Invalid primary subscription.");
  }
  if (role != WsRole::kPrimary || authenticated_consumer != consumer_id_ ||
      Text(message, "role") != "primary" || Text(message, "consumer_id") != consumer_id_) {
    return Error(1008, "FORBIDDEN", "Primary subscription is not authorized.");
  }
  if (!IsUuid(subscription_id) || (lease_ && lease_->id == subscription_id)) return StorageError();
  if (journal_id != journal_id_) return Resync("JOURNAL_MISMATCH");
  const auto bounds = journal_.Bounds();
  if (!bounds) return StorageError();
  if (*cursor > bounds->high_seq) return Resync("CURSOR_AHEAD");
  const auto effective = std::min(*cursor, bounds->acked_seq);
  if (effective < bounds->low_seq - 1) return Resync("HISTORY_EXPIRED");

  WsReply reply{Json{{"type", "subscribed"}, {"schema_version", 1}, {"journal_id", journal_id_},
                     {"subscription_id", subscription_id},
                     {"requested_after_seq", std::to_string(*cursor)},
                     {"effective_after_seq", std::to_string(effective)},
                     {"replay_high_seq", std::to_string(bounds->high_seq)},
                     {"low_seq", std::to_string(bounds->low_seq)},
                     {"acked_seq", std::to_string(bounds->acked_seq)}}.dump()};
  lease_ = Lease{connection, std::move(subscription_id), effective, bounds->high_seq, false, {}};
  return reply;
}

WsDelivery WsHub::PrepareNext(std::uint64_t connection) {
  if (!lease_ || lease_->connection != connection) return {SendResult::kStale, 0, {}};
  auto& lease = *lease_;
  if (lease.pending_ticket) return {SendResult::kBlocked, 0, {}};
  if (!lease.next_ticket) return {SendResult::kLimit, 0, {}};
  if (!lease.replay_complete && lease.sent == lease.replay_high) {
    auto marker = Json{{"type", "replay_complete"}, {"schema_version", 1},
                       {"through_seq", std::to_string(lease.replay_high)}}.dump();
    lease.pending_ticket = lease.next_ticket++;
    return {SendResult::kReady, lease.pending_ticket, std::move(marker)};
  }
  if (lease.batch.empty()) {
    const auto entries = lease.replay_complete ? batch_entries_ : static_cast<std::size_t>(
        std::min<std::uint64_t>(batch_entries_, lease.replay_high - lease.sent));
    auto batch = journal_.ReadAfter(lease.sent, entries, batch_bytes_);
    switch (batch.status) {
      case JournalReadStatus::kExpired:
        Disconnect(connection);
        return {SendResult::kExpired, 0, Resync("HISTORY_EXPIRED").json};
      case JournalReadStatus::kLimit: return {SendResult::kLimit, 0, {}};
      case JournalReadStatus::kAhead:
      case JournalReadStatus::kUnavailable: return {SendResult::kStorageUnavailable, 0, {}};
      case JournalReadStatus::kOk: break;
    }
    if (batch.events.empty()) {
      return {lease.replay_complete ? SendResult::kIdle : SendResult::kStorageUnavailable, 0, {}};
    }
    for (auto& event : batch.events) lease.batch.push_back(std::move(event));
  }
  auto wire = lease.batch.front().json;
  lease.pending_ticket = lease.next_ticket++;
  return {SendResult::kReady, lease.pending_ticket, std::move(wire)};
}

bool WsHub::CompleteSend(std::uint64_t connection, std::uint64_t ticket, bool accepted) {
  if (!lease_ || lease_->connection != connection || !ticket || lease_->pending_ticket != ticket) {
    return false;
  }
  auto& lease = *lease_;
  lease.pending_ticket = 0;
  if (accepted) {
    if (!lease.replay_complete && lease.sent == lease.replay_high) {
      lease.replay_complete = true;
    } else {
      lease.sent = lease.batch.front().seq;
      lease.batch.pop_front();
    }
  }
  return true;
}

WsReply WsHub::Acknowledge(std::uint64_t connection, std::string_view wire) {
  if (!lease_ || lease_->connection != connection) {
    return Error(1008, "STALE_SUBSCRIPTION", "Subscription is not active.");
  }
  const auto fail = [this, connection](WsReply reply) {
    Disconnect(connection);
    return reply;
  };
  const auto request = DecodeJson(wire, max_message_bytes_);
  if (request.error != JsonError::kNone) return fail(DecodeError(request.error));
  const auto& message = request.value;
  const auto through = Sequence(message, "through_seq");
  if (!IsMessage(message, "ack") || !through ||
      Text(message, "consumer_id") != consumer_id_ || Text(message, "journal_id") != journal_id_ ||
      Text(message, "subscription_id") != lease_->id || *through > lease_->sent) {
    return fail(Error(1008, "INVALID_ACK", "ACK is outside the active subscription or sent prefix."));
  }
  if (journal_.Acknowledge(*through, lease_->sent) != CommitOutcome::kCommitted) {
    return fail(StorageError());
  }
  const auto bounds = journal_.Bounds();
  if (!bounds) return fail(StorageError());
  return {Json{{"type", "ack.accepted"}, {"schema_version", 1},
               {"acked_seq", std::to_string(bounds->acked_seq)}}.dump()};
}

void WsHub::Disconnect(std::uint64_t connection) {
  if (lease_ && lease_->connection == connection) lease_.reset();
}

std::optional<std::uint64_t> WsHub::RetainFrom() const {
  if (!lease_ || lease_->sent == kMaxJournalSequence) return std::nullopt;
  return lease_->sent + 1;
}

}  // namespace asr::service
