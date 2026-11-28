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

void DefaultFramerStillEnforcesV1Bound() {
  asr::serial::LineFramer framer;
  Check(framer.Feed(std::string(1022, 'x') + '\r').empty(), "CR without LF emitted a frame");
  auto at_limit = framer.Feed("\n");
  Check(at_limit.size() == 1 && !at_limit[0].oversized && at_limit[0].json.size() == 1022 &&
            at_limit[0].wire_bytes == 1024,
        "default v1 framer rejected or miscounted legal CRLF frame");
  auto over_limit = framer.Feed(std::string(1024, 'x') + '\n');
  Check(over_limit.size() == 1 && over_limit[0].oversized, "default v1 frame cap changed");
}
}  // namespace

int main() {
  try {
    ShortWritePreservesFrameBoundariesAndTerminalOrder();
    FullPipeEnforcesTimeoutAndReservesTerminalSpace();
    PartialIsLatestAndRateLimited();
    DefaultFramerStillEnforcesV1Bound();
    std::cout << "PASS serial transport short writes, timeout, queue reserve, partial rate and v1 frame cap\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "FAIL serial transport: " << error.what() << '\n';
    return 1;
  }
}
