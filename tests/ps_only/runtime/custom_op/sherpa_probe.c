/* P1-003 host/ARM32 sherpa C API smoke. Input WAV must be 16 kHz mono. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "sherpa-onnx/c-api/c-api.h"

int main(int argc, char **argv) {
  if (argc != 4) {
    fprintf(stderr, "usage: sherpa_probe MODEL.onnx TOKENS.txt AUDIO.wav\n");
    return 2;
  }
  const SherpaOnnxWave *wave = SherpaOnnxReadWave(argv[3]);
  if (!wave || wave->sample_rate != 16000 || wave->num_samples <= 0) {
    fprintf(stderr, "need nonempty 16 kHz mono WAV: %s\n", argv[3]);
    if (wave) SherpaOnnxFreeWave(wave);
    return 1;
  }
  SherpaOnnxOnlineRecognizerConfig config;
  memset(&config, 0, sizeof(config));
  config.feat_config.sample_rate = 16000;
  config.feat_config.feature_dim = 80;
  config.model_config.zipformer2_ctc.model = argv[1];
  config.model_config.tokens = argv[2];
  config.model_config.num_threads = 1;
  config.model_config.provider = "cpu";
  config.decoding_method = "greedy_search";
  config.enable_endpoint = 0;
  const SherpaOnnxOnlineRecognizer *recognizer = SherpaOnnxCreateOnlineRecognizer(&config);
  if (!recognizer) { fprintf(stderr, "recognizer creation failed\n"); SherpaOnnxFreeWave(wave); return 1; }
  const SherpaOnnxOnlineStream *stream = SherpaOnnxCreateOnlineStream(recognizer);
  if (!stream) { fprintf(stderr, "stream creation failed\n"); SherpaOnnxDestroyOnlineRecognizer(recognizer); SherpaOnnxFreeWave(wave); return 1; }
  int calls = 0;
  for (int32_t pos = 0; pos < wave->num_samples;) {
    int32_t n = wave->num_samples - pos;
    if (n > 1600) n = 1600;
    SherpaOnnxOnlineStreamAcceptWaveform(stream, 16000, wave->samples + pos, n);
    pos += n;
    while (SherpaOnnxIsOnlineStreamReady(recognizer, stream)) { SherpaOnnxDecodeOnlineStream(recognizer, stream); ++calls; }
  }
  float padding[10560] = {0}; /* baseline: 660 ms then InputFinished */
  SherpaOnnxOnlineStreamAcceptWaveform(stream, 16000, padding, 10560);
  SherpaOnnxOnlineStreamInputFinished(stream);
  while (SherpaOnnxIsOnlineStreamReady(recognizer, stream)) { SherpaOnnxDecodeOnlineStream(recognizer, stream); ++calls; }
  const SherpaOnnxOnlineRecognizerResult *result = SherpaOnnxGetOnlineStreamResult(recognizer, stream);
  int status = 0;
  if (!result || !result->text || calls == 0) { fprintf(stderr, "empty result or no decoding\n"); status = 1; }
  else { printf("transcript=%s\ndecode_calls=%d\n", result->text, calls); }
  if (result) SherpaOnnxDestroyOnlineRecognizerResult(result);
  SherpaOnnxDestroyOnlineStream(stream);
  SherpaOnnxDestroyOnlineRecognizer(recognizer);
  SherpaOnnxFreeWave(wave);
  return status;
}
