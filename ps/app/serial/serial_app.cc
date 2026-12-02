#include "serial_transport.h"
#include "serial_runtime.h"

#include <nlohmann/json.hpp>

#include <poll.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <csignal>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <random>
#include <sstream>
#include <unordered_set>
#include <utility>

namespace asr::serial {
namespace {
using Json = nlohmann::json;
using Clock = OutputQueue::Clock;
using namespace std::chrono_literals;
constexpr char kProfile[] = "mock_finite_1s";
constexpr char kStopPolicy[] = "finish_finite_window";
constexpr std::uint32_t kSamples = 16000;
constexpr std::uint32_t kRate = 16000;
volatile std::sig_atomic_t exit_requested = 0;

void SignalExit(int) { exit_requested = 1; }

enum class State { kReady, kStarting, kRunning, kDraining, kFault };
enum class Scenario { kNormal, kCleanupFault, kSourceFault, kOversize };
constexpr char kMockFinal[] = "串口原型有限会话。";

const char* StateName(State state) {
  switch (state) {
    case State::kReady: return "READY";
    case State::kStarting: return "STARTING";
    case State::kRunning: return "RUNNING";
    case State::kDraining: return "DRAINING";
    case State::kFault: return "FAULT";
  }
  return "FAULT";
}

bool Id(const Json& value) {
  if (!value.is_string()) return false;
  const auto& text = value.get_ref<const std::string&>();
  return !text.empty() && text.size() <= 64 &&
         text.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-") ==
             std::string::npos;
}

bool FieldId(const Json& object, const char* key) {
  const auto field = object.find(key);
  return field != object.end() && Id(*field);
}

std::optional<Json> Parse(const Frame& frame) {
  if (frame.oversized || frame.json.find('\0') != std::string::npos ||
      frame.json.compare(0, 3, "\xef\xbb\xbf") == 0) return std::nullopt;
  struct Duplicate {};
  std::vector<std::unordered_set<std::string>> keys;
  auto callback = [&](int, Json::parse_event_t event, Json& value) {
    if (event == Json::parse_event_t::object_start) keys.emplace_back();
    if (event == Json::parse_event_t::object_end) keys.pop_back();
    if (event == Json::parse_event_t::key &&
        !keys.back().insert(value.get_ref<const std::string&>()).second) throw Duplicate{};
    return true;
  };
  try {
    auto object = Json::parse(frame.json, callback);
    if (object.is_object()) return object;
  } catch (const Duplicate&) {
  } catch (const Json::exception&) {
  }
  return std::nullopt;
}

std::string Instance() {
  std::random_device random;
  std::ostringstream name;
  name << "run-" << std::hex << std::setfill('0');
  for (int i = 0; i < 4; ++i) name << std::setw(8) << static_cast<std::uint32_t>(random());
  return name.str();
}

std::string Wire(const Json& value) { return value.dump() + '\n'; }

class MockApp {
 public:
  explicit MockApp(Scenario scenario) : scenario_(scenario), instance_(Instance()) {}

  void Receive(const Frame& frame, Clock::time_point now) {
    if (link_failed_) return;
    if (!output_.CanReply()) {
      control_dropped_ = true;
      return;
    }
    const auto request = Parse(frame);
    if (!request || !FieldId(*request, "id")) {
      Error("INVALID_REQUEST");
      return;
    }
    const auto& id = request->at("id");
    const auto version = request->find("v");
    if (version == request->end() || !version->is_number_integer()) {
      Reject(id, "INVALID_REQUEST");
      return;
    }
    if (*version != 1) {
      Reject(id, "UNSUPPORTED_VERSION");
      return;
    }
    if (!FieldId(*request, "instance") || !FieldId(*request, "op")) {
      Reject(id, "INVALID_REQUEST");
      return;
    }
    if (request->at("instance") != instance_) {
      Reject(id, "INSTANCE_MISMATCH");
      return;
    }
    const auto& op = request->at("op");
    if (op == "status" && request->size() == 4) {
      Reply(id);
    } else if (op == "start" && request->size() == 5 && FieldId(*request, "profile")) {
      Start(id, request->at("profile"), now);
    } else if (op == "stop" && request->size() == 5 && FieldId(*request, "session")) {
      Stop(id, request->at("session"));
    } else {
      Reject(id, "INVALID_REQUEST");
    }
  }

