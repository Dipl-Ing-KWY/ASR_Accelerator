#ifndef ASR_ACCELERATOR_PS_APP_SERVICE_RUNTIME_BRIDGE_H_
#define ASR_ACCELERATOR_PS_APP_SERVICE_RUNTIME_BRIDGE_H_

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <variant>

namespace asr::service {

enum class SourceKind { kMock, kFile, kMic };
enum class StopPolicy { kFinishFiniteWindow, kCutoffAtVerifiedBoundary };
enum class Proof { kUnknown, kConfirmed, kNotApplicable };
enum class EndReason { kEof, kUserStop, kDurationLimit, kAbort, kRuntimeError };

struct SourceProfile {
  std::string source_id;
  std::string runtime_mode;
  std::string bundle_id;
  std::string config_sha256;
  SourceKind kind;
  StopPolicy stop_policy;
  std::uint32_t sample_rate;
  std::uint32_t max_input_ms;
  std::uint64_t window_samples;
};

struct SessionConfig {
  std::string session_id;
  SourceProfile source;
  std::uint32_t max_input_ms;
};

struct RunIdentity {
  std::string session_id;
  std::uint64_t capture_epoch;
  std::uint64_t stream_generation;
};

bool operator==(const RunIdentity&, const RunIdentity&);

struct RuntimeReady { RunIdentity run; };

struct InputEnded {
  RunIdentity run;
  EndReason reason;
  std::uint64_t input_samples;
  std::optional<std::uint64_t> stop_observed_sample;
  bool contiguous;
  Proof source_stop;
};

struct RuntimeResult {
  enum class Kind { kPartial, kFinal, kFinalTextLimit };
  RunIdentity run;
  Kind kind;
  std::string text;
  std::optional<std::uint64_t> last_sample_index;
};

struct TerminalEvidence {
  RunIdentity run;
  SourceKind source_kind;
  std::string runtime_mode;
  std::string bundle_id;
  EndReason reason;
  std::uint64_t input_samples;
  std::optional<std::uint64_t> last_sample_index;
  bool contiguous;
  bool final_published;
  Proof source_stop;
  Proof dma_quiet;
  Proof leases_released;
  Proof owner_exited;
  std::string error;
  std::optional<std::uint64_t> model_samples = std::nullopt;
};

bool MatchesModelTail(const TerminalEvidence&, const RuntimeResult&);

enum class AbortOutcome { kApplied, kFinalAlreadyPublished, kRejected };
struct RuntimeAbort { std::string session_id; AbortOutcome outcome; };
using RuntimeEvent = std::variant<RuntimeReady, InputEnded, RuntimeResult,
                                  TerminalEvidence, RuntimeAbort>;

// Calls enqueue work without I/O or callbacks. The runtime owner sends events
// to the serialized session owner, never by calling the manager inline.
class RuntimeBridge {
 public:
  virtual ~RuntimeBridge() = default;
  virtual bool Start(SessionConfig config) = 0;
  virtual bool EnableInput(const std::string& session_id) = 0;
  virtual bool GracefulStop(const std::string& session_id, const std::string& request_id) = 0;
  virtual bool Abort(const std::string& session_id, const std::string& request_id,
                     const std::string& reason) = 0;
};

// Single-owner deterministic bridge for host fixtures. Emit methods represent
// observations at the runtime owner, and each event is consumed once by Poll.
class MockRuntimeBridge final : public RuntimeBridge {
 public:
  explicit MockRuntimeBridge(std::size_t max_text_bytes);
  bool Start(SessionConfig config) override;
  bool EnableInput(const std::string& session_id) override;
  bool GracefulStop(const std::string& session_id, const std::string& request_id) override;
  bool Abort(const std::string& session_id, const std::string& request_id,
             const std::string& reason) override;

  bool Ready(std::uint64_t epoch, std::uint64_t generation);
  bool CloseInput(EndReason reason, std::uint64_t samples,
                  std::optional<std::uint64_t> observed_sample, bool contiguous);
  bool Publish(RuntimeResult::Kind kind, std::string text,
               std::optional<std::uint64_t> last_sample_index);
  bool Finish(TerminalEvidence evidence);
  std::optional<RuntimeEvent> Poll();

  bool input_enabled() const noexcept { return input_enabled_; }

 private:
  const std::size_t max_text_bytes_;
  std::optional<SessionConfig> config_;
  std::optional<RunIdentity> run_;
  std::optional<RuntimeReady> ready_;
  std::optional<InputEnded> eof_;
  std::optional<RuntimeResult> partial_;
  std::optional<RuntimeResult> final_;
  std::optional<RuntimeAbort> abort_;
  std::optional<TerminalEvidence> terminal_;
  bool stop_requested_ = false;
  bool input_enabled_ = false;
  bool input_ended_ = false;
  bool final_published_ = false;
  bool cancelled_ = false;
};

}  // namespace asr::service

#endif
