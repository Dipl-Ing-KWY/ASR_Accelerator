#include "audio_types.h"
#include "host_projection_backend.h"
#include "inference_worker.h"
#include "sherpa_adapter.h"
#include "wave_queue.h"

#ifdef ASR_LINUX_PROJECTION_EXEC
#include "linux_projection_backend.h"
#endif

#include <array>
#include <chrono>
#include <cmath>
#include <cinttypes>
#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <fstream>
#include <iostream>
#include <limits>
#include <memory>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#else
#include <cerrno>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#endif

namespace {

const std::size_t kBlockSamples = 4096;
const std::size_t kReadBytes = 16 * 1024;
const std::uint32_t kSampleRate = 16000;
static_assert(sizeof(float) == 4, "f32le input requires 32-bit float");
static_assert(std::numeric_limits<float>::is_iec559,
              "f32le input requires IEEE-754 binary32");

bool IsOk(asr::audio::AudioStatus status) {
  return status == asr::audio::AudioStatus::kOk;
}

#ifdef ASR_LINUX_PROJECTION_EXEC
bool MatchesSha256(const std::string& path, const char* expected) {
  int output[2];
  if (pipe(output) != 0) return false;
  const pid_t child = fork();
  if (child == 0) {
    close(output[0]);
    if (dup2(output[1], STDOUT_FILENO) < 0) _exit(126);
    close(output[1]);
    execl("/usr/bin/sha256sum", "sha256sum", "--", path.c_str(), nullptr);
    _exit(127);
  }
  close(output[1]);
  std::array<char, 65> prefix{};
  size_t bytes = 0;
  while (child > 0 && bytes < prefix.size()) {
    const ssize_t count = read(output[0], prefix.data() + bytes, prefix.size() - bytes);
    if (count < 0 && errno == EINTR) continue;
    if (count <= 0) break;
    bytes += static_cast<size_t>(count);
  }
  close(output[0]);
  if (child < 0) return false;
  pid_t waited;
  int status = 0;
  do { waited = waitpid(child, &status, 0); } while (waited < 0 && errno == EINTR);
  return waited == child && WIFEXITED(status) && WEXITSTATUS(status) == 0 &&
      bytes == prefix.size() && prefix[64] == ' ' &&
      std::memcmp(prefix.data(), expected, 64) == 0;
}
#endif

#ifndef _WIN32
std::uint64_t ClockNs(clockid_t id) {
  timespec now{};
  if (clock_gettime(id, &now) != 0) return 0;
  return static_cast<std::uint64_t>(now.tv_sec) * 1000000000 + now.tv_nsec;
}

class RuntimeProfile {
 public:
  explicit RuntimeProfile(const char* operation)
      : operation_(operation), enabled_(std::getenv("ASR_PROFILE_STREAM") != nullptr) {
    if (!enabled_) return;
    start_ = ClockNs(CLOCK_MONOTONIC);
    cpu_ = ClockNs(CLOCK_THREAD_CPUTIME_ID);
  }

  void End(std::uint64_t samples = 0) const {
    if (!enabled_) return;
    const auto end = ClockNs(CLOCK_MONOTONIC);
    const auto cpu = ClockNs(CLOCK_THREAD_CPUTIME_ID);
    std::fprintf(stderr, "ASR_PROFILE stage=%s start_ns=%" PRIu64 " end_ns=%" PRIu64
                         " cpu_ns=%" PRIu64 " samples=%" PRIu64 "\n",
                 operation_, start_, end, cpu - cpu_, samples);
  }

 private:
  const char* operation_;
  const bool enabled_;
  std::uint64_t start_ = 0;
  std::uint64_t cpu_ = 0;
};

class ProfiledBackend final : public asr::runtime::InferenceBackend {
 public:
  explicit ProfiledBackend(asr::runtime::InferenceBackend& backend) : backend_(backend) {}
  bool Create() override { return Measure("create", [&] { return backend_.Create(); }); }
  bool Feed(const float* samples, std::size_t count, std::uint32_t rate) override {
    return Measure("feed", [&] { return backend_.Feed(samples, count, rate); }, count);
  }
  bool Ready(bool* ready) override { return backend_.Ready(ready); }
  bool Decode() override { return Measure("decode", [&] { return backend_.Decode(); }); }
  bool DecodeRun(const std::shared_ptr<asr::fixed::RunContext>& run) override {
    return Measure("decode", [&] { return backend_.DecodeRun(run); });
  }
  bool Finish() override { return Measure("finish", [&] { return backend_.Finish(); }); }
  bool Text(std::string* text) override { return backend_.Text(text); }
  void Destroy() noexcept override { backend_.Destroy(); }