  void Tick(Clock::time_point now) {
    if (now >= hello_at_) {
      auto hello = Status("hello");
      hello["profiles"] = Json::array({kProfile});
      if (!link_failed_) output_.Hello(Wire(hello));
      hello_at_ = now + 2s;
    }
    if (!active()) return;
    const auto elapsed = now - started_;
    if (state_ == State::kStarting && elapsed >= 50ms) {
      state_ = State::kRunning;
      Notify();
    }
    if (state_ == State::kRunning) {
      if (scenario_ == Scenario::kSourceFault && elapsed >= 300ms) {
        Finish("SOURCE_ERROR", false);
        return;
      }
      const auto milliseconds = std::chrono::duration_cast<std::chrono::milliseconds>(elapsed).count();
      processed_ = static_cast<std::uint32_t>(std::min<std::int64_t>(kSamples, milliseconds * 16));
      while (next_partial_ < 2 && elapsed >= (100 + 500 * next_partial_) * 1ms) {
        if (next_partial_ == 0 && scenario_ == Scenario::kOversize) {
          OfferPartial(std::string(1024, 'x'));
        } else {
          OfferPartial(next_partial_ == 0 ? "串口" : "串口原型有限");
        }
        ++next_partial_;
      }
      if (elapsed >= 1s) {
        state_ = State::kDraining;
        Notify();
      }
    }
    if (state_ == State::kDraining && elapsed >= 1050ms) {
      if (scenario_ == Scenario::kOversize) Finish(nullptr, true, std::string(kFrameBytes, 'x'));
      else Finish(nullptr, scenario_ != Scenario::kCleanupFault, kMockFinal);
    }
  }

  bool active() const {
    return state_ == State::kStarting || state_ == State::kRunning || state_ == State::kDraining;
  }
  bool failed_link() const { return link_failed_; }

  void FailLink() { link_failed_ = true; }

  void Pump(int fd, Clock::time_point now) {
    if (!link_failed_ && !output_.Pump(fd, now)) FailLink();
  }

 private:
  Json Base(const char* type) const {
    return {{"v", 1}, {"type", type}, {"instance", instance_}};
  }

  Json Status(const char* type) const {
    auto status = Base(type);
    status["state"] = StateName(state_);
    status["session"] = session_.empty() ? Json(nullptr) : Json(session_);
    status["outcome"] = outcome_;
    status["stop_pending"] = stop_pending_;
    status["processed_samples"] = processed_;
    status["selected_window_samples"] = kSamples;
    status["sample_rate_hz"] = kRate;
    status["stop_policy"] = kStopPolicy;
    status["partial_suppressed"] = partial_suppressed_;
    return status;
  }

  void Send(Json value) {
    if (!link_failed_ && !output_.Reply(Wire(value))) {
      control_dropped_ = true;
    }
  }

  void Reply(const Json& id, const char* error = nullptr) {
    auto message = Status("reply");
    message["id"] = id;
    message["ok"] = error == nullptr;
    if (error) message["error"] = error;
    Send(std::move(message));
  }

  void Reject(const Json& id, const char* error) { Reply(id, error); }

  Json ErrorFrame(const char* error) const {
    auto message = Base("error");
    message["error"] = error;
    message["session"] = session_.empty() ? Json(nullptr) : Json(session_);
    return message;
  }

  void Error(const char* error) { Send(ErrorFrame(error)); }
  void Notify() {
    auto message = Status("state");
    message["outcome"] = nullptr;
    Send(std::move(message));
  }

  void Start(const Json& id, const Json& profile, Clock::time_point now) {
    if (profile != kProfile) return Reject(id, "UNSUPPORTED_PROFILE");
    if (active()) return Reject(id, "BUSY");
    if (state_ == State::kFault || session_counter_ == UINT32_MAX) return Reject(id, "SOURCE_ERROR");
    session_ = "s" + std::to_string(++session_counter_);
    state_ = State::kStarting;
    stop_pending_ = false;
    partial_suppressed_ = false;
    processed_ = 0;
    next_partial_ = 0;
    started_ = now;
    Reply(id);
  }

