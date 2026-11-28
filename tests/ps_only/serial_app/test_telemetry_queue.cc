#include "serial_transport.h"

#include <fcntl.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
using asr::serial::OutputQueue;
using namespace std::chrono_literals;

void Check(bool condition, const char* message) {
  if (!condition) throw std::runtime_error(message);
}

class Pipe {
 public:
  Pipe() { Check(pipe2(fd_, O_NONBLOCK | O_CLOEXEC) == 0, "cannot create telemetry pipe"); }
  ~Pipe() { close(fd_[0]); close(fd_[1]); }
  int writer() const { return fd_[1]; }

  std::string Read() {
    std::string result;
    char bytes[1024];
    for (;;) {
      const auto count = read(fd_[0], bytes, sizeof(bytes));
      if (count < 0 && errno == EAGAIN) return result;
      Check(count > 0, "unexpected telemetry pipe read");
      result.append(bytes, static_cast<std::size_t>(count));
    }
  }

 private:
  int fd_[2]{};
};

void WaveformKeepsLatestAndYieldsToControl() {
  Pipe pipe;
  OutputQueue queue;
  const auto now = OutputQueue::Clock::time_point{} + 1s;
  queue.Telemetry("wave-1\n");
  queue.Telemetry("wave-2\n");
  Check(queue.Pump(pipe.writer(), now) && pipe.Read() == "wave-2\n",
        "telemetry slot did not keep the newest waveform");

  queue.Telemetry("wave-3\n");
  Check(queue.Reply("mode-reply\n"), "mode reply was blocked by telemetry");
  Check(queue.Pump(pipe.writer(), now + 1ms) && pipe.Read() == "mode-reply\n",
        "mode reply did not preempt queued waveform");
  Check(queue.Pump(pipe.writer(), now + 149ms) && pipe.Read().empty(),
        "waveform telemetry bypassed its rate limit");
  Check(queue.Pump(pipe.writer(), now + 150ms) && pipe.Read() == "wave-3\n",
        "latest waveform was not sent after the control reply");
}

void TerminalDropsPendingWaveforms() {
  Pipe pipe;
  OutputQueue queue;
  queue.Telemetry("obsolete-wave\n");
  Check(queue.Terminal({"asr_final\n", "tts_end\n"}), "terminal events could not reserve queue");
  Check(queue.Pump(pipe.writer(), OutputQueue::Clock::time_point{} + 1s),
        "terminal send failed");
  Check(pipe.Read() == "asr_final\n", "pending waveform preceded ASR/TTS terminal");
}
}  // namespace

int main() {
  try {
    WaveformKeepsLatestAndYieldsToControl();
    TerminalDropsPendingWaveforms();
  } catch (const std::exception& error) {
    std::cerr << "FAIL telemetry queue: " << error.what() << '\n';
    return 1;
  }
  std::cout << "PASS waveform latest-only, control priority, rate limit and terminal priority\n";
  return 0;
}
