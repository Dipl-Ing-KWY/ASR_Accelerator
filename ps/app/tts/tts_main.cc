#include "tts_engine.h"

#include <array>
#include <atomic>
#include <charconv>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <string>

#include <nlohmann/json.hpp>
#include <sherpa-onnx/c-api/c-api.h>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

namespace {

using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
using namespace asr::tts;
namespace fs = std::filesystem;

enum class Publication { kOpen, kClaimed, kCancelled };
std::atomic<Publication> publication{Publication::kOpen};
static_assert(std::atomic<Publication>::is_always_lock_free);

void Interrupt(int) { publication.store(Publication::kCancelled); }
bool Cancelled(void* = nullptr) noexcept { return publication.load() == Publication::kCancelled; }

void Emit(const Json& event) { std::cout << event.dump() << std::endl; }

int Fail(const char* code, uint32_t generate_calls = 0, uint32_t published = 0) {
  Emit({{"event", "error"}, {"code", code}, {"generate_calls", generate_calls},
        {"published_segments", published}});
  return 1;
}

double Milliseconds(Clock::time_point begin) {
  return std::chrono::duration<double, std::milli>(Clock::now() - begin).count();
}

int Render(TtsEngine& engine, const TtsProfile& profile, const TtsRequest& request,
           const fs::path& output, double init_ms, bool create_parent = false) {
  const auto calls_before = engine.generate_calls();
  const auto plan_start = Clock::now();
  std::vector<TtsSegment> plan;
  if (const auto* error = engine.BuildPlan(request, &plan))
    return Fail(error, engine.generate_calls() - calls_before);
  if (Cancelled()) return Fail("CANCELLED", engine.generate_calls() - calls_before);
  const double plan_ms = Milliseconds(plan_start);
  auto preview = Json::array();
  for (const auto& part : plan) {
    preview.push_back({{"sequence", part.sequence()}, {"text", part.text()},
                       {"normalized_text", part.normalized_text()}, {"token_ids", part.token_ids()},
                       {"tone_ids", part.tone_ids()}});
  }
  Emit({{"event", "plan"}, {"request_id", request.request_id}, {"generation", request.generation},
        {"candidate", profile.candidate}, {"profile_sha256", profile.identity},
        {"threads", profile.threads}, {"init_ms", init_ms}, {"plan_ms", plan_ms},
        {"segments", preview}});
  if ((create_parent && !fs::create_directory(output.parent_path())) ||
      !fs::create_directory(output)) return Fail("OUTPUT_IO");
  uint32_t published = 0;
  for (const auto& part : plan) {
    if (Cancelled()) return Fail("CANCELLED", engine.generate_calls() - calls_before, published);
    const auto begin = Clock::now();
    std::unique_ptr<OwnedAudioBlock> audio;
    const auto* error = engine.Synthesize(part, &audio, Cancelled);
    if (error) return Fail(error, engine.generate_calls() - calls_before, published);
    const auto elapsed_ms = Milliseconds(begin);
    std::array<char, 32> filename{};
    std::snprintf(filename.data(), filename.size(), "segment-%03u.wav", part.sequence());
    const auto file = output / filename.data();
    const auto staged = output / (std::string(filename.data()) + ".tmp");
    const bool written = SherpaOnnxWriteWave(audio->samples().data(), audio->num_frames(),
                                           audio->sample_rate(), staged.u8string().c_str());
    auto expected = Publication::kOpen;
    if (!written || !publication.compare_exchange_strong(expected, Publication::kClaimed)) {
      std::error_code ignored;
      fs::remove(staged, ignored);
      return Fail(Cancelled() ? "CANCELLED" : "OUTPUT_IO", engine.generate_calls() - calls_before, published);
    }
    std::error_code io_error;
    fs::rename(staged, file, io_error);
    if (io_error) {
      fs::remove(staged, io_error);
      return Fail("OUTPUT_IO", engine.generate_calls() - calls_before, published);
    }
    expected = Publication::kClaimed;
    publication.compare_exchange_strong(expected, Publication::kOpen);
    ++published;
    Emit({{"event", "segment"}, {"generation", request.generation},
          {"sequence", part.sequence()}, {"filename", filename.data()},
          {"sample_rate", audio->sample_rate()}, {"frames", audio->num_frames()},
          {"duration_ms", 1000.0 * audio->num_frames() / audio->sample_rate()},
          {"generation_ms", elapsed_ms}});
  }
  Emit({{"event", "final"}, {"generation", request.generation},
        {"generate_calls", engine.generate_calls() - calls_before},
        {"published_segments", published}});
  return 0;
}

int Run(const fs::path& profile_path, const fs::path& input_path, const fs::path& output, int repeat) {
  TtsRequest request{"tts-demo", 1, {}};
  std::ifstream input(input_path, std::ios::binary);
  if (!input) return Fail("INPUT_IO");
  std::array<char, 1025> buffer;
  input.read(buffer.data(), buffer.size());
  if (input.bad()) return Fail("INPUT_IO");
  request.utf8_text.assign(buffer.data(), static_cast<size_t>(input.gcount()));
  if (const auto* error = ValidateRequest(request)) return Fail(error);
  if (fs::exists(output)) return Fail("OUTPUT_IO");
  const auto init_start = Clock::now();
  TtsEngine engine;
  if (const auto* error = engine.Prepare(profile_path)) return Fail(error);
  const double init_ms = Milliseconds(init_start);
  const auto& profile = engine.profile();
  if (repeat == 1) return Render(engine, profile, request, output, init_ms);
  for (int i = 0; i < repeat; ++i) {
    request.generation = i + 1;
    request.request_id = "tts-demo-" + std::to_string(request.generation);
    const auto path = output / request.request_id;
    if (const int status = Render(engine, profile, request, path, i ? 0 : init_ms, i == 0))
      return status;
  }
  return 0;
}

}  // namespace

int main(int argc, char** argv) {
#ifdef _WIN32
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  if (argc == 2 && std::string(argv[1]) == "--help") {
    std::cout << "tts_demo --profile PROFILE --text-file UTF8_FILE --output NEW_DIRECTORY [--repeat 1..100]\n";
    return 0;
  }
  if (argc != 7 && argc != 9) return Fail("USAGE");
  fs::path profile, input, output;
  int repeat = 0;
  for (int i = 1; i < argc; i += 2) {
    const std::string option(argv[i]);
    if (!argv[i + 1][0]) return Fail("USAGE");
    if (option == "--profile" && profile.empty()) profile = fs::u8path(argv[i + 1]);
    else if (option == "--text-file" && input.empty()) input = fs::u8path(argv[i + 1]);
    else if (option == "--output" && output.empty()) output = fs::u8path(argv[i + 1]);
    else if (option == "--repeat" && repeat == 0) {
      const std::string value(argv[i + 1]);
      const char* end = value.data() + value.size();
      const auto parsed = std::from_chars(value.data(), end, repeat);
      if (parsed.ec != std::errc() || parsed.ptr != end || repeat < 1 || repeat > 100)
        return Fail("USAGE");
    }
    else return Fail("USAGE");
  }
  if (profile.empty() || input.empty() || output.empty()) return Fail("USAGE");
  std::signal(SIGINT, Interrupt);
  try {
    return Run(profile, input, output, repeat ? repeat : 1);
  } catch (const fs::filesystem_error&) {
    return Fail("OUTPUT_IO");
  } catch (const std::exception&) {
    return Fail("INTERNAL_ERROR");
  }
}