  void Stop(const Json& id, const Json& session) {
    if (!active() || session != session_) return Reject(id, "SESSION_MISMATCH");
    if (state_ == State::kStarting) return Reject(id, "BUSY");
    if (state_ == State::kRunning) stop_pending_ = true;
    Reply(id);
  }

  void OfferPartial(const std::string& text) {
    auto partial = Base("partial");
    partial["session"] = session_;
    partial["text"] = text;
    auto wire = Wire(partial);
    if (wire.size() > 1024) {
      partial_suppressed_ = true;
    } else if (!link_failed_) {
      output_.Partial(std::move(wire));
    }
  }

  void Finish(const char* error, bool recovered, const std::string& text = {}) {
    std::vector<std::string> frames;
    if (!error) {
      auto final = Base("final");
      final["session"] = session_;
      final["text"] = text;
      auto wire = Wire(final);
      if (wire.size() > kFrameBytes) error = "OUTPUT_TOO_LARGE";
      else frames.push_back(std::move(wire));
    }
    if (error) frames.push_back(Wire(ErrorFrame(error)));
    const auto id = session_;
    state_ = recovered ? State::kReady : State::kFault;
    outcome_ = !error && recovered ? "COMPLETED" : "FAILED";
    stop_pending_ = false;
    auto message = Status("state");
    message["session"] = id;
    if (!recovered && !error) message["error"] = "SOURCE_ERROR";
    frames.push_back(Wire(message));
    if (recovered) session_.clear();
    if (!link_failed_ && !output_.Terminal(std::move(frames))) FailLink();
    std::cerr << "mock source ended: session=" << id << " outcome=" << outcome_
              << " controls_dropped=" << control_dropped_ << '\n';
  }

  const Scenario scenario_;
  const std::string instance_;
  State state_ = State::kReady;
  Json outcome_ = nullptr;
  OutputQueue output_;
  std::string session_;
  std::uint32_t session_counter_ = 0;
  std::uint32_t processed_ = 0;
  int next_partial_ = 0;
  bool stop_pending_ = false;
  bool partial_suppressed_ = false;
  bool control_dropped_ = false;
  bool link_failed_ = false;
  Clock::time_point started_{};
  Clock::time_point hello_at_{};
};

class RealApp {
 public:
  explicit RealApp(FiniteRuntimeConfig config)
      : config_(std::move(config)), instance_(Instance()) {}

  void Receive(const Frame& frame, Clock::time_point now) {
    (void)now;
    if (link_failed_) return;
    if (!output_.CanReply()) {
      control_dropped_ = true;
      return;
    }
    const auto request = Parse(frame);
    if (!request || !FieldId(*request, "id")) {
      Error("INVALID_REQUEST");
      return;
    }
    const auto& id = request->at("id");
    const auto version = request->find("v");
    if (version == request->end() || !version->is_number_integer()) {
      Reject(id, "INVALID_REQUEST");
      return;
    }
    if (*version != 1) {
      Reject(id, "UNSUPPORTED_VERSION");
      return;
    }
    if (!FieldId(*request, "instance") || !FieldId(*request, "op")) {
      Reject(id, "INVALID_REQUEST");
      return;
    }
    if (request->at("instance") != instance_) {
      Reject(id, "INSTANCE_MISMATCH");
      return;
    }
    const auto& op = request->at("op");
    if (op == "status" && request->size() == 4) {
      Reply(id);
    } else if (op == "start" && request->size() == 5 && FieldId(*request, "profile")) {
      Start(id, request->at("profile"));
    } else if (op == "stop" && request->size() == 5 && FieldId(*request, "session")) {
      Stop(id, request->at("session"));
    } else {
      Reject(id, "INVALID_REQUEST");
    }
  }

