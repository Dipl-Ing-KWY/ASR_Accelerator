#pragma once

#include "tts_profile.h"

#include <cstdint>
#include <memory>
#include <string>
#include <vector>

struct SherpaOnnxOfflineTts;
struct SherpaOnnxOfflineTtsPreparedText;

namespace asr::tts {

struct TtsRequest {
  std::string request_id;
  uint64_t generation;
  std::string utf8_text;
};

struct PreparedTextDeleter {
  void operator()(const SherpaOnnxOfflineTtsPreparedText*) const;
};

struct PcmBudget;

class TtsSegment {
 public:
  TtsSegment(TtsSegment&&) noexcept = default;
  TtsSegment& operator=(TtsSegment&&) noexcept = default;
  const std::string& request_id() const { return request_id_; }
  uint64_t generation() const { return generation_; }
  uint32_t sequence() const { return sequence_; }
  const std::string& text() const { return text_; }
  const std::string& normalized_text() const { return normalized_text_; }
  const std::vector<std::vector<int64_t>>& token_ids() const { return token_ids_; }
  const std::vector<std::vector<int64_t>>& tone_ids() const { return tone_ids_; }

 private:
  friend class TtsEngine;
  TtsSegment() = default;
  std::string request_id_;
  uint64_t generation_ = 0;
  uint32_t sequence_ = 0;
  std::string text_;
  std::string normalized_text_;
  std::vector<std::vector<int64_t>> token_ids_;
  std::vector<std::vector<int64_t>> tone_ids_;
  std::weak_ptr<const PcmBudget> owner_;
  std::unique_ptr<const SherpaOnnxOfflineTtsPreparedText, PreparedTextDeleter> prepared_;
};

class OwnedAudioBlock {
 public:
  OwnedAudioBlock(const OwnedAudioBlock&) = delete;
  OwnedAudioBlock& operator=(const OwnedAudioBlock&) = delete;
  ~OwnedAudioBlock();

  const std::string& request_id() const { return request_id_; }
  uint64_t generation() const { return generation_; }
  uint32_t sequence() const { return sequence_; }
  uint32_t sample_rate() const { return sample_rate_; }
  uint32_t num_frames() const { return static_cast<uint32_t>(samples_.size()); }
  const std::vector<float>& samples() const { return samples_; }

 private:
  friend class TtsEngine;
  OwnedAudioBlock() = default;
  std::string request_id_;
  uint64_t generation_ = 0;
  uint32_t sequence_ = 0;
  uint32_t sample_rate_ = 0;
  std::vector<float> samples_;
  std::shared_ptr<PcmBudget> budget_;
  size_t charged_bytes_ = 0;
};

// Single-owner synchronous baseline used by P9-T01/T02. Mode and compute
// permits are supplied by the P9-T05 integration before using this on a demo.
class TtsEngine {
 public:
  using CancelCheck = bool (*)(void*) noexcept;
  TtsEngine();
  ~TtsEngine();
  TtsEngine(const TtsEngine&) = delete;
  TtsEngine& operator=(const TtsEngine&) = delete;

  const char* Prepare(const std::filesystem::path& manifest);
  const TtsProfile& profile() const { return profile_; }
  const char* BuildPlan(const TtsRequest& request, std::vector<TtsSegment>* plan);
  const char* Synthesize(const TtsSegment& segment, std::unique_ptr<OwnedAudioBlock>* result,
                         CancelCheck cancel = nullptr, void* context = nullptr);
  uint32_t generate_calls() const { return generate_calls_; }

 private:
  const SherpaOnnxOfflineTts* tts_ = nullptr;
  TtsProfile profile_;
  std::shared_ptr<PcmBudget> budget_;
  uint32_t generate_calls_ = 0;
};

const char* ValidateRequest(const TtsRequest& request);

}  // namespace asr::tts
