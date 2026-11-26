// Linux bring-up adapter for the one-shot microphone SG probe.
#include "pcm_normalizer.h"
#include "stream_resampler.h"

#include <array>
#include <cerrno>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include <thread>

#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

namespace {
constexpr unsigned kFrames = 4096;
constexpr unsigned kLivePeriods = 224;
constexpr unsigned kShortPeriods = 2;
constexpr unsigned kMaxReplayPeriods = 2048;

std::uint64_t MonotonicNs() {
  timespec ts{};
  if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) std::abort();
  return static_cast<std::uint64_t>(ts.tv_sec) * 1000000000 + ts.tv_nsec;
}

bool Transfer(int fd, void* buffer, size_t bytes, bool writing) {
  auto* cursor = static_cast<unsigned char*>(buffer);
  while (bytes != 0) {
    const ssize_t n = writing ? write(fd, cursor, bytes) : read(fd, cursor, bytes);
    if (n < 0 && errno == EINTR) continue;
    if (n <= 0) return false;
    cursor += n;
    bytes -= n;
  }
  return true;
}

bool WaitUntil(std::uint64_t deadline) {
  timespec when{};
  when.tv_sec = static_cast<time_t>(deadline / 1000000000);
  when.tv_nsec = static_cast<long>(deadline % 1000000000);
  int error;
  do { error = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &when, nullptr); }
  while (error == EINTR);
  return error == 0;
}

bool FeedAudio(int pipe, const char* raw_path, unsigned periods, bool replay) {
  asr::audio::StreamResampler resample;
  using asr::audio::AudioStatus;
  using asr::audio::PcmNormalizeStatus;
  if (resample.Reset({48000, 16000, 7600.0f, 6}) != AudioStatus::kOk)
    return false;
  const int raw = replay ? -1 : open(raw_path, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
  if (!replay && raw < 0) return false;
  const int mic = open(replay ? raw_path : "/dev/asr-mic-live", O_RDONLY | O_CLOEXEC);
  if (mic < 0) {
    if (raw >= 0) close(raw);
    return false;
  }
  if (replay) {
    struct stat file{};
    if (fstat(mic, &file) != 0 || !S_ISREG(file.st_mode) ||
        file.st_size != static_cast<off_t>(periods * kFrames * 4)) {
      close(mic);
      return false;
    }
  }
  std::array<std::uint8_t, 4 * kFrames> pcm{};
  std::array<float, kFrames> wave{};
  std::vector<float> output;
  std::uint64_t total = 0;
  bool ok = true;
  const bool profile = std::getenv("ASR_PROFILE_STREAM") != nullptr;
  const std::uint64_t replay_start = replay ? MonotonicNs() : 0;
  constexpr std::uint64_t kAudioRate = 48000;
  constexpr std::uint64_t kNsPerSecond = 1000000000;
  if (replay) {
    std::fprintf(stderr, "MIC_REPLAY start_ns=%" PRIu64 " nominal_close_ns=%" PRIu64 " periods=%u\n",
                 replay_start, replay_start + kFrames * kNsPerSecond * periods / kAudioRate, periods);
  }
  for (unsigned i = 0; i < periods; ++i) {
    const auto read_start = profile ? MonotonicNs() : 0;
    if ((replay && !WaitUntil(replay_start + kFrames * kNsPerSecond * (i + 1) / kAudioRate)) ||
        !Transfer(mic, pcm.data(), pcm.size(), false)) {
      ok = false;
      break;
    }
    const auto frontend_start = profile ? MonotonicNs() : 0;
    if (asr::audio::NormalizePcm32Le(pcm.data(), pcm.size(), 24, wave.data(), wave.size()) !=
            PcmNormalizeStatus::kOk ||
        (raw >= 0 && !Transfer(raw, pcm.data(), pcm.size(), true)) ||
        resample.Push(wave.data(), wave.size(), &output) != AudioStatus::kOk) {
      ok = false;
      break;
    }
    const auto pipe_start = profile ? MonotonicNs() : 0;
    if (!Transfer(pipe, output.data(), output.size() * sizeof(float), true)) {
      ok = false;
      break;
    }
    const auto written = MonotonicNs();
    if (profile) {
      std::fprintf(stderr, "MIC_PROFILE seq=%u read_start_ns=%" PRIu64 " frontend_start_ns=%" PRIu64
                   " pipe_start_ns=%" PRIu64 " pipe_done_ns=%" PRIu64 "\n",
                   i, read_start, frontend_start, pipe_start, written);
    }
    total += output.size();
    std::fprintf(stderr, "MIC_INGEST t_ns=%" PRIu64 " epoch=1 seq=%u input_frames=%u output_frames=%zu total_output_frames=%" PRIu64 "\n",
                 written, i, kFrames, output.size(), total);
  }
  if (ok) {
    ssize_t eof;
    do { eof = read(mic, pcm.data(), 1); } while (eof < 0 && errno == EINTR);
    ok = eof == 0 && resample.Finish(&output) == AudioStatus::kOk &&
         Transfer(pipe, output.data(), output.size() * sizeof(float), true);
    if (ok) std::fprintf(stderr, "MIC_EOF t_ns=%" PRIu64 " flush_frames=%zu total_output_frames=%" PRIu64 "\n",
                         MonotonicNs(), output.size(), total + output.size());
  }
  const int raw_status = raw >= 0 ? close(raw) : 0;
  const int mic_status = close(mic);
  return ok && raw_status == 0 && mic_status == 0;
}

bool ObserveResults(int fd) {
  FILE* stream = fdopen(fd, "r");
  if (!stream) {
    close(fd);
    return false;
  }
  char* line = nullptr;
  size_t capacity = 0;
  bool ok = true;
  ssize_t length;
  while ((length = getline(&line, &capacity, stream)) >= 0) {
    const auto observed = MonotonicNs();
    if (length < 3 || line[0] != '{' || line[length - 1] != '\n') {
      ok = false;
      continue;
    }
    if (std::printf("{\"observed_ns\":%" PRIu64 ",%s", observed, line + 1) < 0 ||
        std::fflush(stdout) != 0) ok = false;
  }
  ok = ok && !ferror(stream);
  std::free(line);
  std::fclose(stream);
  return ok;
}
}  // namespace

