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

void Check(bool ok, const char* message) {
  if (!ok) throw std::runtime_error(message);
}

class Pipe {
 public:
  Pipe() { Check(pipe2(fd_, O_NONBLOCK | O_CLOEXEC) == 0, "cannot create test pipe"); }
  ~Pipe() { close(fd_[0]); close(fd_[1]); }
  int writer() const { return fd_[1]; }
  std::string Read() {
    std::string result;
    char data[4096];
    for (;;) {
      const auto count = read(fd_[0], data, sizeof(data));
      if (count < 0 && errno == EAGAIN) return result;
      Check(count > 0, "unexpected pipe read");
      result.append(data, static_cast<std::size_t>(count));
    }
  }
 private:
  int fd_[2]{};
};

void ShortWritePreservesFrameBoundariesAndTerminalOrder() {
  Pipe pipe;
  Check(fcntl(pipe.writer(), F_SETPIPE_SZ, 4096) == 4096, "cannot make a bounded short-write pipe");
  OutputQueue queue;
  const auto now = OutputQueue::Clock::time_point{} + 1s;
  const std::string original = std::string(10000, 'X') + '\n';
  Check(queue.Reply(original), "could not enqueue first frame");
  Check(queue.Pump(pipe.writer(), now), "first write failed");
  auto received = pipe.Read();
  Check(!received.empty() && received.size() < original.size(), "first frame was not partially sent");
  queue.Partial("obsolete partial\n");
  Check(queue.Terminal({"complete final\n", "completed state\n"}), "could not enqueue terminal pair");
  for (int attempt = 0; !queue.empty() && attempt < 8; ++attempt) {
    Check(queue.Pump(pipe.writer(), now + 1ms * attempt), "continuation write failed");
    received += pipe.Read();
  }
  Check(queue.empty() && received == original + "complete final\ncompleted state\n",
        "frames interleaved, final arrived out of order, or obsolete partial escaped");
}

void FullPipeEnforcesTimeoutAndReservesTerminalSpace() {
  Pipe pipe;
  Check(fcntl(pipe.writer(), F_SETPIPE_SZ, 4096) == 4096, "cannot make a bounded slow pipe");
  const std::string fill(4096, 'z');
  Check(write(pipe.writer(), fill.data(), fill.size()) == 4096, "could not fill slow pipe");
  OutputQueue queue;
  const auto now = OutputQueue::Clock::time_point{} + 1s;
  for (int i = 0; i < 6; ++i) Check(queue.Reply("reply\n"), "control slot was lost");
  Check(!queue.Reply("excess reply\n"), "new reply consumed a terminal reserve slot");
  Check(queue.Terminal({"final\n", "state\n"}), "terminal pair could not use reserved slots");
  Check(queue.Pump(pipe.writer(), now) && queue.Pump(pipe.writer(), now + 4999ms),
        "EAGAIN before the deadline was reported as loss");
  Check(!queue.Pump(pipe.writer(), now + 5s), "EAGAIN did not time out");
  Check(pipe.Read() == fill, "transmitter bypassed a blocked frame");
}

void PartialIsLatestAndRateLimited() {
  Pipe pipe;
  OutputQueue queue;
  const auto now = OutputQueue::Clock::time_point{} + 1s;
  queue.Partial("first\n");
  Check(queue.Pump(pipe.writer(), now) && pipe.Read() == "first\n", "first partial missing");
  queue.Partial("obsolete\n");
  queue.Partial("latest\n");
  Check(queue.Pump(pipe.writer(), now + 499ms) && pipe.Read().empty(), "partial rate limit exceeded");
  Check(queue.Pump(pipe.writer(), now + 500ms) && pipe.Read() == "latest\n",
        "partial slot did not keep the latest snapshot");
}
}  // namespace

int main() {
  try {
    ShortWritePreservesFrameBoundariesAndTerminalOrder();
    FullPipeEnforcesTimeoutAndReservesTerminalSpace();
    PartialIsLatestAndRateLimited();
    std::cout << "PASS serial transport short writes, timeout, queue reserve and partial rate\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "FAIL serial transport: " << error.what() << '\n';
    return 1;
  }
}
