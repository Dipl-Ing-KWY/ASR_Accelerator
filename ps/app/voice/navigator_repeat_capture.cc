#include "navigator_repeat_capture.h"

#include "pcm_normalizer.h"
#include "stream_resampler.h"
#include "asr_warm_ipc.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <deque>
#include <fstream>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char** environ;

namespace asr::voice {
namespace {
using Json = nlohmann::json;
namespace audio = asr::audio;

constexpr std::size_t kPeriodSamples = 4096;
constexpr std::size_t kPeriodsPerWindow = 2;
constexpr std::size_t kWindowSamples = kPeriodSamples * kPeriodsPerWindow;
constexpr std::size_t kWindowBytes = kWindowSamples * sizeof(std::uint32_t);
constexpr std::size_t kWaveBins = 24;
constexpr std::uint64_t kSampleRate = 48000;
constexpr std::uint64_t kVadFrameSamples = 480;
constexpr std::uint64_t kQuietNs = 3000000000ULL;
constexpr std::uint64_t kMaximumUtteranceSamples = 15 * kSampleRate;
constexpr std::uint64_t kPreRollSamples = 9600;
constexpr const char* kMicModule = "/sys/module/asr_mic_live_probe";
constexpr const char* kMicDevice = "/dev/asr-mic-live";
constexpr const char* kMicModuleFile = "asr_mic_live_probe.ko";
constexpr const char* kAsrBase = "/run/media/mmcblk0p1/p1-003-smoke";

bool WaitReadable(int fd, int timeout_ms) {
  pollfd descriptor{fd, POLLIN, 0};
  int result;
  do { result = poll(&descriptor, 1, timeout_ms); } while (result < 0 && errno == EINTR);
  return result > 0 && (descriptor.revents & POLLIN);
}

int ConnectWarm(const std::string& path) {
  sockaddr_un address{};
  socklen_t length = 0;
  if (!asr::warm_ipc::Connect(path.c_str(), &address, &length)) return -1;
  const int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
  if (fd < 0) return -1;
  if (connect(fd, reinterpret_cast<sockaddr*>(&address), length) != 0) {
    close(fd);
    return -1;
  }
  return fd;
}

bool SendSession(int control, const int descriptors[3]) {
  iovec vector{const_cast<char*>(asr::warm_ipc::kSessionHello),
               sizeof(asr::warm_ipc::kSessionHello) - 1};
  alignas(cmsghdr) char ancillary[CMSG_SPACE(sizeof(int) * 3)]{};
  msghdr message{};
  message.msg_iov = &vector;
  message.msg_iovlen = 1;
  message.msg_control = ancillary;
  message.msg_controllen = sizeof(ancillary);
  cmsghdr* header = CMSG_FIRSTHDR(&message);
  if (!header) return false;
  header->cmsg_level = SOL_SOCKET;
  header->cmsg_type = SCM_RIGHTS;
  header->cmsg_len = CMSG_LEN(sizeof(int) * 3);
  std::memcpy(CMSG_DATA(header), descriptors, sizeof(int) * 3);
  ssize_t count;
  do { count = sendmsg(control, &message, MSG_NOSIGNAL); }
  while (count < 0 && errno == EINTR);
  return count == static_cast<ssize_t>(vector.iov_len);
}

bool SendControl(int fd, char code) {
  ssize_t count;
  do { count = send(fd, &code, 1, MSG_NOSIGNAL); }
  while (count < 0 && errno == EINTR);
  return count == 1;
}

bool ReceiveControl(int fd, char* code, int timeout_ms) {
  if (!WaitReadable(fd, timeout_ms)) return false;
  char byte = 0;
  const ssize_t count = recv(fd, &byte, 1, 0);
  if (count != 1) return false;
  *code = byte;
  return true;
}

bool RunCommand(std::initializer_list<std::string> values) {
  std::vector<std::string> strings(values);
  std::vector<char*> arguments;
  arguments.reserve(strings.size() + 1);
  for (auto& value : strings) arguments.push_back(value.data());
  arguments.push_back(nullptr);
  pid_t child = -1;
  if (posix_spawnp(&child, arguments[0], nullptr, nullptr, arguments.data(), environ) != 0)
    return false;
  int status = 0;
  while (waitpid(child, &status, 0) < 0) {
    if (errno != EINTR) return false;
  }
  return WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

bool UnloadMicModule() {
  for (unsigned attempt = 0; attempt < 10; ++attempt) {
    if (access(kMicModule, F_OK) != 0) return true;
    if (RunCommand({"rmmod", "asr_mic_live_probe"}) && access(kMicModule, F_OK) != 0)
      return true;
    timespec pause{0, 50000000};
    nanosleep(&pause, nullptr);
  }
  return access(kMicModule, F_OK) != 0;
}

std::vector<std::array<int, 2>> MakeWave(const float* samples, std::size_t count,
                                         unsigned gain_percent = 100) {
  std::vector<std::array<int, 2>> bins;
  if (!count) return bins;
  const std::size_t bin_count = std::min(kWaveBins, count);
  bins.reserve(bin_count);
  for (std::size_t bin = 0; bin < bin_count; ++bin) {
    const std::size_t begin = bin * count / bin_count;
    const std::size_t end = (bin + 1) * count / bin_count;
    int low = 32767, high = -32768;
    for (std::size_t i = begin; i < end; ++i) {
      const auto sample = static_cast<std::int32_t>(std::lrint(
          std::clamp(samples[i], -1.0f, 1.0f) * 32767.0f * gain_percent / 100.0f));
      low = std::min(low, static_cast<int>(sample));
      high = std::max(high, static_cast<int>(sample));
    }
    bins.push_back({low, high});
  }
  return bins;
}

bool ReadFileChunked(int fd, std::uint8_t* bytes, std::size_t amount) {
  std::size_t total = 0;
  while (total < amount) {
    const auto count = read(fd, bytes + total, amount - total);
    if (count < 0 && errno == EINTR) continue;
    if (count <= 0) return false;
    total += static_cast<std::size_t>(count);
  }
  return true;
}

class BoundedWarmInputWriter {
 public:
  ~BoundedWarmInputWriter() { AbortAndClose(); }

  bool Start(int fd) {
    if (fd < 0 || started_) return false;
    static std::once_flag ignore_sigpipe;
    std::call_once(ignore_sigpipe, [] { ::signal(SIGPIPE, SIG_IGN); });
    const int flags = fcntl(fd, F_GETFL);
    if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) != 0) return false;
    fd_ = fd;
    started_ = true;
    thread_ = std::thread(&BoundedWarmInputWriter::Run, this);
    return true;
  }