 private:
  template <typename Function>
  bool Measure(const char* operation, Function call, std::uint64_t samples = 0) {
    const RuntimeProfile profile(operation);
    const bool ok = call();
    profile.End(samples);
    return ok;
  }
  asr::runtime::InferenceBackend& backend_;
};
#endif

class InputReader {
 public:
  explicit InputReader(bool from_stdin, const std::string& path)
      : from_stdin_(from_stdin) {
    if (!from_stdin_) input_.open(path.c_str(), std::ios::binary);
  }

  bool Open() {
    if (!from_stdin_) return static_cast<bool>(input_);
#ifdef _WIN32
    if (_setmode(_fileno(stdin), _O_BINARY) == -1) return false;
#endif
    return true;
  }

  bool Read(unsigned char* data, std::size_t capacity,
            std::size_t* count, bool* eof) {
    if (from_stdin_) {
#ifdef _WIN32
      const int n = _read(_fileno(stdin), data, static_cast<unsigned int>(capacity));
      if (n < 0) return false;
      *count = static_cast<std::size_t>(n);
#else
      ssize_t n;
      do {
        n = ::read(STDIN_FILENO, data, capacity);
      } while (n < 0 && errno == EINTR);
      if (n < 0) return false;
      *count = static_cast<std::size_t>(n);
#endif
      *eof = *count == 0;
      return true;
    }
    input_.read(reinterpret_cast<char*>(data), static_cast<std::streamsize>(capacity));
    const std::streamsize n = input_.gcount();
    if (n < 0 || input_.bad()) return false;
    *count = static_cast<std::size_t>(n);
    *eof = input_.eof();
    return input_ || *eof;
  }

