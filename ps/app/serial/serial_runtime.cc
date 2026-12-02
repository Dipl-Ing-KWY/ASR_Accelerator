#include "serial_runtime.h"

#include "serial_transport.h"

#include <nlohmann/json.hpp>

#include <fcntl.h>
#include <sys/wait.h>
#include <unistd.h>

#include <array>
#include <cerrno>
#include <filesystem>
#include <fstream>
#include <limits>
#include <string_view>
#include <utility>

namespace asr::serial {
namespace {
using Json = nlohmann::json;
constexpr std::size_t kConfigBytes = 64 * 1024;

bool IsAbsoluteFile(const std::string& path) {
  return !path.empty() && path.front() == '/' && path.find('\0') == std::string::npos;
}

bool ValidConfig(const Json& json, FiniteRuntimeConfig* result) {
  if (!json.is_object() || json.size() != 8) return false;
  const auto schema = json.find("schema");
  const auto profile = json.find("profile");
  const auto helper = json.find("helper_path");
  const auto args = json.find("helper_args");
  const auto diagnostics = json.find("diagnostics_path");
  const auto samples = json.find("selected_window_samples");
  const auto rate = json.find("sample_rate_hz");
  const auto policy = json.find("stop_policy");
  if (schema == json.end() || *schema != "serial-real-runtime-v1" ||
      profile == json.end() || *profile != "navigator_mic_finite" ||
      helper == json.end() || !helper->is_string() ||
      args == json.end() || !args->is_array() ||
      diagnostics == json.end() || !diagnostics->is_string() ||
      samples == json.end() || !samples->is_number_unsigned() ||
      rate == json.end() || !rate->is_number_unsigned() ||
      policy == json.end() || *policy != "finish_finite_window") return false;

  result->profile = profile->get<std::string>();
  result->helper_path = helper->get<std::string>();
  result->diagnostics_path = diagnostics->get<std::string>();
  const auto window = samples->get<std::uint64_t>();
  const auto sample_rate = rate->get<std::uint64_t>();
  result->stop_policy = policy->get<std::string>();
  if (!IsAbsoluteFile(result->helper_path) ||
      !IsAbsoluteFile(result->diagnostics_path) ||
      window == 0 || sample_rate != 16000 || window > 24u * 60u * 60u * 16000u) return false;
  result->selected_window_samples = static_cast<std::uint32_t>(window);
  result->sample_rate_hz = static_cast<std::uint32_t>(sample_rate);

  std::size_t total_arg_bytes = result->helper_path.size() + 1;
  for (const auto& arg : *args) {
    if (!arg.is_string()) return false;
    const auto value = arg.get<std::string>();
    if (value.find('\0') != std::string::npos || value.size() > 4096) return false;
    total_arg_bytes += value.size() + 1;
    if (total_arg_bytes > 32 * 1024) return false;
    result->helper_args.push_back(value);
  }
  return true;
}

void Close(int* fd) {
  if (*fd >= 0) {
    close(*fd);
    *fd = -1;
  }
}
}  // namespace

std::optional<FiniteRuntimeConfig> FiniteRuntimeConfig::Load(const std::string& path) {
  std::error_code error;
  const auto resolved = std::filesystem::canonical(path, error);
  if (error || !resolved.is_absolute()) return std::nullopt;
  std::ifstream input(resolved, std::ios::binary);
  if (!input) return std::nullopt;
  std::string contents(kConfigBytes + 1, '\0');
  input.read(contents.data(), static_cast<std::streamsize>(contents.size()));
  if (input.gcount() > static_cast<std::streamsize>(kConfigBytes)) return std::nullopt;
  contents.resize(static_cast<std::size_t>(input.gcount()));
  try {
    const auto parsed = Json::parse(contents);
    FiniteRuntimeConfig config;
    if (!ValidConfig(parsed, &config)) return std::nullopt;
    return config;
  } catch (const Json::exception&) {
    return std::nullopt;
  }
}

FiniteChild::~FiniteChild() { Close(&stdout_fd_); }

bool FiniteChild::Start(const FiniteRuntimeConfig& config) {
  if (pid_ > 0 || stdout_fd_ >= 0) return false;
  int pipe_fd[2] = {-1, -1};
  if (pipe2(pipe_fd, O_CLOEXEC) != 0) return false;
  const int flags = fcntl(pipe_fd[0], F_GETFL, 0);
  if (flags < 0 || fcntl(pipe_fd[0], F_SETFL, flags | O_NONBLOCK) != 0) {
    close(pipe_fd[0]);
    close(pipe_fd[1]);
    return false;
  }
  const int diagnostics_fd = open(config.diagnostics_path.c_str(),
                                  O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC | O_NOFOLLOW,
                                  0600);
  if (diagnostics_fd < 0) {
    close(pipe_fd[0]);
    close(pipe_fd[1]);
    return false;
  }

  std::vector<char*> argv;
  argv.reserve(config.helper_args.size() + 2);
  argv.push_back(const_cast<char*>(config.helper_path.c_str()));
  for (const auto& arg : config.helper_args) argv.push_back(const_cast<char*>(arg.c_str()));
  argv.push_back(nullptr);

  const pid_t child = fork();
  if (child < 0) {
    close(diagnostics_fd);
    close(pipe_fd[0]);
    close(pipe_fd[1]);
    return false;
  }
  if (child == 0) {
    close(pipe_fd[0]);
    if (dup2(pipe_fd[1], STDOUT_FILENO) < 0 ||
        dup2(diagnostics_fd, STDERR_FILENO) < 0) _exit(126);
    close(pipe_fd[1]);
    close(diagnostics_fd);
    execv(config.helper_path.c_str(), argv.data());
    _exit(errno == ENOENT ? 127 : 126);
  }
  close(diagnostics_fd);
  close(pipe_fd[1]);
  pid_ = child;
  stdout_fd_ = pipe_fd[0];
  pending_.clear();
  discarding_ = false;
  eof_ = false;
  exit_seen_ = false;
  exit_status_ = -1;
  return true;
}

std::vector<ChildLine> FiniteChild::ReadAvailable() {
  std::vector<ChildLine> result;
  if (stdout_fd_ < 0 || eof_) return result;
  std::array<char, 4096> buffer{};
  for (unsigned attempt = 0; attempt < 8; ++attempt) {
    const ssize_t count = read(stdout_fd_, buffer.data(), buffer.size());
    if (count > 0) {
      std::string_view input(buffer.data(), static_cast<std::size_t>(count));
      while (!input.empty()) {
        const auto newline = input.find('\n');
        const auto piece = input.substr(0, newline);
        if (!discarding_) {
          if (pending_.size() + piece.size() + 1 > kFrameBytes) {
            pending_.clear();
            discarding_ = true;
          } else {
            pending_.append(piece);
          }
        }
        if (newline == std::string_view::npos) break;
        if (!pending_.empty() && pending_.back() == '\r') pending_.pop_back();
        result.push_back({std::move(pending_), discarding_});
        pending_.clear();
        discarding_ = false;
        input.remove_prefix(newline + 1);
      }
      continue;
    }
    if (count == 0) {
      eof_ = true;
      Close(&stdout_fd_);
      if (!pending_.empty() || discarding_) {
        result.push_back({std::move(pending_), true});
        pending_.clear();
        discarding_ = false;
      }
    } else if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
      eof_ = true;
      Close(&stdout_fd_);
      result.push_back({{}, true});
    }
    break;
  }
  return result;
}

bool FiniteChild::PollExit(int* exit_status) {
  if (exit_seen_) {
    *exit_status = exit_status_;
    return true;
  }
  if (pid_ <= 0) {
    *exit_status = -1;
    return false;
  }
  int status = 0;
  const pid_t result = waitpid(pid_, &status, WNOHANG);
  if (result == 0 || (result < 0 && errno == EINTR)) return false;
  if (result < 0) {
    exit_status_ = -1;
  } else if (WIFEXITED(status)) {
    exit_status_ = WEXITSTATUS(status);
  } else {
    exit_status_ = -1;
  }
  pid_ = -1;
  exit_seen_ = true;
  *exit_status = exit_status_;
  return true;
}

}  // namespace asr::serial
