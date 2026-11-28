#include "tts_engine.h"

#include <chrono>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

namespace fs = std::filesystem;
using asr::tts::OwnedAudioBlock;
using asr::tts::TtsEngine;
using asr::tts::TtsRequest;
using asr::tts::TtsSegment;
using Json = nlohmann::json;

namespace {

int failures = 0;

void Check(bool condition, const std::string& label) {
  if (condition) return;
  std::cerr << "FAIL: " << label << '\n';
  ++failures;
}

void CheckStatus(const char* actual, const char* expected, const std::string& label) {
  const bool success_expected = std::string(expected).empty();
  const bool matches = success_expected ? actual == nullptr : actual && std::string(actual) == expected;
  Check(matches, label + " (got " + (actual ? actual : "success") + ")");
}

struct CancelState {
  int calls = 0;
  int cancel_on_call = 0;
};

bool CancelAtCall(void* value) noexcept {
  auto& state = *static_cast<CancelState*>(value);
  return ++state.calls >= state.cancel_on_call;
}

fs::path WriteAlteredManifest(const fs::path& manifest, const std::string& label,
                              const std::function<void(Json&)>& edit) {
  std::ifstream input(manifest, std::ios::binary);
  Json value = Json::parse(input);
  edit(value);
  const auto nonce = std::chrono::steady_clock::now().time_since_epoch().count();
  const auto output = manifest.parent_path() /
      ("contract-" + label + "-" + std::to_string(nonce) + ".json");
  std::ofstream stream(output, std::ios::binary);
  stream << value.dump(2) << '\n';
  stream.close();
  if (!stream) throw std::runtime_error("failed to write altered manifest");
  return output;
}

void CheckBadManifests(const fs::path& manifest) {
  const auto check_bad = [&](const std::string& label, const std::function<void(Json&)>& edit) {
    const auto altered = WriteAlteredManifest(manifest, label, edit);
    TtsEngine engine;
    CheckStatus(engine.Prepare(altered), "MODEL_INVALID", label);
    fs::remove(altered);
  };
  check_bad("asset-hash", [](Json& profile) {
    profile["files"]["model"]["sha256"] = std::string(64, '0');
  });
  check_bad("fractional-threads", [](Json& profile) { profile["threads"] = 1.5; });
  check_bad("fractional-speaker", [](Json& profile) { profile["speaker"] = 0.5; });
}

void Run(const fs::path& manifest) {
  Check(manifest.is_absolute(), "test manifest path is absolute");
  CheckBadManifests(manifest);

  std::unique_ptr<OwnedAudioBlock> retained_audio;
  std::vector<float> retained_samples;
  std::vector<TtsSegment> stale_plan;
  {
    TtsEngine engine;
    CheckStatus(engine.Prepare(manifest), "", "Prepare valid profile");

    const TtsRequest request{"contract-17", 17, "今天是2026年11月27日。"};
    std::vector<TtsSegment> plan;
    CheckStatus(engine.BuildPlan(request, &plan), "", "BuildPlan numeric date request");
    Check(!plan.empty(), "numeric date plan is not empty");
    if (plan.empty()) return;
    Check(plan.front().request_id() == request.request_id, "plan preserves request_id");
    Check(plan.front().generation() == request.generation, "plan preserves generation");
    Check(plan.front().sequence() == 0, "plan sequence starts at zero");
    Check(plan.front().text() == request.utf8_text, "plan preserves exact original text");
    Check(!plan.front().normalized_text().empty(), "plan exposes normalized text");
    Check(!plan.front().token_ids().empty(), "plan exposes actual token IDs");

    std::unique_ptr<OwnedAudioBlock> audio;
    const auto calls_before_cancel = engine.generate_calls();
    CancelState before_generate{0, 1};
    CheckStatus(engine.Synthesize(plan.front(), &audio, &CancelAtCall, &before_generate),
                "CANCELLED", "cancel before Generate");
    Check(!audio, "pre-Generate cancellation publishes no audio");
    Check(engine.generate_calls() == calls_before_cancel, "pre-Generate cancellation makes zero Generate calls");

    CancelState during_progress{0, 2};
    CheckStatus(engine.Synthesize(plan.front(), &audio, &CancelAtCall, &during_progress),
                "CANCELLED", "cancel from progress callback");
    Check(!audio, "progress cancellation publishes no audio");
    Check(during_progress.calls >= 2, "progress cancellation callback ran after preflight check");
    Check(engine.generate_calls() == calls_before_cancel + 1,
          "progress cancellation enters exactly one Generate call");

    std::unique_ptr<OwnedAudioBlock> first;
    std::unique_ptr<OwnedAudioBlock> second;
    CheckStatus(engine.Synthesize(plan.front(), &first), "", "first live PCM block");
    CheckStatus(engine.Synthesize(plan.front(), &second), "", "second live PCM block");
    Check(first && second, "two successful synthesis calls own audio blocks");
    const auto calls_at_capacity = engine.generate_calls();
    std::unique_ptr<OwnedAudioBlock> third;
    CheckStatus(engine.Synthesize(plan.front(), &third), "BUSY", "third live PCM block rejected");
    Check(!third, "capacity rejection publishes no audio");
    Check(engine.generate_calls() == calls_at_capacity, "capacity rejection happens before Generate");

    first.reset();
    CheckStatus(engine.Synthesize(plan.front(), &retained_audio), "", "capacity returns after release");
    Check(retained_audio && !retained_audio->samples().empty(), "audio owns a non-empty PCM vector");
    if (retained_audio) retained_samples = retained_audio->samples();
    second.reset();
    plan.clear();

    const TtsRequest stale_request{"stale-18", 18, "你好。"};
    CheckStatus(engine.BuildPlan(stale_request, &stale_plan), "", "create prepared handle for stale test");
    Check(!stale_plan.empty(), "stale test plan is non-empty");
  }

  Check(retained_audio && retained_audio->samples() == retained_samples,
        "deep-copied PCM remains readable after engine destruction");

  // This call must be rejected before dereferencing the old prepared-text handle.
  // It intentionally crosses the owner lifetime boundary covered by the contract.
  if (!stale_plan.empty()) {
    TtsEngine replacement;
    CheckStatus(replacement.Prepare(manifest), "", "prepare replacement engine");
    std::unique_ptr<OwnedAudioBlock> stale_audio;
    CheckStatus(replacement.Synthesize(stale_plan.front(), &stale_audio),
                "STALE_GENERATION", "prepared handle from destroyed engine is stale");
    Check(!stale_audio, "stale handle publishes no audio");
    Check(replacement.generate_calls() == 0, "stale handle rejected before Generate");
  }
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 2) {
    std::cerr << "usage: tts_engine_contract <absolute-profile-manifest>\n";
    return 2;
  }
  try {
    Run(fs::u8path(argv[1]));
  } catch (const std::exception& error) {
    std::cerr << "ERROR: " << error.what() << '\n';
    return 2;
  }
  if (failures) {
    std::cerr << "FAILURES: " << failures << '\n';
    return 1;
  }
  std::cout << "PASS: tts_engine_contract\n";
  return 0;
}
