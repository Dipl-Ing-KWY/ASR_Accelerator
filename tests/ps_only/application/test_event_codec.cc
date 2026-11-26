#include "event_codec.h"

#include <iostream>
#include <limits>
#include <stdexcept>
#include <utility>

namespace {
using namespace asr::service;
using Json = nlohmann::json;

const EventOrigin kOrigin{"asr-board-01", "1b33f030-df85-4c67-b2fe-301721df0910",
                         "e3b38236-3eb8-4e18-8b6a-3251b11b8c55",
                         std::numeric_limits<std::uint64_t>::max()};
constexpr const char* kSessionId = "9ee585ea-fc4d-46f0-a405-6453c58f9042";
constexpr const char* kRequestId = "454329ca-2056-4c4c-9ad7-739e1d7e95f6";
const std::string kHash(64, 'a');
constexpr EventLimits kLimits{16 * 1024, 128 * 1024};

void Check(bool ok, const char* message) {
  if (!ok) throw std::runtime_error(message);
}

void StrictJsonDecoding() {
  const std::string good = R"({"caption":"中文\u0000\t","nested":{"caption":"ok"}} )";
  const auto decoded = DecodeJson(good, good.size());
  Check(decoded.error == JsonError::kNone && decoded.value == Json::parse(good),
        "valid UTF-8, escaped controls or trailing whitespace rejected");
  Check(DecodeJson(good, good.size() - 1).error == JsonError::kTooLarge,
        "over-limit input accepted");
  for (const auto* duplicate : {R"({"a":1,"a":2})", R"({"a":1,"\u0061":2})",
                                R"({"outer":[{"a":1,"a":2}]})"}) {
    Check(DecodeJson(duplicate, 128).error == JsonError::kDuplicateKey,
          "duplicate decoded key was not rejected");
  }
  Check(DecodeJson(R"([{"a":1},{"a":2}])", 128).error == JsonError::kNone,
        "same key in disjoint objects was rejected");
  const std::pair<std::string, const char*> invalid[] = {
      {"", "empty body accepted"},
      {R"({"a":)", "truncated JSON accepted"},
      {R"({} {})", "trailing JSON value accepted"},
      {"{}garbage", "trailing data accepted"},
      {std::string("{}\0{}", 5), "raw NUL hid a second value"},
      {std::string("{}\0", 3), "trailing raw NUL accepted"},
      {std::string("\"x\0y\"", 5), "unescaped NUL in JSON string accepted"},
      {"\xef\xbb\xbf{}", "UTF-8 BOM accepted"},
      {"{\"a\":\"\xc0\xaf\"}", "overlong UTF-8 accepted"},
      {"{\"a\":\"\xed\xa0\x80\"}", "UTF-8 encoded surrogate accepted"},
      {R"({"a":"\ud800"})", "unpaired surrogate escape accepted"},
      {R"({"a":NaN})", "NaN accepted"},
      {R"({"a":Infinity})", "Infinity accepted"},
      {R"({"a":-Infinity})", "negative Infinity accepted"},
  };
  for (const auto& [invalid_wire, note] : invalid) {
    Check(DecodeJson(invalid_wire, 128).error == JsonError::kMalformed, note);
  }
}

void CanonicalUint64UsesItsFullRange() {
  Check(DecodeUint64("0") == 0, "zero rejected");
  Check(DecodeUint64("9007199254740993") == UINT64_C(9007199254740993),
        "integer rounded to a JS safe integer");
  Check(DecodeUint64("18446744073709551615") == std::numeric_limits<std::uint64_t>::max(),
        "uint64 maximum rejected");
  for (const auto* invalid : {"", "00", "01", "-1", "+1", " 1", "1 ", "1\n", "1.0",
                              "1e0", "１", "18446744073709551616", "20000000000000000000"}) {
    Check(!DecodeUint64(invalid), "noncanonical or out-of-range unsigned decimal accepted");
  }
  Check(!DecodeUint64(std::string_view("1\0", 2)), "embedded NUL hid trailing decimal bytes");
}

SessionConfig Config() {
  return {kSessionId,
          {"mock-finite-1s", "CPU_ONLY", "mock-runtime-v1", kHash, SourceKind::kMock,
           StopPolicy::kFinishFiniteWindow, 16000, 1000, 16000},
          1000};
}

TerminalRecord Completed(std::string text = "识别\t文字\"!") {
  constexpr std::uint64_t kIndex = 15999;
  const RunIdentity run{kSessionId, UINT64_MAX, 3};
  return {kSessionId, SessionState::kCompleted, "USER_STOP",
          {run, SourceKind::kMock, "CPU_ONLY", "mock-runtime-v1", EndReason::kUserStop, 16000,
           kIndex, true, true, Proof::kConfirmed, Proof::kNotApplicable,
           Proof::kNotApplicable, Proof::kConfirmed, {}},
          RuntimeResult{run, RuntimeResult::Kind::kFinal, std::move(text), kIndex}};
}

Json Event(const char* kind, const char* seq, Json payload) {
  return {{"schema_version", 1}, {"type", kind}, {"device_id", "asr-board-01"},
          {"journal_id", "1b33f030-df85-4c67-b2fe-301721df0910"},
          {"boot_id", "e3b38236-3eb8-4e18-8b6a-3251b11b8c55"},
          {"session_id", kSessionId}, {"seq", seq}, {"emitted_mono_us", "18446744073709551615"},
          {"payload", std::move(payload)}};
}

void AcceptedEventIdentityAndBounds() {
  Command command{};
  command.kind = CommandKind::kStart;
  command.key.request_id = kRequestId;
  Intent intent{{command, kSessionId, CommandOutcome::kAccepted}, Config()};
  const auto encoded = EncodeAccepted(intent, kOrigin, 1, kLimits);
  Check(encoded && encoded->seq == 1, "session.accepted missing committed-sequence candidate");
  const auto expected = Event("session.accepted", "1",
      {{"request_id", kRequestId}, {"source_kind", "mock"}, {"runtime_mode", "CPU_ONLY"},
       {"bundle_id", "mock-runtime-v1"}, {"config_sha256", kHash}, {"max_input_ms", 1000}});
  Check(Json::parse(encoded->json) == expected, "session.accepted event differs from protocol fixture");
  Check(EncodeAccepted(intent, kOrigin, 1, {kLimits.text_bytes, encoded->json.size()}).has_value(),
        "accepted event exactly at wire limit rejected");
  Check(!EncodeAccepted(intent, kOrigin, 1, {kLimits.text_bytes, encoded->json.size() - 1}),
        "oversized accepted event escaped the wire limit");
  Check(!EncodeAccepted(intent, kOrigin, 0, kLimits) &&
        !EncodeAccepted(intent, kOrigin, kMaxJournalSequence + 1, kLimits), "invalid event sequence accepted");
  intent.record.session_id = "3bcea19a-7d71-43b8-9188-972fe30e2872";
  Check(!EncodeAccepted(intent, kOrigin, 1, kLimits), "different intent and config sessions accepted");
}

void FinalAndEndedAreAnExactAdjacentPair() {
  const auto terminal = Completed();
  const auto encoded = EncodeTerminal(terminal, Config(), kOrigin, 2, UINT64_MAX, 16000, kLimits);
  Check(encoded && encoded->final && encoded->final->seq == 2 && encoded->ended.seq == 3,
        "completed event sequence differs from the adjacent transaction contract");
  const auto final = Event("transcript.final", "2",
      {{"segment_id", "1"}, {"revision", "18446744073709551615"},
       {"text", "识别\t文字\"!"}, {"sample_rate_hz", 16000},
       {"last_sample_index", "15999"}, {"capture_epoch", "18446744073709551615"},
       {"stream_generation", "3"}, {"end_reason", "user_stop"}});
  const auto ended = Event("session.ended", "3",
      {{"status", "completed"}, {"reason_code", "USER_STOP"}, {"final_seq", "2"},
       {"last_sample_index", "15999"}, {"input_contiguous", true},
       {"resource_cleanup", "confirmed"}, {"config_sha256", kHash}});
  Check(Json::parse(encoded->final->json) == final && Json::parse(encoded->ended.json) == ended,
        "terminal event bytes do not decode to the expected immutable values");

  auto empty = Completed("");
  empty.final->last_sample_index.reset();
  empty.evidence.last_sample_index.reset();
  empty.evidence.input_samples = 0;
  const auto empty_result = EncodeTerminal(empty, Config(), kOrigin, 2, 1, 16000, kLimits);
  Check(empty_result && empty_result->final && Json::parse(empty_result->final->json)["payload"] ==
      Json{{"segment_id", "1"}, {"revision", "1"}, {"text", ""}, {"sample_rate_hz", 16000},
           {"last_sample_index", nullptr}, {"capture_epoch", "18446744073709551615"},
           {"stream_generation", "3"}, {"end_reason", "user_stop"}}, "healthy empty final changed shape");
}

void InvalidTerminalInputsCannotProduceAPartialPair() {
  auto unsafe = Completed();
  unsafe.evidence.owner_exited = Proof::kUnknown;
  Check(!EncodeTerminal(unsafe, Config(), kOrigin, 2, 1, 16000, kLimits),
        "missing runtime cleanup proof emitted final");
  auto fault = Completed();
  fault.evidence.error = "INFERENCE_FAILED";
  Check(!EncodeTerminal(fault, Config(), kOrigin, 2, 1, 16000, kLimits),
        "normal final concealed pending terminal error");
  auto stale = Completed();
  --stale.final->run.stream_generation;
  Check(!EncodeTerminal(stale, Config(), kOrigin, 2, 1, 16000, kLimits),
        "final from an old stream generation accepted");
  auto wrong_tail = Completed();
  wrong_tail.evidence.last_sample_index = 10;
  wrong_tail.final->last_sample_index = 10;
  Check(!EncodeTerminal(wrong_tail, Config(), kOrigin, 2, 1, 16000, kLimits),
        "matching but erroneous model tail accepted");
  Check(!EncodeTerminal(Completed("中中"), Config(), kOrigin, 2, 1, 16000, {5, kLimits.event_bytes}),
        "UTF-8 text bound counted characters instead of bytes");
  const auto max_text = EncodeTerminal(Completed("中中"), Config(), kOrigin, 2, 1, 16000,
                                       {6, kLimits.event_bytes});
  Check(max_text && max_text->final, "exact UTF-8 text bound rejected");

  const auto escaped = Completed(std::string(128, '\0'));
  const auto encoded = EncodeTerminal(escaped, Config(), kOrigin, 2, 1, 16000, kLimits);
  Check(encoded && encoded->final && encoded->final->json.size() > encoded->ended.json.size(),
        "escape-expanding fixture did not grow the wire output");
  Check(!EncodeTerminal(escaped, Config(), kOrigin, 2, 1, 16000,
                        {128, encoded->final->json.size() - 1}),
        "serialized escape expansion crossed the byte limit");
  Check(EncodeTerminal(escaped, Config(), kOrigin, 2, 1, 16000,
                       {128, encoded->final->json.size()}).has_value(),
        "escaped final exactly at wire limit rejected");
  Check(!EncodeTerminal(Completed(), Config(), kOrigin, kMaxJournalSequence, 1, 16000, kLimits),
        "two-row transaction accepted with only one sequence remaining");
  const auto last_pair = EncodeTerminal(Completed(), Config(), kOrigin, kMaxJournalSequence - 1,
                                        1, 16000, kLimits);
  Check(last_pair && last_pair->final && last_pair->final->seq == kMaxJournalSequence - 1 &&
        last_pair->ended.seq == kMaxJournalSequence, "last two available journal sequences rejected");
}

void AbnormalTerminalHasNoFinal() {
  auto interrupted = Completed();
  interrupted.state = SessionState::kInterrupted;
  interrupted.reason = "SERVICE_RESTART";
  interrupted.evidence.final_published = false;
  interrupted.evidence.contiguous = false;
  interrupted.evidence.reason = EndReason::kRuntimeError;
  interrupted.evidence.last_sample_index.reset();
  interrupted.evidence.input_samples = 0;
  Check(!EncodeTerminal(interrupted, Config(), kOrigin, 2, 1, 16000, kLimits),
        "unexpected final accepted for an interrupted session");
  interrupted.final.reset();
  const auto encoded = EncodeTerminal(interrupted, Config(), kOrigin, kMaxJournalSequence, 0, 0, kLimits);
  Check(encoded && !encoded->final && encoded->ended.seq == kMaxJournalSequence,
        "interrupted session could not consume the one remaining journal slot");
  const auto expected = Event("session.ended", "9223372036854775807",
      {{"status", "interrupted"}, {"reason_code", "SERVICE_RESTART"}, {"final_seq", nullptr},
       {"last_sample_index", nullptr}, {"input_contiguous", false},
       {"resource_cleanup", "confirmed"}, {"config_sha256", kHash}});
  Check(Json::parse(encoded->ended.json) == expected, "interrupted event differs from fixture");
}

void PartialIsEphemeralAndBounded() {
  const RuntimeResult result{{kSessionId, 2, 7}, RuntimeResult::Kind::kPartial, "更新", 15};
  const auto encoded = EncodePartial(result, kOrigin, 5, 16000, kLimits);
  Check(encoded.has_value(), "partial snapshot did not encode");
  const auto value = Json::parse(*encoded);
  Check(value.at("type") == "transcript.partial" && value.at("seq").is_null() &&
        value.at("payload").at("revision") == "5" && value.at("payload").at("text") == "更新",
        "partial snapshot acquired a reliable sequence or changed text");
  Check(!EncodePartial(result, kOrigin, 0, 16000, kLimits) &&
        !EncodePartial(result, kOrigin, 5, 16000, {5, kLimits.event_bytes}),
        "invalid revision or oversized partial text escaped validation");
}
}  // namespace

int main() {
  bool passed = true;
  for (const auto& [name, test] : {
           std::pair<const char*, void (*)()>{"strict JSON", StrictJsonDecoding},
           {"uint64", CanonicalUint64UsesItsFullRange},
           {"accepted event", AcceptedEventIdentityAndBounds},
           {"partial event", PartialIsEphemeralAndBounded},
           {"terminal pair", FinalAndEndedAreAnExactAdjacentPair},
           {"terminal rejection", InvalidTerminalInputsCannotProduceAPartialPair},
           {"abnormal terminal", AbnormalTerminalHasNoFinal}}) {
    try {
      test();
    } catch (const std::exception& error) {
      std::cerr << "FAIL P8-003 " << name << ": " << error.what() << '\n';
      passed = false;
    }
  }
  if (!passed) return 1;
  std::cout << "PASS P8-003 event codec fixtures and limits\n";
  return 0;
}