  void Tick(Clock::time_point now) {
    if (now >= hello_at_) {
      auto hello = Status("hello");
      hello["profiles"] = Json::array({config_.profile});
      if (!link_failed_) output_.Hello(Wire(hello));
      hello_at_ = now + 2s;
    }
    for (const auto& line : child_.ReadAvailable()) Consume(line);
    child_eof_ = child_.eof();
    int child_status = -1;
    if (child_.PollExit(&child_status)) {
      child_exited_ = true;
      child_status_ = child_status;
    }
    if (active() && child_exited_ && child_eof_) {
      const bool complete = child_status_ == 0 && final_seen_ && !source_error_;
      Finish(complete);
    }
  }

  bool active() const { return state_ == State::kStarting || state_ == State::kRunning ||
                               state_ == State::kDraining; }
  bool failed_link() const { return link_failed_; }
  void FailLink() { link_failed_ = true; }
  void Pump(int fd, Clock::time_point now) {
    if (!link_failed_ && !output_.Pump(fd, now)) FailLink();
  }
  bool may_exit() const { return !active(); }

 private:
  Json Base(const char* type) const {
    return {{"v", 1}, {"type", type}, {"instance", instance_}};
  }

  Json Status(const char* type) const {
    auto message = Base(type);
    message["state"] = StateName(state_);
    message["session"] = session_.empty() ? Json(nullptr) : Json(session_);
    message["outcome"] = outcome_;
    message["stop_pending"] = stop_pending_;
    message["processed_samples"] = processed_;
    message["selected_window_samples"] = config_.selected_window_samples;
    message["sample_rate_hz"] = config_.sample_rate_hz;
    message["stop_policy"] = config_.stop_policy;
    message["partial_suppressed"] = partial_suppressed_;
    return message;
  }

  void Send(Json message) {
    if (!link_failed_ && !output_.Reply(Wire(message))) control_dropped_ = true;
  }
  void Reply(const Json& id, const char* error = nullptr) {
    auto message = Status("reply");
    message["id"] = id;
    message["ok"] = error == nullptr;
    if (error) message["error"] = error;
    Send(std::move(message));
  }
  void Reject(const Json& id, const char* error) { Reply(id, error); }
  Json ErrorFrame(const char* error) const {
    auto message = Base("error");
    message["error"] = error;
    message["session"] = session_.empty() ? Json(nullptr) : Json(session_);
    return message;
  }
  void Error(const char* error) { Send(ErrorFrame(error)); }
  void Notify() {
    auto message = Status("state");
    message["outcome"] = nullptr;
    Send(std::move(message));
  }

  void Start(const Json& id, const Json& profile) {
    if (profile != config_.profile) return Reject(id, "UNSUPPORTED_PROFILE");
    if (active()) return Reject(id, "BUSY");
    if (state_ == State::kFault || session_counter_ == UINT32_MAX) {
      return Reject(id, "SOURCE_ERROR");
    }
    session_ = "s" + std::to_string(++session_counter_);
    state_ = State::kStarting;
    outcome_ = nullptr;
    stop_pending_ = false;
    partial_suppressed_ = false;
    processed_ = 0;
    final_seen_ = false;
    source_error_ = false;
    child_exited_ = false;
    child_eof_ = false;
    child_status_ = -1;
    output_error_.clear();
    const auto accepted_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
        Clock::now().time_since_epoch()).count();
    std::cerr << "P8_SERIAL_START session=" << session_ << " id=" << id.get<std::string>()
              << " t_ns=" << accepted_ns << '\n';
    if (!child_.Start(config_)) {
      source_error_ = true;
      state_ = State::kFault;
      outcome_ = "FAILED";
      Reply(id, "SOURCE_ERROR");
      Notify();
      return;
    }
    Reply(id);
  }

  void Stop(const Json& id, const Json& session) {
    if (!active() || session != session_) return Reject(id, "SESSION_MISMATCH");
    if (state_ == State::kRunning) stop_pending_ = true;
    Reply(id);
  }

