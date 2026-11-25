#include "audio_test_support.h"

#include "feature_contract.h"

#include <cmath>
#include <iostream>
#include <limits>

namespace {
using namespace asr::audio;
const char* const kTest = "M2.S06 FeatureContract";

FeatureConfig Config() {
  FeatureConfig value = {};
  value.sample_rate_hz = 16000;
  value.mel_bins = 80;
  value.frame_length_ms = 25.0;
  value.frame_shift_ms = 10.0;
  value.dither = 0.0;
  value.low_frequency_hz = 20.0;
  value.high_frequency_hz = 7600.0;
  value.snip_edges = true;
  value.window_type = "povey";
  value.tail_policy = "discard_incomplete_frame";
  value.implementation_id = "sherpa-adapter-test-revision";
  return value;
}
}  // namespace

int main() {
  const FeatureConfig manifest = Config();
  FeatureConfig effective = manifest;
  audio_test::CheckStatus(ValidateFeatureContract(manifest, effective),
                          AudioStatus::kOk, kTest,
                          "identical effective feature config rejected");

#define CHECK_MISMATCH(field, value) \
  do { \
    effective = manifest; \
    effective.field = value; \
    audio_test::Check(ValidateFeatureContract(manifest, effective) != \
                          AudioStatus::kOk, \
                      kTest, "manifest/effective field mismatch accepted"); \
  } while (0)
  CHECK_MISMATCH(sample_rate_hz, 8000U);
  CHECK_MISMATCH(mel_bins, 64U);
  CHECK_MISMATCH(frame_length_ms, 20.0);
  CHECK_MISMATCH(frame_shift_ms, 12.5);
  CHECK_MISMATCH(dither, 1.0);
  CHECK_MISMATCH(low_frequency_hz, 0.0);
  CHECK_MISMATCH(high_frequency_hz, 7800.0);
  CHECK_MISMATCH(snip_edges, false);
  CHECK_MISMATCH(window_type, std::string("hamming"));
  CHECK_MISMATCH(tail_policy, std::string("pad"));
  CHECK_MISMATCH(implementation_id, std::string("other-revision"));
#undef CHECK_MISMATCH

  effective = manifest;
  effective.sample_rate_hz = 0;
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "zero sample rate accepted");
  effective = manifest;
  effective.mel_bins = 0;
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "zero mel bins accepted");
  effective = manifest;
  effective.frame_length_ms = std::numeric_limits<double>::quiet_NaN();
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "NaN timing accepted");
  effective = manifest;
  effective.dither = std::numeric_limits<double>::infinity();
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "infinite dither accepted");
  effective = manifest;
  effective.low_frequency_hz = -1.0;
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "negative low-frequency edge accepted");
  effective = manifest;
  effective.low_frequency_hz = effective.high_frequency_hz;
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "empty mel frequency interval accepted");
  effective = manifest;
  effective.high_frequency_hz = 8001.0;
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "mel high edge above Nyquist accepted");

  effective = manifest;
  effective.window_type.clear();
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "missing window type accepted");
  effective = manifest;
  effective.tail_policy.clear();
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "missing tail policy accepted");
  effective = manifest;
  effective.implementation_id.clear();
  audio_test::Check(ValidateFeatureContract(effective, effective) !=
                        AudioStatus::kOk,
                    kTest, "missing implementation identity accepted");

  std::cout << "PASS M2.S06: exact field match, 11 field mismatches, "
               "positive dimensions/timing/rate, Hz/Nyquist range and "
               "required strings\n";
  return 0;
}
