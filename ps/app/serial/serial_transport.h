#ifndef ASR_ACCELERATOR_PS_APP_SERIAL_SERIAL_TRANSPORT_H_
#define ASR_ACCELERATOR_PS_APP_SERIAL_SERIAL_TRANSPORT_H_

#include <termios.h>

#include <chrono>
#include <cstddef>
#include <deque>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace asr::serial {

inline constexpr std::size_t kFrameBytes = 16 * 1024;
inline constexpr std::size_t kRequestBytes = 1024;

struct Frame {
  std::string json;
  bool oversized;
  std::size_t wire_bytes = 0;
};

class LineFramer {
 public:
  explicit LineFramer(std::size_t request_bytes = kRequestBytes)
      : request_bytes_(request_bytes) {}
  std::vector<Frame> Feed(std::string_view);
 private:
  std::size_t request_bytes_;
  std::size_t pending_wire_bytes_ = 0;
  std::string pending_;
  bool discarding_ = false;
};

class SerialPort {
 public:
  static std::unique_ptr<SerialPort> OpenMockPty(const std::string& path);
  // Same-boot lab mode. The maintenance operator must first release all other holders.
  static std::unique_ptr<SerialPort> OpenNavigatorLabUart();
  ~SerialPort();
  SerialPort(const SerialPort&) = delete;
  SerialPort& operator=(const SerialPort&) = delete;
  int fd() const { return fd_; }
 private:
  static std::unique_ptr<SerialPort> OpenTty(const std::string& path);
  SerialPort(int fd, const termios& previous) : fd_(fd), previous_(previous) {}
  int fd_;
  termios previous_;
};

class OutputQueue {
 public:
  using Clock = std::chrono::steady_clock;
  bool CanReply() const;
  bool Reply(std::string frame);
  void Hello(std::string frame);
  void Partial(std::string frame);
  // Latest waveform only. Control replies, terminal messages and hello take priority.
  void Telemetry(std::string frame);
  bool Terminal(std::vector<std::string> frames);
  bool Pump(int fd, Clock::time_point now);
  bool empty() const { return Count() == 0; }

 private:
  std::size_t Count() const;
  std::deque<std::string> urgent_;
  std::optional<std::string> hello_;
  std::optional<std::string> partial_;
  std::optional<std::string> telemetry_;
  std::optional<std::string> active_;
  std::size_t offset_ = 0;
  std::optional<Clock::time_point> last_partial_;
  std::optional<Clock::time_point> last_telemetry_;
  Clock::time_point deadline_{};
};

}  // namespace asr::serial
#endif