  void Consume(const ChildLine& line) {
    if (child_eof_) return;
    if (line.oversized) {
      source_error_ = true;
      return;
    }
    Frame frame{line.json, false};
    const auto event = ParseOutput(frame);
    if (!event || !event->contains("type") || !event->at("type").is_string() ||
        !event->contains("text") || !event->at("text").is_string()) {
      source_error_ = true;
      return;
    }
    const auto type = event->at("type").get<std::string>();
    const auto text = event->at("text").get<std::string>();
    const auto count = event->find("samples");
    if (count == event->end() || !count->is_number_unsigned()) {
      source_error_ = true;
      return;
    }
    const auto value = count->get<std::uint64_t>();
    if (value < processed_ || value > config_.selected_window_samples ||
        (type == "final" && value != config_.selected_window_samples)) {
      source_error_ = true;
      return;
    }
    processed_ = static_cast<std::uint32_t>(value);
    if (type == "partial" && !final_seen_) {
      if (state_ == State::kStarting) {
        state_ = State::kRunning;
        Notify();
      }
      auto message = Base("partial");
      message["session"] = session_;
      message["text"] = text;
      auto wire = Wire(message);
      if (wire.size() > 1024) partial_suppressed_ = true;
      else if (!link_failed_) output_.Partial(std::move(wire));
      return;
    }
    if (type == "final" && !final_seen_) {
      auto message = Base("final");
      message["session"] = session_;
      message["text"] = text;
      auto wire = Wire(message);
      if (wire.size() > kFrameBytes) {
        source_error_ = true;
        output_error_ = "OUTPUT_TOO_LARGE";
        output_.Terminal({Wire(ErrorFrame("OUTPUT_TOO_LARGE"))});
      } else {
        final_seen_ = true;
        state_ = State::kDraining;
        Notify();
        if (!link_failed_ && !output_.Terminal({std::move(wire)})) FailLink();
      }
      return;
    }
    source_error_ = true;
  }

  static std::optional<Json> ParseOutput(const Frame& frame) {
    if (frame.oversized || frame.json.empty() || frame.json.find('\0') != std::string::npos ||
        frame.json.compare(0, 3, "\xef\xbb\xbf") == 0) return std::nullopt;
    try {
      const auto parsed = Json::parse(frame.json);
      if (parsed.is_object() && parsed.size() <= 32) return parsed;
    } catch (const Json::exception&) {
    }
    return std::nullopt;
  }

  void Finish(bool complete) {
    const auto finished_session = session_;
    state_ = complete ? State::kReady : State::kFault;
    outcome_ = complete ? "COMPLETED" : "FAILED";
    stop_pending_ = false;
    if (!complete) {
      if (!output_error_.empty()) Error(output_error_.c_str());
      else if (!final_seen_ || child_status_ != 0 || source_error_) Error("SOURCE_ERROR");
    }
    auto message = Status("state");
    message["session"] = finished_session;
    if (complete) message["outcome"] = "COMPLETED";
    else {
      message["outcome"] = "FAILED";
      message["error"] = "SOURCE_ERROR";
    }
    if (complete) session_.clear();
    if (!link_failed_ && !output_.Terminal({Wire(message)})) FailLink();
    std::cerr << "finite source ended: session=" << finished_session
              << " child_status=" << child_status_ << " final=" << final_seen_
              << " outcome=" << outcome_ << " controls_dropped=" << control_dropped_ << '\n';
  }

