#include "event_codec.h"

#include <charconv>
#include <unordered_set>
#include <utility>
#include <vector>

namespace asr::service {
namespace {
using Json = nlohmann::json;

struct DuplicateKey {};

Json DecimalOrNull(std::optional<std::uint64_t> value) {
  return value ? Json(std::to_string(*value)) : Json(nullptr);
}

const char* SourceName(SourceKind kind) {
  switch (kind) {
    case SourceKind::kMock: return "mock";
    case SourceKind::kFile: return "file";
    case SourceKind::kMic: return "mic";
  }
  return "";
}

const char* TerminalName(SessionState state) {
  switch (state) {
    case SessionState::kCompleted: return "completed";
    case SessionState::kAborted: return "aborted";
    case SessionState::kInterrupted: return "interrupted";
    case SessionState::kFailed: return "failed";
    default: return "";
  }
}

const char* NormalEnd(EndReason reason) {
  switch (reason) {
    case EndReason::kEof: return "eof";
    case EndReason::kUserStop: return "user_stop";
    case EndReason::kDurationLimit: return "duration_limit";
    default: return "";
  }
}

bool HexDigit(char value) {
  return (value >= '0' && value <= '9') || (value >= 'a' && value <= 'f') ||
         (value >= 'A' && value <= 'F');
}

bool ConfigHash(std::string_view value) {
  if (value.size() != 64) return false;
  for (char digit : value) {
    if (!HexDigit(digit)) return false;
  }
  return true;
}

std::optional<std::string> Envelope(
    const EventOrigin& origin, const std::string& session_id, const char* type,
    std::optional<std::uint64_t> seq, Json payload, std::size_t max_bytes) {
  if ((seq && (*seq == 0 || *seq > kMaxJournalSequence)) || origin.device_id.empty() ||
      !IsUuid(origin.journal_id) || !IsUuid(origin.boot_id) || !IsUuid(session_id)) return std::nullopt;
  try {
    auto wire = Json{
        {"schema_version", 1}, {"type", type}, {"device_id", origin.device_id},
        {"journal_id", origin.journal_id}, {"boot_id", origin.boot_id},
        {"session_id", session_id}, {"seq", DecimalOrNull(seq)},
        {"emitted_mono_us", std::to_string(origin.mono_us)}, {"payload", std::move(payload)}
    }.dump(-1, ' ', false, Json::error_handler_t::strict);
    if (wire.size() > max_bytes) return std::nullopt;
    return wire;
  } catch (const Json::exception&) {
    return std::nullopt;
  }
}

std::optional<SerializedEvent> Reliable(
    const EventOrigin& origin, const std::string& session_id, const char* type,
    std::uint64_t seq, Json payload, std::size_t max_bytes) {
  auto wire = Envelope(origin, session_id, type, seq, std::move(payload), max_bytes);
  if (!wire) return std::nullopt;
  return SerializedEvent{seq, std::move(*wire)};
}

Json Transcript(const RuntimeResult& result, std::uint64_t revision, std::uint32_t rate) {
  return {{"segment_id", "1"}, {"revision", std::to_string(revision)}, {"text", result.text},
          {"sample_rate_hz", rate}, {"last_sample_index", DecimalOrNull(result.last_sample_index)},
          {"capture_epoch", std::to_string(result.run.capture_epoch)},
          {"stream_generation", std::to_string(result.run.stream_generation)}};
}

bool ConfirmedCleanup(const TerminalEvidence& e) {
  if (e.owner_exited != Proof::kConfirmed || e.source_stop != Proof::kConfirmed) return false;
  const auto expected = e.source_kind == SourceKind::kMic ? Proof::kConfirmed
                                                         : Proof::kNotApplicable;
  return e.dma_quiet == expected && e.leases_released == expected;
}
}  // namespace

bool IsUuid(std::string_view value) {
  if (value.size() != 36) return false;
  for (std::size_t i = 0; i < value.size(); ++i) {
    const bool dash = i == 8 || i == 13 || i == 18 || i == 23;
    if (dash ? value[i] != '-' : !HexDigit(value[i])) return false;
  }
  return true;
}

DecodedJson DecodeJson(std::string_view wire, std::size_t max_bytes) {
  if (wire.size() > max_bytes) return {JsonError::kTooLarge, nullptr};
  // The JSON library accepts an optional BOM. The application's wire oracle
  // expects the first bytes to be JSON itself.
  if (wire.empty() || wire.find('\0') != std::string_view::npos ||
      wire.substr(0, 3) == "\xef\xbb\xbf") {
    return {JsonError::kMalformed, nullptr};
  }
  std::vector<std::unordered_set<std::string>> objects;
  const auto accept = [&](int, Json::parse_event_t event, Json& value) {
    if (event == Json::parse_event_t::object_start) {
      objects.emplace_back();
    } else if (event == Json::parse_event_t::object_end) {
      objects.pop_back();
    } else if (event == Json::parse_event_t::key &&
               !objects.back().insert(value.get_ref<const std::string&>()).second) {
      throw DuplicateKey{};
    }
    return true;
  };
  try {
    return {JsonError::kNone, Json::parse(wire.begin(), wire.end(), accept)};
  } catch (const DuplicateKey&) {
    return {JsonError::kDuplicateKey, nullptr};
  } catch (const Json::exception&) {
    return {JsonError::kMalformed, nullptr};
  }
}

std::optional<std::uint64_t> DecodeUint64(std::string_view decimal) {
  if (decimal.empty() || (decimal.size() > 1 && decimal.front() == '0')) return std::nullopt;
  std::uint64_t value;
  const auto result = std::from_chars(decimal.data(), decimal.data() + decimal.size(), value);
  if (result.ec != std::errc{} || result.ptr != decimal.data() + decimal.size()) return std::nullopt;
  return value;
}

std::optional<SerializedEvent> EncodeAccepted(
    const Intent& intent, const EventOrigin& origin, std::uint64_t seq, EventLimits limits) {
  const auto& record = intent.record;
  if (!intent.new_session || record.command.kind != CommandKind::kStart ||
      record.outcome != CommandOutcome::kAccepted ||
      record.session_id != intent.new_session->session_id ||
      !IsUuid(record.command.key.request_id)) return std::nullopt;
  const auto& config = *intent.new_session;
  const auto& source = config.source;
  if (config.max_input_ms == 0 || source.runtime_mode.empty() || source.bundle_id.empty() ||
      !ConfigHash(source.config_sha256)) return std::nullopt;
  return Reliable(origin, config.session_id, "session.accepted", seq, {
      {"request_id", record.command.key.request_id}, {"source_kind", SourceName(source.kind)},
      {"runtime_mode", source.runtime_mode}, {"bundle_id", source.bundle_id},
      {"config_sha256", source.config_sha256}, {"max_input_ms", config.max_input_ms}
  }, limits.event_bytes);
}

std::optional<std::string> EncodePartial(
    const RuntimeResult& partial, const EventOrigin& origin, std::uint64_t revision,
    std::uint32_t rate, EventLimits limits) {
  if (partial.kind != RuntimeResult::Kind::kPartial || revision == 0 || rate == 0 ||
      partial.text.size() > limits.text_bytes) return std::nullopt;
  return Envelope(origin, partial.run.session_id, "transcript.partial", std::nullopt,
                  Transcript(partial, revision, rate), limits.event_bytes);
}

std::optional<SerializedTerminal> EncodeTerminal(
    const TerminalRecord& terminal, const SessionConfig& config, const EventOrigin& origin,
    std::uint64_t next_seq, std::uint64_t final_revision,
    std::uint32_t model_rate_hz, EventLimits limits) {
  const auto& evidence = terminal.evidence;
  const auto* status = TerminalName(terminal.state);
  const bool completed = terminal.state == SessionState::kCompleted;
  if (!*status || terminal.reason.empty() || !ConfigHash(config.source.config_sha256) ||
      terminal.session_id != config.session_id || evidence.run.session_id != terminal.session_id ||
      evidence.source_kind != config.source.kind || evidence.runtime_mode != config.source.runtime_mode ||
      evidence.bundle_id != config.source.bundle_id ||
      next_seq == 0 || next_seq > kMaxJournalSequence || completed != terminal.final.has_value()) {
    return std::nullopt;
  }
  const bool cleanup = ConfirmedCleanup(evidence);
  std::optional<SerializedEvent> final;
  std::optional<std::uint64_t> final_seq;
  if (completed) {
    const auto& result = *terminal.final;
    const auto* end_reason = NormalEnd(evidence.reason);
    if (next_seq == kMaxJournalSequence || !cleanup || !evidence.contiguous || !evidence.error.empty() ||
        !evidence.final_published || !*end_reason || result.kind != RuntimeResult::Kind::kFinal ||
        !(result.run == evidence.run) || !MatchesModelTail(evidence, result) ||
        final_revision == 0 || model_rate_hz == 0 || result.text.size() > limits.text_bytes) {
      return std::nullopt;
    }
    final_seq = next_seq++;
    auto payload = Transcript(result, final_revision, model_rate_hz);
    payload["end_reason"] = end_reason;
    final = Reliable(origin, terminal.session_id, "transcript.final", *final_seq,
                     std::move(payload), limits.event_bytes);
    if (!final) return std::nullopt;
  }
  auto ended = Reliable(origin, terminal.session_id, "session.ended", next_seq, {
      {"status", status}, {"reason_code", terminal.reason}, {"final_seq", DecimalOrNull(final_seq)},
      {"last_sample_index", DecimalOrNull(evidence.last_sample_index)},
      {"input_contiguous", evidence.contiguous}, {"resource_cleanup", cleanup ? "confirmed" : "unknown"},
      {"config_sha256", config.source.config_sha256}
  }, limits.event_bytes);
  if (!ended) return std::nullopt;
  return SerializedTerminal{std::move(final), std::move(*ended)};
}

}  // namespace asr::service
