#ifndef ASR_ACCELERATOR_PS_APP_SERVICE_EVENT_CODEC_H_
#define ASR_ACCELERATOR_PS_APP_SERVICE_EVENT_CODEC_H_

#include "session_manager.h"

#include <nlohmann/json.hpp>

#include <string_view>

namespace asr::service {

enum class JsonError { kNone, kMalformed, kDuplicateKey, kTooLarge };

struct DecodedJson {
  JsonError error;
  nlohmann::json value;
};

DecodedJson DecodeJson(std::string_view wire, std::size_t max_bytes);
std::optional<std::uint64_t> DecodeUint64(std::string_view decimal);
bool IsUuid(std::string_view value);

struct EventOrigin {
  std::string device_id;
  std::string journal_id;
  std::string boot_id;
  std::uint64_t mono_us;
};

struct EventLimits {
  std::size_t text_bytes;
  std::size_t event_bytes;
};

struct SerializedEvent {
  std::uint64_t seq;
  std::string json;
};

struct SerializedTerminal {
  std::optional<SerializedEvent> final;
  SerializedEvent ended;
};

inline constexpr std::uint64_t kMaxJournalSequence = INT64_MAX;

// Build before opening a publication transaction. Retain the exact bytes for
// replay. A terminal package is published only after both rows commit.
std::optional<SerializedEvent> EncodeAccepted(
    const Intent&, const EventOrigin&, std::uint64_t seq, EventLimits);
std::optional<std::string> EncodePartial(
    const RuntimeResult&, const EventOrigin&, std::uint64_t revision,
    std::uint32_t model_rate_hz, EventLimits);
std::optional<SerializedTerminal> EncodeTerminal(
    const TerminalRecord&, const SessionConfig&, const EventOrigin&,
    std::uint64_t next_seq, std::uint64_t final_revision,
    std::uint32_t model_rate_hz, EventLimits);

}  // namespace asr::service

#endif