  FiniteRuntimeConfig config_;
  const std::string instance_;
  State state_ = State::kReady;
  Json outcome_ = nullptr;
  OutputQueue output_;
  FiniteChild child_;
  std::string session_;
  std::uint32_t session_counter_ = 0;
  std::uint32_t processed_ = 0;
  int child_status_ = -1;
  std::string output_error_;
  bool stop_pending_ = false;
  bool partial_suppressed_ = false;
  bool control_dropped_ = false;
  bool link_failed_ = false;
  bool final_seen_ = false;
  bool source_error_ = false;
  bool child_exited_ = false;
  bool child_eof_ = false;
  Clock::time_point hello_at_{};
};

int Run(SerialPort& port, Scenario scenario) {
  MockApp app(scenario);
  LineFramer framer;
  while (!exit_requested) {
    const auto now = Clock::now();
    app.Tick(now);
    if (app.failed_link()) {
      if (!app.active()) {
        std::cerr << "serial link lost; no active mock source remains\n";
        return 1;
      }
      // Keep advancing the finite source after disconnect without polling a
      // hung-up fd that would wake immediately.
      poll(nullptr, 0, 20);
      continue;
    }
    app.Pump(port.fd(), now);
    pollfd incoming{port.fd(), POLLIN, 0};
    const int ready = poll(&incoming, 1, 20);
    if (ready < 0 && errno == EINTR) continue;
    if (ready < 0 || (incoming.revents & (POLLHUP | POLLERR | POLLNVAL))) {
      app.FailLink();
    } else if (incoming.revents & POLLIN) {
      char bytes[1024];
      const auto count = read(port.fd(), bytes, sizeof(bytes));
      if (count > 0) {
        for (const auto& frame : framer.Feed({bytes, static_cast<std::size_t>(count)})) {
          app.Receive(frame, Clock::now());
        }
      } else if (count == 0 || (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) {
        app.FailLink();
      }
    }
  }
  return 0;
}

int RunFinite(SerialPort& port, FiniteRuntimeConfig config) {
  RealApp app(std::move(config));
  LineFramer framer;
  while (!exit_requested || !app.may_exit()) {
    const auto now = Clock::now();
    app.Tick(now);
    if (app.failed_link()) {
      if (app.may_exit()) return 1;
      poll(nullptr, 0, 20);
      continue;
    }
    app.Pump(port.fd(), now);
    pollfd incoming{port.fd(), POLLIN, 0};
    const int ready = poll(&incoming, 1, 20);
    if (ready < 0 && errno == EINTR) continue;
    if (ready < 0 || (incoming.revents & (POLLHUP | POLLERR | POLLNVAL))) {
      app.FailLink();
    } else if (incoming.revents & POLLIN) {
      char bytes[1024];
      const auto count = read(port.fd(), bytes, sizeof(bytes));
      if (count > 0) {
        for (const auto& frame : framer.Feed({bytes, static_cast<std::size_t>(count)})) {
          app.Receive(frame, Clock::now());
        }
      } else if (count == 0 || (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) {
        app.FailLink();
      }
    }
  }
  return 0;
}
}  // namespace
}  // namespace asr::serial

int main(int argc, char** argv) {
  using namespace asr::serial;
  const bool mock = argc >= 2 && std::string_view(argv[1]) == "--mock-pty";
  const bool finite = argc == 4 && std::string_view(argv[1]) == "--mic-finite";
  const bool lab_uart = argc == 3 && std::string_view(argv[1]) == "--mic-uart-lab";
  if ((!mock && !finite && !lab_uart) || (mock && (argc != 3 && argc != 5))) {
    std::cerr << "usage: serial_app --mock-pty /dev/pts/N "
                 "[--scenario normal|cleanup-fault|source-fault|oversize]\n"
                 "       serial_app --mic-finite CONFIG.json /dev/pts/N\n"
                 "       serial_app --mic-uart-lab CONFIG.json\n";
    return 2;
  }
  if (finite || lab_uart) {
    auto config = FiniteRuntimeConfig::Load(argv[2]);
    if (!config) {
      std::cerr << "invalid finite runtime config\n";
      return 2;
    }
    auto port = lab_uart ? SerialPort::OpenNavigatorLabUart() : SerialPort::OpenMockPty(argv[3]);
    if (!port) {
      std::cerr << (lab_uart ? "lab UART requires console release and configured USB maintenance\n"
                            : "finite runtime requires an exclusive Linux PTY\n");
      return 1;
    }
    std::signal(SIGINT, SignalExit);
    std::signal(SIGTERM, SignalExit);
    return RunFinite(*port, std::move(*config));
  }
  auto scenario = Scenario::kNormal;
  if (argc == 5) {
    if (std::string_view(argv[3]) != "--scenario") return 2;
    const std::string_view name = argv[4];
    if (name == "cleanup-fault") scenario = Scenario::kCleanupFault;
    else if (name == "source-fault") scenario = Scenario::kSourceFault;
    else if (name == "oversize") scenario = Scenario::kOversize;
    else if (name != "normal") return 2;
  }
  auto port = SerialPort::OpenMockPty(argv[2]);
  if (!port) {
    std::cerr << "could not open an exclusive Linux PTY slave\n";
    return 1;
  }
  std::signal(SIGINT, SignalExit);
  std::signal(SIGTERM, SignalExit);
  return Run(*port, scenario);
}