int main(int argc, char** argv) {
  if ((argc < 6 || argc > 8) || (std::strcmp(argv[5], "live") && std::strcmp(argv[5], "short") &&
                    std::strcmp(argv[5], "replay"))) {
    std::fputs("Usage: mic-live-stream ASR_EXEC MODEL TOKENS PCM_PATH live|short|replay [CPU_ONLY|HYBRID [REPLAY_PERIODS]]\n", stderr);
    return 2;
  }
  const char* mode = argc >= 7 ? argv[6] : "CPU_ONLY";
  if (std::strcmp(mode, "CPU_ONLY") && std::strcmp(mode, "HYBRID")) return 2;
  const bool replay = !std::strcmp(argv[5], "replay");
  unsigned periods = !std::strcmp(argv[5], "short") ? kShortPeriods : kLivePeriods;
  if (argc == 8) {
    const char* value = argv[7];
    if (!replay || !*value || value[std::strspn(value, "0123456789")] != '\0') return 2;
    errno = 0;
    const unsigned long parsed = std::strtoul(value, nullptr, 10);
    if (errno == ERANGE || parsed == 0 || parsed > kMaxReplayPeriods) return 2;
    periods = static_cast<unsigned>(parsed);
  }
  int input[2], results[2], ready[2];
  if (pipe2(input, O_CLOEXEC) || pipe2(results, O_CLOEXEC) || pipe2(ready, O_CLOEXEC)) {
    std::perror("mic pipe");
    return 1;
  }
  const pid_t child = fork();
  if (child < 0) {
    std::perror("mic fork");
    return 1;
  }
  if (child == 0) {
    if (dup2(input[0], STDIN_FILENO) < 0 || dup2(results[1], STDOUT_FILENO) < 0 ||
        dup2(ready[1], 3) < 0 || setenv("ASR_MIC_READY_FD3", "1", 1) != 0) _exit(126);
    if (const char* log_path = std::getenv("ASR_MIC_RECOGNIZER_LOG")) {
      const int log = open(log_path, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
      if (log < 0 || dup2(log, STDERR_FILENO) < 0) {
        std::perror("mic recognizer log");
        _exit(126);
      }
      close(log);
    }
    execl(argv[1], argv[1], mode, argv[2], argv[3], "-", nullptr);
    _exit(127);
  }
  close(input[0]);
  close(results[1]);
  close(ready[1]);
  signal(SIGPIPE, SIG_IGN);
  bool observed = false;
  std::thread observer([&] { observed = ObserveResults(results[0]); });
  pollfd notify{ready[0], POLLIN, 0};
  char marker = '\0';
  const bool ready_ok = poll(&notify, 1, 90000) == 1 &&
                        read(ready[0], &marker, 1) == 1 && marker == 'R';
  close(ready[0]);
  const bool captured = ready_ok && FeedAudio(input[1], argv[4], periods, replay);
  if (!captured) kill(child, SIGTERM);
  close(input[1]);
  int status = 0;
  pid_t waited;
  do { waited = waitpid(child, &status, 0); } while (waited < 0 && errno == EINTR);
  observer.join();
  if (captured && observed && waited == child && WIFEXITED(status) && WEXITSTATUS(status) == 0)
    return 0;
  std::fprintf(stderr, "MIC_FAIL t_ns=%" PRIu64 " ready=%u captured=%u observed=%u child_status=%d\n",
               MonotonicNs(), ready_ok, captured, observed, status);
  return 1;
}
