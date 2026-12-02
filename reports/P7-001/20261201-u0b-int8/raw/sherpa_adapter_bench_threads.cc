#include "sherpa_adapter.h"

#include "sherpa-onnx/csrc/online-recognizer.h"
#include "sherpa-onnx/csrc/online-stream.h"

#include <algorithm>
#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <utility>
#include <vector>

namespace asr {
namespace runtime {
namespace {

class SherpaBackend final : public InferenceBackend {
 public:
  SherpaBackend(const std::string& model, const std::string& tokens,
                std::shared_ptr<fixed::Backend> projection_backend)
      : model_path_(model), tokens_path_(tokens),
        projection_backend_(std::move(projection_backend)) {}

  bool Create() override {
    stream_.reset();
    finished_ = false;
#ifndef ASR_FIXED_ORT_DECODE
    if (projection_backend_) return false;
#endif
    if (model_path_.empty() || tokens_path_.empty()) return false;
    try {
      if (!PrepareRecognizer()) return false;
      stream_ = recognizer_->CreateStream();
      if (!stream_) return false;
      finished_ = false;
      return true;
    } catch (...) {
      stream_.reset();
      return false;
    }
  }

  bool Prepare() {
    if (projection_backend_ || model_path_.empty() || tokens_path_.empty()) return false;
    try {
      return PrepareRecognizer();
    } catch (...) {
      recognizer_.reset();
      return false;
    }
  }

 private:
  bool PrepareRecognizer() {
      if (!recognizer_) {
        sherpa_onnx::OnlineRecognizerConfig config;
        config.model_config.zipformer2_ctc.model = model_path_;
        config.model_config.tokens = tokens_path_;
        config.model_config.provider_config.provider = "cpu";
        config.model_config.num_threads = 1;
        const char* threads = std::getenv("ASR_CPU_BENCH_THREADS");
        if (threads) {
          if (!std::strcmp(threads, "2")) config.model_config.num_threads = 2;
          else if (std::strcmp(threads, "1")) return false;
        }
        if (threads || std::getenv("ASR_PROFILE_STREAM")) {
          std::fprintf(stderr, "ASR_ORT_CONFIG intra_op_threads=%d fixed_backend=%u\n",
                       config.model_config.num_threads, projection_backend_ ? 1U : 0U);
        }
        config.feat_config.sampling_rate = 16000;
        config.feat_config.feature_dim = 80;
        config.enable_endpoint = false;
        config.decoding_method = "greedy_search";
#ifdef ASR_FIXED_ORT_DECODE
        config.model_config.fixed_backend = projection_backend_;
#endif
        recognizer_.reset(new sherpa_onnx::OnlineRecognizer(config));
      }
      return true;
  }

 public:

  bool Feed(const float* samples, std::size_t count,
            std::uint32_t rate) override {
    if (!stream_ || finished_ || rate != 16000 || (!samples && count) ||
        count > static_cast<std::size_t>((std::numeric_limits<int32_t>::max)()))
      return false;
    try {
      if (count) stream_->AcceptWaveform(static_cast<int32_t>(rate), samples,
                                         static_cast<int32_t>(count));
      return true;
    } catch (...) {
      return false;
    }
  }

  bool Ready(bool* ready) override {
    if (!recognizer_ || !stream_ || !ready) return false;
    try {
      *ready = recognizer_->IsReady(stream_.get());
      return true;
    } catch (...) {
      return false;
    }
  }

  bool Decode() override {
    if (projection_backend_ || !recognizer_ || !stream_) return false;
    try {
      recognizer_->DecodeStream(stream_.get());
      return true;
    } catch (...) {
      return false;
    }
  }

  bool DecodeRun(const std::shared_ptr<fixed::RunContext>& context) override {
    if (!projection_backend_) return Decode();
    if (!context || context->cancelled() || !recognizer_ || !stream_)
      return false;
#ifdef ASR_FIXED_ORT_DECODE
    try {
      recognizer_->DecodeStreamWithContext(stream_.get(), context);
      return true;
    } catch (...) {
      return false;
    }
#else
    return false;
#endif
  }

  bool Finish() override {
    if (!stream_ || finished_) return false;
    try {
      // Frozen replay contract: append 10,560 zero samples before EOF.
      std::vector<float> tail(10560, 0.0f);
      stream_->AcceptWaveform(16000, tail.data(),
                              static_cast<int32_t>(tail.size()));
      stream_->InputFinished();
      finished_ = true;
      return true;
    } catch (...) {
      return false;
    }
  }

  bool Text(std::string* text) override {
    if (!recognizer_ || !stream_ || !text) return false;
    try {
      *text = recognizer_->GetResult(stream_.get()).text;
      return true;
    } catch (...) {
      return false;
    }
  }

  void Destroy() noexcept override {
    stream_.reset();
    finished_ = false;
  }

 private:
  std::string model_path_;
  std::string tokens_path_;
  std::shared_ptr<fixed::Backend> projection_backend_;
  std::unique_ptr<sherpa_onnx::OnlineRecognizer> recognizer_;
  std::unique_ptr<sherpa_onnx::OnlineStream> stream_;
  bool finished_ = false;
};

}  // namespace

std::unique_ptr<InferenceBackend> make_sherpa_backend(
    const std::string& model, const std::string& tokens,
    std::shared_ptr<fixed::Backend> projection_backend) {
  return std::unique_ptr<InferenceBackend>(
      new SherpaBackend(model, tokens, std::move(projection_backend)));
}

bool prepare_sherpa_backend(InferenceBackend* backend) {
  SherpaBackend* sherpa = dynamic_cast<SherpaBackend*>(backend);
  return sherpa && sherpa->Prepare();
}

}  // namespace runtime
}  // namespace asr