  bool Append(const std::vector<float>& samples) {
    if (samples.empty()) return true;
    std::lock_guard<std::mutex> lock(mutex_);
    if (!started_ || stopping_ || failed_ || samples.size() > kMaximumSamples - queued_samples_)
      return false;
    queue_.push_back(samples);
    queued_samples_ += samples.size();
    ready_.notify_one();
    return true;
  }

  bool Drain() {
    std::unique_lock<std::mutex> lock(mutex_);
    if (!started_) return false;
    if (!finished_.wait_for(lock, std::chrono::milliseconds(asr::warm_ipc::kNoProgressTimeoutMs),
                            [&] { return (queue_.empty() && !writing_) || failed_; }))
      return false;
    return !failed_ && queue_.empty() && !writing_;
  }

  void CloseAfterFinish() {
    Stop(false);
  }

  void AbortAndClose() {
    Stop(true);
  }

  bool failed() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return failed_;
  }

 private:
  static constexpr std::size_t kMaximumSamples = 15 * 16000;

  void Stop(bool abort) {
    {
      std::lock_guard<std::mutex> lock(mutex_);
      if (!started_) return;
      stopping_ = true;
      aborting_ = abort;
      if (abort) {
        queue_.clear();
        queued_samples_ = writing_ ? writing_samples_ : 0;
      }
      ready_.notify_all();
    }
    if (thread_.joinable()) thread_.join();
    started_ = false;
    fd_ = -1;
  }

