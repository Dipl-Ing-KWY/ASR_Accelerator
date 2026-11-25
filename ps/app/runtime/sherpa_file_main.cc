#include "audio_types.h"
#include "host_projection_backend.h"
#include "inference_worker.h"
#include "sherpa_adapter.h"
#include "wave_queue.h"

#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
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
  std::unique_ptr<asr::runtime::InferenceBackend> backend =
      asr::runtime::make_sherpa_backend(model, tokens, projection_backend);
  asr::audio::WaveQueue queue(4, kBlockSamples, 4 * kBlockSamples);
  asr::runtime::InferenceWorker worker(queue, *backend, 4);
  if (!IsOk(worker.Start(1, 1, kSampleRate))) {
    std::cerr << (from_stdin ? "stdin: inference worker start failed\n" : "");
    return false;
  }

  std::array<unsigned char, kReadBytes + 3> bytes{};
  std::size_t residual = 0;
  std::uint64_t total_samples = 0;
  bool have_final = false;
  bool interrupted = false;
  bool eof = false;
  while (!eof) {
    std::size_t got = 0;
    if (!input.Read(bytes.data() + residual, kReadBytes, &got, &eof)) {
      std::cerr << (from_stdin ? "stdin: read error\n" : "wave input read failed\n");
      return false;
    }
    const std::size_t available = residual + got;
    const std::size_t complete_bytes = available - available % 4;
    const std::size_t sample_count = complete_bytes / 4;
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
  if (mode != "CPU_ONLY" && mode != "OFFLINE_FIXED") {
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
