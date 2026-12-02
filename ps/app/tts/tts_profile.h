#pragma once

#include <filesystem>
#include <string>

namespace asr::tts {

struct TtsProfile {
  std::string candidate;
  std::string identity;
  std::string model;
  std::string tokens;
  std::string lexicon;
  std::string rules;
  int sample_rate = 0;
  int speaker = 0;
  int threads = 0;
};

bool LoadProfile(const std::filesystem::path& path, TtsProfile* result);

}  // namespace asr::tts
