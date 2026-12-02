#ifndef ASR_ACCELERATOR_PS_APP_SERIAL_SERIAL_RUNTIME_H_
#define ASR_ACCELERATOR_PS_APP_SERIAL_SERIAL_RUNTIME_H_

#include <sys/types.h>

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace asr::serial {

struct FiniteRuntimeConfig {
  std::string profile;
  std::string helper_path;
  std::vector<std::string> helper_args;
  std::string diagnostics_path;
  std::uint32_t selected_window_samples = 0;
  std::uint32_t sample_rate_hz = 0;
  std::string stop_policy;

  static std::optional<FiniteRuntimeConfig> Load(const std::string& path);
};

struct ChildLine {
  std::string json;
  bool oversized = false;
};

// One child per finite session. It is deliberately never signalled or killed:
// stop requests are represented by the serial app's stop_pending state.
class FiniteChild {
 public:
  FiniteChild() = default;
  ~FiniteChild();
  FiniteChild(const FiniteChild&) = delete;
  FiniteChild& operator=(const FiniteChild&) = delete;

  bool Start(const FiniteRuntimeConfig& config);
  std::vector<ChildLine> ReadAvailable();
  // Returns true once the direct child has exited; exit_status is waitpid's
  // normal exit code, or -1 when it was signalled / could not be collected.
  bool PollExit(int* exit_status);
  bool running() const { return pid_ > 0; }
  bool eof() const { return eof_; }

 private:
  pid_t pid_ = -1;
  int stdout_fd_ = -1;
  std::string pending_;
  bool discarding_ = false;
  bool eof_ = false;
  bool exit_seen_ = false;
  int exit_status_ = -1;
};

}  // namespace asr::serial
#endif
