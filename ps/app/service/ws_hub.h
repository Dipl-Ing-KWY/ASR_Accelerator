#ifndef ASR_ACCELERATOR_PS_APP_SERVICE_WS_HUB_H_
#define ASR_ACCELERATOR_PS_APP_SERVICE_WS_HUB_H_

#include "event_journal.h"

#include <deque>

namespace asr::service {

enum class WsRole { kController, kPrimary, kObserver };
struct WsReply {
  std::string json;
  int close_code = 0;  // When set, send the reply before closing the connection.
};
enum class SendResult { kReady, kIdle, kBlocked, kStale, kStorageUnavailable, kLimit, kExpired };
struct WsDelivery {
  SendResult status;
  std::uint64_t ticket = 0;
  // kExpired carries resync_required; the transport sends it and closes 4009.
  std::string json;
};

// Primary subscription state on the serialized journal owner. The transport
// supplies a unique connection key, UUID, and authenticated principal; it
// sends the Subscribe reply before requesting data. Storage calls belong on
// this owner, outside the network callback.
class WsHub {
 public:
  WsHub(EventJournal&, std::string journal_id, std::string consumer_id,
        std::size_t max_message_bytes, std::size_t batch_entries, std::size_t batch_bytes);
  WsHub(const WsHub&) = delete;
  WsHub& operator=(const WsHub&) = delete;

  WsReply Subscribe(std::uint64_t connection, WsRole role, std::string_view authenticated_consumer,
                    std::string subscription_id, std::string_view wire);
  // The owned payload can cross threads. At most one ticket per connection is
  // outstanding. Report true only after the transport writes the whole message.
  WsDelivery PrepareNext(std::uint64_t connection);
  bool CompleteSend(std::uint64_t connection, std::uint64_t ticket, bool accepted);
  WsReply Acknowledge(std::uint64_t connection, std::string_view wire);
  void Disconnect(std::uint64_t connection);
  std::optional<std::uint64_t> RetainFrom() const;

 private:
  struct Lease {
    std::uint64_t connection;
    std::string id;
    std::uint64_t sent;
    std::uint64_t replay_high;
    bool replay_complete = false;
    std::deque<SerializedEvent> batch;
    std::uint64_t next_ticket = 1;
    std::uint64_t pending_ticket = 0;
  };

  EventJournal& journal_;
  const std::string journal_id_;
  const std::string consumer_id_;
  const std::size_t max_message_bytes_;
  const std::size_t batch_entries_;
  const std::size_t batch_bytes_;
  std::optional<Lease> lease_;
};

}  // namespace asr::service

#endif