  void Run() {
    for (;;) {
      std::vector<float> block;
      {
        std::unique_lock<std::mutex> lock(mutex_);
        ready_.wait(lock, [&] { return stopping_ || !queue_.empty(); });
        if (aborting_ || (stopping_ && queue_.empty())) break;
        block = std::move(queue_.front());
        queue_.pop_front();
        writing_ = true;
        writing_samples_ = block.size();
      }
      bool ok = WriteBlock(block);
      {
        std::lock_guard<std::mutex> lock(mutex_);
        writing_ = false;
        queued_samples_ -= block.size();
        writing_samples_ = 0;
        if (!ok) {
          failed_ = true;
          stopping_ = true;
          queue_.clear();
          queued_samples_ = 0;
        }
        finished_.notify_all();
      }
      if (!ok) break;
    }
    if (fd_ >= 0) close(fd_);
    {
      std::lock_guard<std::mutex> lock(mutex_);
      finished_.notify_all();
    }
  }

  bool WriteBlock(const std::vector<float>& block) {
    const auto* bytes = reinterpret_cast<const std::uint8_t*>(block.data());
    std::size_t remaining = block.size() * sizeof(float);
    auto deadline = std::chrono::steady_clock::now() +
                    std::chrono::milliseconds(asr::warm_ipc::kNoProgressTimeoutMs);
    while (remaining) {
      {
        std::lock_guard<std::mutex> lock(mutex_);
        if (aborting_) return false;
      }
      const auto time_left = std::chrono::duration_cast<std::chrono::milliseconds>(
          deadline - std::chrono::steady_clock::now()).count();
      if (time_left <= 0) return false;
      pollfd descriptor{fd_, POLLOUT, 0};
      int polled;
      do { polled = poll(&descriptor, 1, static_cast<int>(std::min<std::int64_t>(time_left, 100))); }
      while (polled < 0 && errno == EINTR);
      if (polled < 0 || (polled > 0 && (descriptor.revents & (POLLERR | POLLHUP | POLLNVAL))))
        return false;
      if (polled == 0 || !(descriptor.revents & POLLOUT)) continue;
      const ssize_t count = write(fd_, bytes, remaining);
      if (count < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) continue;
      if (count <= 0) return false;
      bytes += count;
      remaining -= static_cast<std::size_t>(count);
      deadline = std::chrono::steady_clock::now() +
                 std::chrono::milliseconds(asr::warm_ipc::kNoProgressTimeoutMs);
    }
    return true;
  }

  mutable std::mutex mutex_;
  std::condition_variable ready_, finished_;
  std::deque<std::vector<float>> queue_;
  std::size_t queued_samples_ = 0;
  std::size_t writing_samples_ = 0;
  int fd_ = -1;
  bool started_ = false;
  bool stopping_ = false;
  bool aborting_ = false;
  bool writing_ = false;
  bool failed_ = false;
  std::thread thread_;
};

std::uint64_t MonotonicNs() {
  timespec now{};
  if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) return 0;
  return static_cast<std::uint64_t>(now.tv_sec) * 1000000000ULL + now.tv_nsec;
}

}  // namespace

struct NavigatorRepeatCapture::Impl {
  explicit Impl(std::string root) : bundle(std::move(root)) {}

  std::string bundle;
  std::string socket_path = "/tmp/p9-repeat-asr.sock";
  std::string server_log = "/tmp/p9-repeat-asr.log";
  pid_t server = -1;

  ~Impl() { StopServer(); }

  void StopServer() {
    if (server <= 0) return;
    kill(server, SIGTERM);
    int status = 0;
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(10);
    while (std::chrono::steady_clock::now() < deadline) {
      const pid_t result = waitpid(server, &status, WNOHANG);
      if (result == server || (result < 0 && errno == ECHILD)) {
        server = -1;
        return;
      }
      if (result < 0 && errno != EINTR) break;
      timespec pause{0, 50000000};
      nanosleep(&pause, nullptr);
    }
    if (kill(server, 0) == 0) kill(server, SIGKILL);
    waitpid(server, &status, WNOHANG);
    server = -1;
  }

