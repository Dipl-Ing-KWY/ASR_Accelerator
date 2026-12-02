// Target PTY client for checking the v2 serial service against real TX hardware.
#include <nlohmann/json.hpp>

#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>

#include <fcntl.h>
#include <poll.h>
#include <sys/wait.h>
#include <unistd.h>

namespace {
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

void Check(bool ok, const char* reason) {
  if (!ok) throw std::runtime_error(reason);
}

class Client {
 public:
  explicit Client(int fd) : fd_(fd) {}

  void Send(const Json& msg, bool fragmented = false) {
    SendRaw(msg.dump() + '\n', fragmented);
  }

  void SendRaw(const std::string& wire, bool fragmented = false) {
    const auto mandarin = wire.find_first_of("\xe4\xe5\xe6\xe7\xe8\xe9");
    const auto split = mandarin == std::string::npos ? 9 : mandarin + 1;
    std::size_t total = 0;
    while (total < wire.size()) {
      const auto length = fragmented && !total ? split : wire.size() - total;
      const ssize_t sent = write(fd_, wire.data() + total, length);
      if (sent < 0 && errno == EINTR) continue;
      Check(sent > 0, "PTY write failed");
      total += static_cast<std::size_t>(sent);
      if (fragmented && total < wire.size()) std::this_thread::sleep_for(30ms);
    }
  }

  template <typename Predicate>
  Json Receive(Predicate done, std::chrono::seconds timeout) {
    const auto deadline = Clock::now() + timeout;
    while (Clock::now() < deadline) {
      const auto end = buffer_.find('\n');
      if (end != std::string::npos) {
        auto line = buffer_.substr(0, end);
        buffer_.erase(0, end + 1);
        auto value = Json::parse(line);
        Check(value.value("v", 0) == 2, "reply is not v2");
        std::cout << value.dump() << std::endl;
        if (done(value)) return value;
        continue;
      }
      pollfd waiting{fd_, POLLIN, 0};
      const int status = poll(&waiting, 1, 100);
      if (status < 0 && errno == EINTR) continue;
      Check(status >= 0, "PTY poll failed");
      if (!(waiting.revents & POLLIN)) continue;
      char section[4096];
      const ssize_t count = read(fd_, section, sizeof(section));
      if (count < 0 && errno == EINTR) continue;
      Check(count > 0, "PTY ended before the expected event");
      buffer_.append(section, static_cast<std::size_t>(count));
      Check(buffer_.size() <= 32768, "PTY event exceeds the frame bound");
    }
    throw std::runtime_error("expected wire event timed out");
  }

  Json Reply(const char* id) {
    return Receive([&](const Json& msg) {
      return msg.value("type", "") == "reply" && msg.value("id", "") == id;
    }, 5s);
  }

  void Exercise() {
    const auto hello = Receive([](const Json& msg) {
      return msg.value("type", "") == "hello" && msg.value("state", "") == "READY";
    }, 100s);
    Check(hello.at("capabilities") == Json::array({"tts_speak"}) &&
          hello.at("validation_mode") == true && hello.at("deployable") == false,
          "unexpected endpoint capability or qualification flags");
    const auto instance = hello.at("instance").get<std::string>();
    const auto command = [&](const char* id, const char* op) {
      return Json{{"v", 2}, {"instance", instance}, {"id", id}, {"op", op}};
    };
    auto stale = command("stale", "speak");
    stale["instance"] = "old-instance";
    stale["text"] = "你好。";
    Send(stale);
    Check(Reply("stale").at("ok") == false, "stale instance was accepted");

    auto bound = command("status-at-bound", "status").dump();
    SendRaw(bound + std::string(1022 - bound.size(), ' ') + "\r\n");
    Check(Reply("status-at-bound").at("ok") == true, "legal 1024 byte CRLF status was rejected");
    bound = command("status-over-bound", "status").dump();
    SendRaw(bound + std::string(1023 - bound.size(), ' ') + "\r\n");
    Check(Reply("status-over-bound").at("ok") == false, "1025 byte CRLF status was accepted");

    auto manual = command("manual", "speak");
    manual["text"] = "你好，串口播报测试。";
    Send(manual, true);
    const auto first = Reply("manual");
    Check(first.at("ok") == true && first.at("accepted") == true, "manual speech was rejected");
    auto busy = command("busy", "speak");
    busy["text"] = "请继续。";
    Send(busy);
    Check(Reply("busy").at("ok") == false, "a concurrent speech command was accepted");
    Send(command("status-during", "status"));
    Check(Reply("status-during").at("ok") == true, "status was blocked behind synthesis");
    Complete(first.at("request_id").get<std::string>());

    Send(manual);
    Check(Reply("manual").at("ok") == false, "a completed command ID replayed speech");
    auto next = command("model-stub", "speak");
    next["text"] = "请继续。";
    Send(next);
    const auto second = Reply("model-stub");
    Check(second.at("ok") == true && second.at("accepted") == true &&
          second.at("request_id") != first.at("request_id"), "second producer was not independently accepted");
    Complete(second.at("request_id").get<std::string>());
  }

 private:
  void Complete(const std::string& id) {
    const auto terminal = Receive([&](const Json& msg) {
      return msg.value("request_id", "") == id && msg.value("type", "") == "tts_end";
    }, 75s);
    Check(terminal.at("outcome") == "COMPLETED" && terminal.at("resources_safe") == true &&
          terminal.at("partial_played") == false &&
          std::stoull(terminal.at("confirmed_output_frames").get<std::string>()) > 0,
          "playback lacked a verified physical drain");
  }

  int fd_;
  std::string buffer_;
};
}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  const int master = posix_openpt(O_RDWR | O_NOCTTY | O_CLOEXEC);
  if (master < 0 || grantpt(master) || unlockpt(master)) return 2;
  const char* path = ptsname(master);
  if (!path) return 2;
  const pid_t service = fork();
  if (service == 0) {
    execl(argv[1], argv[1], "--pty", path, argv[2], static_cast<char*>(nullptr));
    _exit(127);
  }
  if (service < 0) return 2;
  int result = 0;
  try {
    Client(master).Exercise();
    std::cout << "PASS: v2 manual text, backpressure, no replay, second producer and real TX drain" << std::endl;
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    result = 1;
  }
  kill(service, SIGTERM);
  int status = 0;
  pid_t joined;
  do { joined = waitpid(service, &status, 0); } while (joined < 0 && errno == EINTR);
  close(master);
  return result || joined != service || !WIFEXITED(status) || WEXITSTATUS(status) != 0;
}