 private:
  bool from_stdin_;
  std::ifstream input_;
};

bool EmitStreamResult(const asr::runtime::InferenceResult& result,
                      const std::chrono::steady_clock::time_point& started) {
  const char* type = nullptr;
  if (result.kind == asr::runtime::InferenceResultKind::kPartial) type = "partial";
  else if (result.kind == asr::runtime::InferenceResultKind::kFinal) type = "final";
  else if (result.kind == asr::runtime::InferenceResultKind::kInterrupted) type = "interrupted";
  else return true;
  const auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(
      std::chrono::steady_clock::now() - started).count();
  nlohmann::ordered_json line;
  line["type"] = type;
  line["epoch"] = result.epoch;
  line["generation"] = result.generation;
  line["chunk"] = result.chunk;
  line["samples"] = result.samples;
  if (result.samples == 0) line["last_sample_index"] = nullptr;
  else line["last_sample_index"] = result.samples - 1;
  line["monotonic_us"] = elapsed;
  line["text"] = result.text;
  std::cout << line.dump(-1, ' ', false, nlohmann::json::error_handler_t::replace) << '\n';
  std::cout.flush();
  return static_cast<bool>(std::cout);
}

bool DrainResults(asr::runtime::InferenceWorker* worker, bool stream_output,
                  const std::chrono::steady_clock::time_point& started,
                  std::string* final_text, std::uint64_t* decode_calls,
                  bool* have_final, bool* interrupted) {
  asr::runtime::InferenceResult result;
  for (;;) {
    const auto status = worker->TryPopResult(&result);
    if (status == asr::audio::AudioStatus::kEmpty) return true;
    if (!IsOk(status)) return false;
    if (result.kind == asr::runtime::InferenceResultKind::kFinal) {
      if (have_final != nullptr) *have_final = true;
      if (final_text != nullptr) *final_text = result.text;
      if (decode_calls != nullptr) *decode_calls = result.chunk;
    } else if (result.kind == asr::runtime::InferenceResultKind::kInterrupted) {
      if (interrupted != nullptr) *interrupted = true;
    }
    if (stream_output) {
      if (!EmitStreamResult(result, started)) return false;
    } else if (result.kind == asr::runtime::InferenceResultKind::kInterrupted) {
      return false;
    }
  }
}

bool Run(const std::string& mode, const std::string& model,
         const std::string& tokens, const std::string& input_path,
         bool from_stdin, std::string* transcript,
         std::uint64_t* decode_calls) {
  const bool stream_output = from_stdin;
  const auto started = std::chrono::steady_clock::now();
  InputReader input(from_stdin, input_path);
  if (!input.Open()) {
    std::cerr << (from_stdin ? "stdin: cannot set binary mode\n" : "wave input open failed\n");
    return false;
  }

  std::shared_ptr<asr::fixed::Backend> projection_backend;
  if (mode == "OFFLINE_FIXED")
    projection_backend = asr::hal::make_host_projection_backend();
#ifdef ASR_LINUX_PROJECTION_EXEC
  if (mode == "HYBRID") {
    const bool dual_model = MatchesSha256(model, "82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6");
#ifdef ASR_POINTWISE_CONV1
#include "pointwise_conv1_models.inc"
    const bool accepted_model = dual_model || MatchesSha256(model, kConvCpuModelSha) ||
        MatchesSha256(model, kConvPlModelSha);
#else
    const bool accepted_model = dual_model;
#endif
    if (!accepted_model ||
        !MatchesSha256(tokens, "6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd")) {
      std::cerr << "HYBRID model or tokens identity mismatch\n";
      return false;
    }
    projection_backend = asr::hal::make_linux_projection_backend();
    if (!projection_backend) return false;
  }
#endif
  std::unique_ptr<asr::runtime::InferenceBackend> backend =
      asr::runtime::make_sherpa_backend(model, tokens, projection_backend);
  asr::audio::WaveQueue queue(4, kBlockSamples, 4 * kBlockSamples);
#ifndef _WIN32
  ProfiledBackend profiled(*backend);
  auto& worker_backend = std::getenv("ASR_PROFILE_STREAM") ?
      static_cast<asr::runtime::InferenceBackend&>(profiled) : *backend;
  asr::runtime::InferenceWorker worker(queue, worker_backend, 4);
#else
  asr::runtime::InferenceWorker worker(queue, *backend, 4);
#endif
  if (!IsOk(worker.Start(1, 1, kSampleRate))) {
    std::cerr << (from_stdin ? "stdin: inference worker start failed\n" : "");
    return false;
  }
#ifndef _WIN32
  if (stream_output && (mode == "CPU_ONLY" || mode == "HYBRID") && std::getenv("ASR_MIC_READY_FD3")) {
    if (write(3, "R", 1) != 1) return false;
    close(3);
  }
#endif

  std::array<unsigned char, kReadBytes + 3> bytes{};
  std::size_t residual = 0;
  std::uint64_t total_samples = 0;
  bool have_final = false;
  bool interrupted = false;
  bool eof = false;
  while (!eof) {
    std::size_t got = 0;
#ifndef _WIN32
    const RuntimeProfile read_profile("read_stdin");
#endif
    if (!input.Read(bytes.data() + residual, kReadBytes, &got, &eof)) {
      std::cerr << (from_stdin ? "stdin: read error\n" : "wave input read failed\n");
      return false;
    }
    const std::size_t available = residual + got;
    const std::size_t complete_bytes = available - available % 4;
    const std::size_t sample_count = complete_bytes / 4;
#ifndef _WIN32
    read_profile.End(sample_count);
#endif
    if (sample_count > (std::numeric_limits<std::uint64_t>::max)() - total_samples) {
      std::cerr << (from_stdin ? "stdin: sample count overflow\n" : "wave input sample count overflow\n");
      return false;
    }
    if (sample_count != 0) {
      std::vector<float> samples(sample_count);
      for (std::size_t i = 0; i < sample_count; ++i) {
        const std::uint32_t bits = static_cast<std::uint32_t>(bytes[4 * i]) |
            (static_cast<std::uint32_t>(bytes[4 * i + 1]) << 8) |
            (static_cast<std::uint32_t>(bytes[4 * i + 2]) << 16) |
            (static_cast<std::uint32_t>(bytes[4 * i + 3]) << 24);
        std::memcpy(&samples[i], &bits, sizeof(float));
        if (!std::isfinite(samples[i])) {
          std::cerr << (from_stdin ? "stdin: non-finite sample at index " : "wave input non-finite sample at index ")
                    << (total_samples + i) << '\n';
          return false;
        }
      }
      asr::audio::WaveBlock block;
      block.epoch = 1;
      block.first_model_sample_index = total_samples;
      block.sample_rate_hz = kSampleRate;
      block.samples = samples;
      if (!IsOk(queue.TryPushData(block))) {
        std::cerr << "inference worker DATA publish failed\n";
        return false;
      }
      const auto step_status = worker.Step();
      total_samples += static_cast<std::uint64_t>(sample_count);
      if (!DrainResults(&worker, stream_output, started, transcript, decode_calls,
                        &have_final, &interrupted)) {
        std::cerr << (stream_output ? "stdout: write error\n" : "inference result read failed\n");
        return false;
      }
      if (!IsOk(step_status)) {
        std::cerr << "inference worker DATA step failed\n";
        return false;
      }
      if (interrupted) {
        std::cerr << "inference worker interrupted\n";
        return false;
      }
    }
    residual = available - complete_bytes;
    for (std::size_t i = 0; i < residual; ++i) bytes[i] = bytes[complete_bytes + i];
    if (eof && residual != 0) {
      std::cerr << (from_stdin ? "stdin: trailing bytes do not form a complete sample\n"
                               : "wave input byte count is not a multiple of four\n");
      return false;
    }
  }

  asr::audio::EndOfInput end;
  end.epoch = 1;
  end.total_source_samples = total_samples;
  end.total_output_samples = total_samples;
  if (!IsOk(queue.PublishEof(end))) {
    std::cerr << "inference worker EOF publish failed\n";
    return false;
  }
  const auto eof_status = worker.Step();
  if (!DrainResults(&worker, stream_output, started, transcript, decode_calls,
                    &have_final, &interrupted)) {
    std::cerr << (stream_output ? "stdout: write error\n" : "inference result read failed\n");
    return false;
  }
  if (!IsOk(eof_status)) {
    std::cerr << (stream_output ? "stdin: inference worker EOF failed\n"
                                : "inference worker EOF failed\n");
    return false;
  }
  if (interrupted || !have_final) {
    std::cerr << (interrupted ? "inference worker interrupted\n"
                              : "inference worker did not publish final\n");
    return false;
  }
  return true;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 5) {
    std::cerr << "usage: asr-sherpa-file MODE MODEL TOKENS WAVE.f32le|-\n";
    return 2;
  }
  const std::string mode(argv[1]);
  if (mode != "CPU_ONLY" && mode != "OFFLINE_FIXED"
#ifdef ASR_LINUX_PROJECTION_EXEC
      && mode != "HYBRID"
#endif
  ) {
    std::cerr << "unsupported mode\n";
    return 2;
  }
  const bool from_stdin = std::string(argv[4]) == "-";
  std::string transcript;
  std::uint64_t decode_calls = 0;
  try {
    if (!Run(mode, argv[2], argv[3], argv[4], from_stdin,
             &transcript, &decode_calls)) {
      if (!from_stdin) std::cerr << "sherpa file inference failed\n";
      return 1;
    }
  } catch (const std::exception& error) {
    std::cerr << (from_stdin ? "stdin inference failed: " : "sherpa file inference failed: ")
              << error.what() << '\n';
    return 1;
  } catch (...) {
    std::cerr << (from_stdin ? "stdin inference failed\n" : "sherpa file inference failed\n");
    return 1;
  }
  if (from_stdin) return 0;
  std::cout << "transcript=" << transcript << "\n";
  std::cout << "decode_calls=" << decode_calls << "\n";
  std::cout << "PASS sherpa file\n";
  return 0;
}
