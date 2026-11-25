#include "inference_worker.h"
#include "sherpa-onnx/c-api/c-api.h"

#include <cmath>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits>
#include <memory>
#include <stdexcept>

namespace {
using asr::audio::AudioStatus;
using asr::runtime::InferenceResultKind;
constexpr std::uint32_t kRate = 16000;
constexpr std::size_t kBlock = 1600;

class SherpaBackend final : public asr::runtime::InferenceBackend {
 public:
  SherpaBackend(const char* model, const char* tokens) {
    SherpaOnnxOnlineRecognizerConfig config{};
    config.feat_config.sample_rate = kRate;
    config.feat_config.feature_dim = 80;
    config.model_config.zipformer2_ctc.model = model;
    config.model_config.tokens = tokens;
    config.model_config.num_threads = 1;
    config.model_config.provider = "cpu";
    config.decoding_method = "greedy_search";
    recognizer_ = SherpaOnnxCreateOnlineRecognizer(&config);
    if (!recognizer_) throw std::runtime_error("recognizer creation failed");
  }
  ~SherpaBackend() override {
    Destroy();
    SherpaOnnxDestroyOnlineRecognizer(recognizer_);
  }
  bool Create() override {
    stream_ = SherpaOnnxCreateOnlineStream(recognizer_);
    return stream_ != nullptr;
  }
  bool Feed(const float* data, std::size_t size, std::uint32_t rate) override {
    if (rate != kRate || size > 10560) return false;
    SherpaOnnxOnlineStreamAcceptWaveform(stream_, rate, data,
                                        static_cast<std::int32_t>(size));
    return true;
  }
  bool Ready(bool* ready) override {
    *ready = SherpaOnnxIsOnlineStreamReady(recognizer_, stream_) != 0;
    return true;
  }
  bool Decode() override {
    SherpaOnnxDecodeOnlineStream(recognizer_, stream_);
    return true;
  }
  bool Finish() override {
    const float padding[10560] = {};  // P1 baseline tail profile.
    if (!Feed(padding, 10560, kRate)) return false;
    SherpaOnnxOnlineStreamInputFinished(stream_);
    return true;
  }
  bool Text(std::string* text) override {
    const auto* result = SherpaOnnxGetOnlineStreamResult(recognizer_, stream_);
    if (!result) return false;
    const auto destroy = &SherpaOnnxDestroyOnlineRecognizerResult;
    std::unique_ptr<const SherpaOnnxOnlineRecognizerResult, decltype(destroy)>
        owner(result, destroy);
    if (!result->text) return false;
    *text = result->text;
    return true;
  }
  void Destroy() noexcept override {
    if (stream_) SherpaOnnxDestroyOnlineStream(stream_);
    stream_ = nullptr;
  }

 private:
  const SherpaOnnxOnlineRecognizer* recognizer_ = nullptr;
  const SherpaOnnxOnlineStream* stream_ = nullptr;
};

void Check(bool ok, const char* why) {
  if (!ok) throw std::runtime_error(why);
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 4) {
    std::cerr << "usage: worker_sherpa MODEL TOKENS WAVE.f32le\n";
    return 2;
  }
  try {
    std::ifstream input(argv[3], std::ios::binary);
    Check(input.is_open(), "waveform open failed");
    asr::audio::WaveQueue input_queue(2, kBlock, 2 * kBlock);
    SherpaBackend backend(argv[1], argv[2]);
    asr::runtime::InferenceWorker worker(input_queue, backend, 4);
    Check(worker.Start(1, 1, kRate) == AudioStatus::kOk, "worker start failed");
    std::uint64_t samples = 0;
    unsigned char buffer[4 * kBlock];
    while (input.read(reinterpret_cast<char*>(buffer), sizeof(buffer)) ||
           input.gcount() != 0) {
      const auto bytes = input.gcount();
      Check(bytes > 0 && bytes % 4 == 0 && !input.bad(), "malformed waveform");
      asr::audio::WaveBlock block{1, samples, kRate, {}};
      for (std::streamsize i = 0; i < bytes; i += 4) {
        const std::uint32_t bits = buffer[i] | (std::uint32_t(buffer[i+1]) << 8) |
            (std::uint32_t(buffer[i+2]) << 16) | (std::uint32_t(buffer[i+3]) << 24);
        float sample;
        static_assert(sizeof(sample) == sizeof(bits) &&
                      std::numeric_limits<float>::is_iec559, "need binary32 float");
        std::memcpy(&sample, &bits, sizeof(sample));
        Check(std::isfinite(sample), "nonfinite waveform");
        block.samples.push_back(sample);
      }
      samples += block.samples.size();
      Check(input_queue.TryPushData(block) == AudioStatus::kOk, "DATA rejected");
      Check(worker.Step() == AudioStatus::kOk, "DATA step failed");
      asr::runtime::InferenceResult result;
      while (worker.TryPopResult(&result) == AudioStatus::kOk)
        Check(result.kind == InferenceResultKind::kPartial, "premature terminal");
    }
    Check(input.eof() && samples > 0, "waveform read failed");
    Check(input_queue.PublishEof({1, samples, samples}) == AudioStatus::kOk,
          "EOF rejected");
    Check(worker.Step() == AudioStatus::kOk, "EOF step failed");
    unsigned finals = 0;
    asr::runtime::InferenceResult result;
    while (worker.TryPopResult(&result) == AudioStatus::kOk) {
      if (result.kind == InferenceResultKind::kPartial) continue;
      Check(result.kind == InferenceResultKind::kFinal && result.samples == samples &&
            result.epoch == 1 && result.generation == 1 && result.chunk > 0,
            "malformed final");
      std::cout << "transcript=" << result.text << "\ndecode_calls=" << result.chunk << '\n';
      ++finals;
    }
    Check(finals == 1, "expected exactly one final");
    std::cout << "PASS inference worker sherpa\n";
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