  bool Prepare(std::string* error) {
    if (server > 0 && kill(server, 0) == 0) return true;
    const std::string resident = "/tmp/p8_navigator_warm/asr-sherpa-hybrid";
    const std::string recognizer = access(resident.c_str(), X_OK) == 0
        ? resident : std::string(kAsrBase) + "/asr-sherpa-hybrid";
    const std::string model = std::string(kAsrBase) + "/model.int8.onnx";
    const std::string tokens = std::string(kAsrBase) + "/tokens.txt";
    const std::string runtime = std::string(kAsrBase) + "/runtime";
    struct stat st{};
    if (stat(recognizer.c_str(), &st) || !S_ISREG(st.st_mode) || access(recognizer.c_str(), X_OK) ||
        stat(model.c_str(), &st) || stat(tokens.c_str(), &st) ||
        stat((runtime + "/libonnxruntime.so").c_str(), &st)) {
      *error = "ASR_MODEL_RUNTIME_UNAVAILABLE";
      return false;
    }
    unlink(socket_path.c_str());
    unlink(server_log.c_str());
    const int output = open(server_log.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
    const int discard = open("/dev/null", O_WRONLY | O_CLOEXEC);
    if (output < 0 || discard < 0) {
      if (output >= 0) close(output);
      if (discard >= 0) close(discard);
      *error = "ASR_LOG_OPEN_FAILED";
      return false;
    }
    posix_spawn_file_actions_t actions;
    if (posix_spawn_file_actions_init(&actions) != 0) {
      close(output);
      close(discard);
      *error = "ASR_SERVER_FILE_ACTION_FAILED";
      return false;
    }
    const int stderr_action = posix_spawn_file_actions_adddup2(&actions, output, STDERR_FILENO);
    const int stdout_action = posix_spawn_file_actions_adddup2(&actions, discard, STDOUT_FILENO);
    if (stderr_action != 0 || stdout_action != 0) {
      posix_spawn_file_actions_destroy(&actions);
      close(output);
      close(discard);
      *error = "ASR_SERVER_FILE_ACTION_FAILED";
      return false;
    }
    const std::string library_path = std::string(bundle) + ":" + runtime;
    std::vector<std::string> environment;
    for (char** item = environ; *item; ++item) {
      if (std::strncmp(*item, "ASR_CPU_BENCH_THREADS=", 22) != 0 &&
          std::strncmp(*item, "LD_LIBRARY_PATH=", 16) != 0)
        environment.emplace_back(*item);
    }
    environment.emplace_back("ASR_CPU_BENCH_THREADS=2");
    environment.emplace_back("LD_LIBRARY_PATH=" + library_path);
    std::vector<char*> envp;
    for (auto& value : environment) envp.push_back(value.data());
    envp.push_back(nullptr);
    std::vector<std::string> arguments{recognizer, "--warm-server", model, tokens, socket_path};
    std::vector<char*> argv;
    for (auto& value : arguments) argv.push_back(value.data());
    argv.push_back(nullptr);
    pid_t child = -1;
    const int spawn_result = posix_spawn(&child, recognizer.c_str(), &actions, nullptr,
                                         argv.data(), envp.data());
    posix_spawn_file_actions_destroy(&actions);
    close(output);
    close(discard);
    if (spawn_result != 0) {
      *error = "ASR_SERVER_SPAWN_FAILED";
      return false;
    }
    server = child;
    for (unsigned attempt = 0; attempt < 900; ++attempt) {
      int status = 0;
      if (waitpid(server, &status, WNOHANG) == server) {
        server = -1;
        *error = "ASR_SERVER_INIT_FAILED";
        return false;
      }
      std::ifstream log(server_log);
      std::string line;
      while (std::getline(log, line)) {
        if (line.find("ASR_WARM_READY ") != std::string::npos && access(socket_path.c_str(), F_OK) == 0)
          return true;
      }
      timespec pause{0, 100000000};
      nanosleep(&pause, nullptr);
    }
    *error = "ASR_SERVER_INIT_TIMEOUT";
    StopServer();
    return false;
  }

  bool CaptureWindow(std::array<std::vector<std::uint8_t>, kPeriodsPerWindow>* periods,
                     std::uint64_t* data_end_ns, std::string* error) {
    if (access(kMicModule, F_OK) == 0 || access(kMicDevice, F_OK) == 0) {
      *error = "MIC_DEVICE_ALREADY_OWNED";
      return false;
    }
    const auto module_file = bundle + "/" + kMicModuleFile;
    if (!RunCommand({"insmod", module_file, "enable=1", "short_capture=1"})) {
      *error = "MIC_MODULE_LOAD_FAILED";
      return false;
    }
    const int microphone = open(kMicDevice, O_RDONLY | O_CLOEXEC);
    if (microphone < 0) {
      *error = "MIC_DEVICE_OPEN_FAILED";
      UnloadMicModule();
      return false;
    }
    bool ok = true;
    for (auto& period : *periods) {
      period.resize(kPeriodSamples * 4);
      if (!ReadFileChunked(microphone, period.data(), period.size())) {
        ok = false;
        break;
      }
    }
    if (ok) *data_end_ns = MonotonicNs();
    std::uint8_t byte = 0;
    ssize_t eof;
    do { eof = read(microphone, &byte, 1); } while (eof < 0 && errno == EINTR);
    ok = ok && eof == 0;
    if (close(microphone) != 0) ok = false;
    if (!UnloadMicModule()) ok = false;
    if (!ok) *error = "MIC_CAPTURE_DID_NOT_DRAIN_SAFELY";
    return ok;
  }

  bool BeginSession(int* control, int* input, int* results,
                    int* ready, std::string* error,
                    std::thread* result_reader, std::string* final_text,
                    bool* result_ok, unsigned* final_count) {
    int write_pipe[2] = {-1, -1};
    int result_pipe[2] = {-1, -1};
    int ready_pipe[2] = {-1, -1};
    if (pipe2(write_pipe, O_CLOEXEC) || pipe2(result_pipe, O_CLOEXEC) ||
        pipe2(ready_pipe, O_CLOEXEC)) {
      for (const int fd : write_pipe) if (fd >= 0) close(fd);
      for (const int fd : result_pipe) if (fd >= 0) close(fd);
      for (const int fd : ready_pipe) if (fd >= 0) close(fd);
      *error = "ASR_PIPE_CREATE_FAILED";
      return false;
    }
    *control = ConnectWarm(socket_path);
    if (*control < 0) {
      for (const int fd : write_pipe) if (fd >= 0) close(fd);
      for (const int fd : result_pipe) if (fd >= 0) close(fd);
      for (const int fd : ready_pipe) if (fd >= 0) close(fd);
      *error = "ASR_SESSION_CONNECT_FAILED";
      return false;
    }
    const int fds[] = {write_pipe[0], result_pipe[1], ready_pipe[1]};
    const bool sent = SendSession(*control, fds);
    close(write_pipe[0]);
    close(result_pipe[1]);
    close(ready_pipe[1]);
    if (!sent) {
      close(*control);
      close(write_pipe[1]);
      close(result_pipe[0]);
      close(ready_pipe[0]);
      *error = "ASR_SESSION_HANDOFF_FAILED";
      return false;
    }
    *input = write_pipe[1];
    *results = result_pipe[0];
    *ready = ready_pipe[0];
    const auto abort_start = [&] {
      if (*input >= 0) { close(*input); *input = -1; }
      SendControl(*control, asr::warm_ipc::kAbort);
      char ignored = 0;
      ReceiveControl(*control, &ignored, asr::warm_ipc::kNoProgressTimeoutMs);
      close(*control); *control = -1;
      close(*ready); *ready = -1;
      close(*results); *results = -1;
    };
    if (!WaitReadable(*ready, asr::warm_ipc::kHandshakeTimeoutMs)) {
      *error = "ASR_SESSION_READY_TIMEOUT";
      abort_start();
      return false;
    }
    char marker = 0;
    if (read(*ready, &marker, 1) != 1 || marker != asr::warm_ipc::kReady) {
      *error = "ASR_SESSION_NOT_READY";
      abort_start();
      return false;
    }
    *result_reader = std::thread([fd=*results, final_text, result_ok, final_count] {
      std::string line;
      std::array<char, 4096> buffer{};
      bool valid = true;
      auto deadline = std::chrono::steady_clock::now() +
                      std::chrono::milliseconds(asr::warm_ipc::kNoProgressTimeoutMs);
      for (;;) {
        const auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(
            deadline - std::chrono::steady_clock::now()).count();
        pollfd descriptor{fd, POLLIN, 0};
        int polled;
        do { polled = poll(&descriptor, 1, static_cast<int>(std::max<std::int64_t>(remaining, 0))); }
        while (polled < 0 && errno == EINTR);
        if (remaining <= 0 || polled <= 0 ||
            !(descriptor.revents & (POLLIN | POLLHUP | POLLERR))) {
          valid = false;
          break;
        }
        ssize_t count;
        do { count = read(fd, buffer.data(), buffer.size()); }
        while (count < 0 && errno == EINTR);
        if (count == 0) break;
        if (count < 0) { valid = false; break; }
        deadline = std::chrono::steady_clock::now() +
                   std::chrono::milliseconds(asr::warm_ipc::kNoProgressTimeoutMs);
        for (ssize_t i = 0; i < count; ++i) {
          if (buffer[static_cast<std::size_t>(i)] != '\n') {
            if (line.size() >= 4096) valid = false;
            else line.push_back(buffer[static_cast<std::size_t>(i)]);
            continue;
          }
          try {
            const auto message = Json::parse(line);
            if (message.value("type", std::string()) == "final" &&
                message.contains("text") && message["text"].is_string()) {
              ++*final_count;
              *final_text = message["text"].get<std::string>();
            }
          } catch (const Json::exception&) { valid = false; }
          line.clear();
        }
        if (!valid) break;
      }
      if (!line.empty()) valid = false;
      close(fd);
      *result_ok = valid;
    });
    return true;
  }

};

NavigatorRepeatCapture::NavigatorRepeatCapture(std::string bundle)
    : impl_(new Impl(std::move(bundle))) {}
NavigatorRepeatCapture::~NavigatorRepeatCapture() { delete impl_; }

bool NavigatorRepeatCapture::Prepare(std::string* error) {
  return impl_->Prepare(error);
}

bool NavigatorRepeatCapture::Capture(
    const std::function<bool()>& keep_listening,
    const std::function<unsigned()>& sensitivity,
    const std::function<void(const char*)>& state,
    const std::function<void(const std::vector<std::array<int, 2>>&)>& wave,
    std::string* transcript,
    std::string* error) {
  if (!keep_listening || !sensitivity || !state || !wave || !transcript || !error) {
    if (error) *error = "INVALID_CAPTURE_CALLBACK";
    return false;
  }
  transcript->clear();
  std::deque<float> pre_roll;
  std::unique_ptr<audio::StreamResampler> resampler;

  int control = -1, input = -1, results = -1, ready = -1;
  std::thread result_reader;
  BoundedWarmInputWriter input_writer;
  bool result_ok = true;
  unsigned final_count = 0;
  std::string final_text;
  bool active = false;
  std::uint64_t quiet_samples = 0, utterance_samples = 0;
  std::uint64_t captured_samples = 0, total_window_time_ns = 0;
  std::uint64_t previous_data_end_ns = 0, total_gap_ns = 0, maximum_gap_ns = 0;
  std::uint64_t last_voiced_ns = 0;
  std::uint64_t decision_ns = 0;
  unsigned window_count = 0, natural_eof_count = 0;
  unsigned consecutive_voiced_bins = 0;

  auto finish_session = [&](bool canceled) -> bool {
    bool safe = true;
    bool finish_asr = !canceled;
    if (finish_asr && !input_writer.Drain()) {
      safe = false;
      finish_asr = false;
    }
    if (control >= 0) {
      if (!SendControl(control, finish_asr ? asr::warm_ipc::kFinish : asr::warm_ipc::kAbort)) safe = false;
    }
    if (input >= 0) { close(input); input = -1; }
    if (finish_asr) input_writer.CloseAfterFinish();
    else input_writer.AbortAndClose();
    if (control >= 0) {
      char completion = 0;
      if (!ReceiveControl(control, &completion, asr::warm_ipc::kNoProgressTimeoutMs) ||
          completion != (finish_asr ? asr::warm_ipc::kSuccess : asr::warm_ipc::kFailure)) safe = false;
      close(control);
      control = -1;
    }
    if (ready >= 0) { close(ready); ready = -1; }
    if (result_reader.joinable()) result_reader.join();
    if (results >= 0) { results = -1; }
    if (!result_ok) safe = false;
    return safe;
  };

  while (keep_listening()) {
    std::array<std::vector<std::uint8_t>, kPeriodsPerWindow> periods;
    const std::uint64_t window_begin_ns = MonotonicNs();
    std::uint64_t data_end_ns = 0;
    if (!impl_->CaptureWindow(&periods, &data_end_ns, error)) {
      if (active) finish_session(true);
      state("FAULT");
      return false;
    }
    const std::uint64_t window_end_ns = MonotonicNs();
    const std::uint64_t window_start_ns = data_end_ns -
        kWindowSamples * 1000000000ULL / kSampleRate;
    ++window_count;
    ++natural_eof_count;
    captured_samples += kWindowSamples;
    total_window_time_ns += window_end_ns - window_begin_ns;
    const std::uint64_t gap_ns = previous_data_end_ns && window_start_ns > previous_data_end_ns
        ? window_start_ns - previous_data_end_ns : 0;
    total_gap_ns += gap_ns;
    maximum_gap_ns = std::max(maximum_gap_ns, gap_ns);
    previous_data_end_ns = data_end_ns;
    if (window_count <= 5) {
      std::fprintf(stderr,
                   "REPEAT_WINDOW seq=%u samples=%zu natural_eof=1 service_ns=%llu gap_ns=%llu\n",
                   window_count, kWindowSamples,
                   static_cast<unsigned long long>(window_end_ns - window_begin_ns),
                   static_cast<unsigned long long>(gap_ns));
    }
    if (!keep_listening()) break;
    std::vector<std::uint8_t> bytes;
    bytes.reserve(kWindowBytes);
    for (auto& period : periods) bytes.insert(bytes.end(), period.begin(), period.end());
    std::vector<float> normalized(kWindowSamples);
    if (audio::NormalizePcm32Le(bytes.data(), bytes.size(), 24,
                               normalized.data(), normalized.size()) != audio::PcmNormalizeStatus::kOk) {
      *error = "MIC_PCM_INVALID";
      if (active) finish_session(true);
      state("FAULT");
      return false;
    }
    wave(MakeWave(normalized.data(), normalized.size()));

    bool ended_by_wall_silence = false;
    for (std::size_t offset = 0; offset < normalized.size(); offset += kVadFrameSamples) {
      const auto amount = std::min<std::size_t>(kVadFrameSamples, normalized.size() - offset);
      double mean = 0.0;
      for (std::size_t i = 0; i < amount; ++i) mean += normalized[offset + i];
      mean /= static_cast<double>(amount);
      double square = 0.0;
      for (std::size_t i = 0; i < amount; ++i) {
        const double centered = normalized[offset + i] - mean;
        square += centered * centered;
      }
      const float rms = static_cast<float>(std::sqrt(square / static_cast<double>(amount)));
      const unsigned level = std::min(100U, sensitivity());
      const float threshold = std::pow(10.0f, (-54.0f - 0.32f * level) / 20.0f);
      const bool voiced = rms >= threshold;
      consecutive_voiced_bins = voiced ? consecutive_voiced_bins + 1 : 0;
      const bool confirmed_voice = voiced && consecutive_voiced_bins >= 2;
      const std::uint64_t bin_end_ns = window_start_ns +
          (offset + amount) * 1000000000ULL / kSampleRate;
      if (!active) {
        for (std::size_t i = 0; i < amount; ++i) pre_roll.push_back(normalized[offset + i]);
        while (pre_roll.size() > kPreRollSamples) pre_roll.pop_front();
        if (confirmed_voice) {
          if (!Prepare(error)) {
            state("FAULT");
            return false;
          }
          if (!impl_->BeginSession(&control, &input, &results, &ready, error, &result_reader,
                                   &final_text, &result_ok, &final_count)) {
            state("FAULT");
            return false;
          }
          resampler = std::make_unique<audio::StreamResampler>();
          if (resampler->Reset({48000, 16000, 7600.0f, 6}) != audio::AudioStatus::kOk) {
            *error = "RESAMPLER_INIT_FAILED";
            finish_session(true);
            state("FAULT");
            return false;
          }
          active = true;
          utterance_samples = pre_roll.size();
          const auto window_start_sample = captured_samples - kWindowSamples + offset;
          const auto start_sample = window_start_sample >= pre_roll.size()
              ? window_start_sample - pre_roll.size() : 0;
          std::fprintf(stderr,
                       "REPEAT_VAD_START sample=%llu pre_roll=%zu sensitivity=%u threshold_rms=%.8f\n",
                       static_cast<unsigned long long>(start_sample), pre_roll.size(), level, threshold);
          state("RECORDING");
          std::vector<float> history(pre_roll.begin(), pre_roll.end());
          std::vector<float> resampled;
          if (!input_writer.Start(input)) {
            *error = "ASR_STREAM_WRITER_START_FAILED";
            finish_session(true);
            state("FAULT");
            return false;
          }
          input = -1;
          if (resampler->Push(history.data(), history.size(), &resampled) != audio::AudioStatus::kOk ||
              !input_writer.Append(resampled)) {
            *error = "ASR_STREAM_WRITE_FAILED";
            finish_session(true);
            state("FAULT");
            return false;
          }
          last_voiced_ns = bin_end_ns;
          pre_roll.clear();
          continue;
        }
        continue;
      }
      if (active) {
        std::vector<float> resampled;
        if (resampler->Push(normalized.data() + offset, amount, &resampled) != audio::AudioStatus::kOk ||
            !input_writer.Append(resampled)) {
          *error = "ASR_STREAM_WRITE_FAILED";
          finish_session(true);
          state("FAULT");
          return false;
        }
        utterance_samples += amount;
        if (confirmed_voice) {
          last_voiced_ns = bin_end_ns;
          quiet_samples = 0;
        } else {
          quiet_samples += amount;
        }
        if (!voiced && bin_end_ns >= last_voiced_ns &&
            bin_end_ns - last_voiced_ns >= kQuietNs) {
          ended_by_wall_silence = true;
          decision_ns = bin_end_ns;
          break;
        }
        if (utterance_samples >= kMaximumUtteranceSamples) {
          decision_ns = bin_end_ns;
          break;
        }
      }
    }
    if (active) {
      if (utterance_samples >= kMaximumUtteranceSamples || ended_by_wall_silence) {
        state("TRANSCRIBING");
        std::fprintf(stderr,
                     "REPEAT_VAD_END captured_samples=%llu utterance_samples=%llu quiet_samples=%llu quiet_wall_ns=%llu windows=%u natural_eof=%u window_service_ns=%llu inter_window_gap_ns=%llu max_inter_window_gap_ns=%llu reason=%s\n",
                     static_cast<unsigned long long>(captured_samples),
                     static_cast<unsigned long long>(utterance_samples),
                     static_cast<unsigned long long>(quiet_samples),
                     static_cast<unsigned long long>(decision_ns - last_voiced_ns), window_count,
                     natural_eof_count,
                     static_cast<unsigned long long>(total_window_time_ns),
                     static_cast<unsigned long long>(total_gap_ns),
                     static_cast<unsigned long long>(maximum_gap_ns),
                     ended_by_wall_silence ? "three_seconds_wall_quiet" : "utterance_limit");
        std::vector<float> tail;
        const bool flush_ok = resampler->Finish(&tail) == audio::AudioStatus::kOk;
        const bool tail_sent = flush_ok && input_writer.Append(tail);
        const bool ended = finish_session(!tail_sent);
        if (!flush_ok || !tail_sent || !ended || final_count != 1) {
          *error = "ASR_FINAL_FAILED";
          state("FAULT");
          return false;
        }
        *transcript = final_text;
        if (transcript->empty()) state("LISTENING");
        return true;
      }
    }
    if (!active) state("LISTENING");
    else state("RECORDING");
  }

  if (active && !finish_session(true)) {
    *error = "ASR_CANCEL_FAILED";
    state("FAULT");
    return false;
  }
  state("LISTENING");
  return true;
}

}  // namespace asr::voice
