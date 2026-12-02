#include "tts_engine.h"

#include <algorithm>
#include <cmath>
#include <mutex>
#include <string_view>

#include <sherpa-onnx/c-api/c-api.h>

namespace asr::tts {
namespace {

constexpr size_t kRequestBytes = 1024;
constexpr size_t kRequestScalars = 200;
constexpr size_t kSegmentScalars = 40;
constexpr size_t kTokenIds = 256;
constexpr size_t kLiveBlocks = 2;
constexpr size_t kSourceBytes = 2 * 1024 * 1024;
constexpr int kSegmentSeconds = 10;

struct Scalar {
  uint32_t value;
  size_t end;
};

bool Decode(std::string_view text, std::vector<Scalar>* scalars) {
  for (size_t i = 0; i < text.size();) {
    const auto lead = static_cast<unsigned char>(text[i++]);
    unsigned remaining = 0;
    uint32_t minimum = 0;
    uint32_t value = lead;
    if (lead >= 0xc2 && lead <= 0xdf) {
      remaining = 1;
      minimum = 0x80;
      value &= 0x1f;
    } else if (lead >= 0xe0 && lead <= 0xef) {
      remaining = 2;
      minimum = 0x800;
      value &= 0xf;
    } else if (lead >= 0xf0 && lead <= 0xf4) {
      remaining = 3;
      minimum = 0x10000;
      value &= 0x7;
    } else if (lead >= 0x80) {
      return false;
    }
    if (text.size() - i < remaining) return false;
    while (remaining--) {
      const auto byte = static_cast<unsigned char>(text[i++]);
      if ((byte & 0xc0) != 0x80) return false;
      value = (value << 6) | (byte & 0x3f);
    }
    if (value < minimum || value > 0x10ffff || (value >= 0xd800 && value <= 0xdfff) ||
        value < 0x20 || (value >= 0x7f && value <= 0x9f)) return false;
    scalars->push_back({value, i});
  }
  return true;
}

bool Boundary(uint32_t c) {
  // ASCII commas and periods can be part of numbers. Only split after
  // unambiguous sentence or clause punctuation and preserve it in the plan.
  switch (c) {
    case 0x3002:  // 。
    case 0xff0c:  // ，
    case 0xff01:  // ！
    case 0xff1f:  // ？
    case 0xff1b:  // ；
    case '!':
    case '?':
    case ';':
      return true;
    default:
      return false;
  }
}

bool Space(uint32_t c) {
  return c == 0x20 || c == 0xa0 || c == 0x1680 || (c >= 0x2000 && c <= 0x200a) ||
         c == 0x2028 || c == 0x2029 || c == 0x202f || c == 0x205f || c == 0x3000;
}

}  // namespace

struct PcmBudget {
  std::mutex mutex;
  size_t blocks = 0;
  size_t bytes = 0;
};

OwnedAudioBlock::~OwnedAudioBlock() {
  if (!budget_) return;
  // Release the actual sample allocation before returning quota to the producer.
  std::vector<float>().swap(samples_);
  std::lock_guard<std::mutex> lock(budget_->mutex);
  --budget_->blocks;
  budget_->bytes -= charged_bytes_;
}

void PreparedTextDeleter::operator()(const SherpaOnnxOfflineTtsPreparedText* text) const {
  SherpaOnnxDestroyOfflineTtsPreparedText(text);
}

const char* ValidateRequest(const TtsRequest& request) {
  const auto& id = request.request_id;
  if (id.empty() || id.size() > 64 ||
      id.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") !=
          std::string::npos) return "INVALID_TEXT";
  if (request.utf8_text.size() > kRequestBytes) return "TEXT_TOO_LARGE";
  std::vector<Scalar> scalars;
  if (!Decode(request.utf8_text, &scalars) ||
      std::all_of(scalars.begin(), scalars.end(), [](const Scalar& c) { return Space(c.value); }))
    return "INVALID_TEXT";
  if (scalars.size() > kRequestScalars) return "TEXT_TOO_LARGE";
  return nullptr;
}

TtsEngine::TtsEngine() : budget_(std::make_shared<PcmBudget>()) {}

TtsEngine::~TtsEngine() {
  if (tts_) SherpaOnnxDestroyOfflineTts(tts_);
}

const char* TtsEngine::Prepare(const std::filesystem::path& manifest) {
  if (tts_) return "BUSY";
  if (!LoadProfile(manifest, &profile_)) return "MODEL_INVALID";
  SherpaOnnxOfflineTtsConfig config{};
  config.model.provider = "cpu";
  config.model.num_threads = profile_.threads;
  config.model.vits.model = profile_.model.c_str();
  config.model.vits.tokens = profile_.tokens.c_str();
  config.model.vits.lexicon = profile_.lexicon.c_str();
  config.model.vits.noise_scale = 0.667f;
  config.model.vits.noise_scale_w = 0.8f;
  config.model.vits.length_scale = 1.0f;
  config.rule_fsts = profile_.rules.c_str();
  config.max_num_sentences = 1;
  config.silence_scale = 0.2f;
  tts_ = SherpaOnnxCreateOfflineTts(&config);
  if (!tts_) return "MODEL_INVALID";
  if (SherpaOnnxOfflineTtsSampleRate(tts_) != profile_.sample_rate ||
      SherpaOnnxOfflineTtsNumSpeakers(tts_) <= profile_.speaker) {
    SherpaOnnxDestroyOfflineTts(tts_);
    tts_ = nullptr;
    return "MODEL_INVALID";
  }
  return nullptr;
}

const char* TtsEngine::BuildPlan(const TtsRequest& request, std::vector<TtsSegment>* plan) {
  plan->clear();
  if (!tts_) return "NOT_READY";
  if (const auto* error = ValidateRequest(request)) return error;
  std::vector<Scalar> scalars;
  Decode(request.utf8_text, &scalars);
  std::vector<TtsSegment> checked;
  size_t first = 0;
  while (first < scalars.size()) {
    const size_t start = first ? scalars[first - 1].end : 0;
    const size_t last = std::min(first + kSegmentScalars, scalars.size());
    const char* limit_error = "TEXT_TOO_LARGE";
    bool accepted = false;
    for (size_t end = last; end > first; --end) {
      if (end != scalars.size() && !Boundary(scalars[end - 1].value)) continue;
      TtsSegment segment;
      segment.request_id_ = request.request_id;
      segment.generation_ = request.generation;
      segment.sequence_ = static_cast<uint32_t>(checked.size());
      segment.text_ = request.utf8_text.substr(start, scalars[end - 1].end - start);
      segment.owner_ = budget_;
      SherpaOnnxOfflineTtsFrontendStatus status = SHERPA_ONNX_TTS_FRONTEND_ERROR;
      segment.prepared_.reset(SherpaOnnxOfflineTtsPrepareText(
          tts_, segment.text_.c_str(), kRequestBytes, kSegmentScalars, kTokenIds, &status));
      if (status == SHERPA_ONNX_TTS_FRONTEND_TEXT_TOO_LARGE ||
          status == SHERPA_ONNX_TTS_FRONTEND_TOKEN_LIMIT) {
        limit_error = status == SHERPA_ONNX_TTS_FRONTEND_TOKEN_LIMIT ? "TOKEN_LIMIT" : "TEXT_TOO_LARGE";
        continue;
      }
      if (status == SHERPA_ONNX_TTS_FRONTEND_UNSUPPORTED_PRONUNCIATION)
        return "UNSUPPORTED_PRONUNCIATION";
      if (!segment.prepared_ || status != SHERPA_ONNX_TTS_FRONTEND_OK) return "FRONTEND_ERROR";
      const auto* prepared = segment.prepared_.get();
      const auto* normalized = SherpaOnnxOfflineTtsPreparedTextGetNormalizedText(prepared);
      const auto sentences = SherpaOnnxOfflineTtsPreparedTextGetNumSentences(prepared);
      if (!normalized || sentences <= 0) return "FRONTEND_ERROR";
      segment.normalized_text_ = normalized;
      for (int sentence = 0; sentence < sentences; ++sentence) {
        const auto count = SherpaOnnxOfflineTtsPreparedTextGetNumTokenIds(prepared, sentence);
        const auto* ids = SherpaOnnxOfflineTtsPreparedTextGetTokenIds(prepared, sentence);
        if (!ids || count <= 0 || count > kTokenIds) return "FRONTEND_ERROR";
        segment.token_ids_.emplace_back(ids, ids + count);
        const auto num_tones = SherpaOnnxOfflineTtsPreparedTextGetNumToneIds(prepared, sentence);
        if (num_tones > 0) {
          const auto* tones = SherpaOnnxOfflineTtsPreparedTextGetToneIds(prepared, sentence);
          if (!tones || num_tones != count) return "FRONTEND_ERROR";
          segment.tone_ids_.emplace_back(tones, tones + num_tones);
        }
      }
      checked.emplace_back(std::move(segment));
      first = end;
      accepted = true;
      break;
    }
    if (!accepted) return limit_error;
  }
  *plan = std::move(checked);
  return nullptr;
}

const char* TtsEngine::Synthesize(const TtsSegment& segment,
                                 std::unique_ptr<OwnedAudioBlock>* result,
                                 CancelCheck cancel, void* context) {
  result->reset();
  if (!tts_) return "NOT_READY";
  if (!segment.prepared_) return "INVALID_TEXT";
  if (segment.owner_.lock() != budget_) return "STALE_GENERATION";
  if (cancel && cancel(context)) return "CANCELLED";
  {
    std::lock_guard<std::mutex> lock(budget_->mutex);
    if (budget_->blocks == kLiveBlocks) return "BUSY";
  }
  SherpaOnnxGenerationConfig config{};
  config.sid = profile_.speaker;
  config.speed = 1.0f;
  config.silence_scale = 0.2f;
  struct Cancellation {
    CancelCheck check;
    void* context;
  } cancellation{cancel, context};
  const auto on_progress = [](const float*, int32_t, float, void* value) -> int32_t {
    const auto& state = *static_cast<const Cancellation*>(value);
    return state.check(state.context) ? 0 : 1;
  };
  ++generate_calls_;
  std::unique_ptr<const SherpaOnnxGeneratedAudio, decltype(&SherpaOnnxDestroyOfflineTtsGeneratedAudio)>
      audio(SherpaOnnxOfflineTtsGeneratePreparedWithConfig(
                tts_, segment.prepared_.get(), &config, cancel ? +on_progress : nullptr, &cancellation),
            SherpaOnnxDestroyOfflineTtsGeneratedAudio);
  if (cancel && cancel(context)) return "CANCELLED";
  if (!audio) return "RUN_FAILED";
  if (!audio->samples || audio->n <= 0 || audio->sample_rate != profile_.sample_rate)
    return "INVALID_AUDIO";
  if (audio->n > profile_.sample_rate * kSegmentSeconds) return "OUTPUT_LIMIT";
  const size_t bytes = sizeof(float) * static_cast<size_t>(audio->n);
  auto block = std::unique_ptr<OwnedAudioBlock>(new OwnedAudioBlock);
  {
    std::lock_guard<std::mutex> lock(budget_->mutex);
    if (bytes > kSourceBytes - budget_->bytes) return "OUTPUT_LIMIT";
    budget_->bytes += bytes;
    ++budget_->blocks;
    block->budget_ = budget_;
    block->charged_bytes_ = bytes;
  }
  const auto* end = audio->samples + audio->n;
  if (std::any_of(audio->samples, end, [](float sample) {
        return !std::isfinite(sample) || sample < -1.0f || sample > 1.0f;
      })) return "INVALID_AUDIO";
  block->samples_.assign(audio->samples, end);
  block->request_id_ = segment.request_id_;
  block->generation_ = segment.generation_;
  block->sequence_ = segment.sequence_;
  block->sample_rate_ = audio->sample_rate;
  if (cancel && cancel(context)) return "CANCELLED";
  *result = std::move(block);
  return nullptr;
}

}  // namespace asr::tts
