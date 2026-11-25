#include "audio_test_support.h"

#include "stream_resampler.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <limits>
#include <vector>

namespace {
using namespace asr::audio;
const char* const kTest = "M2.S03 StreamResampler";
const double kPi = 3.14159265358979323846264338327950288;
const ResamplerProfile kProfile = {48000, 16000, 7600.0f, 6};

std::vector<float> Signal(std::size_t count, int selector) {
  std::vector<float> result(count, 0.0f);
  for (std::size_t i = 0; i < count; ++i) {
    const double t = static_cast<double>(i) / kProfile.input_rate_hz;
    if (selector == 0) {
      result[i] = static_cast<float>(0.52 * std::sin(2.0 * kPi * 440.0 * t) +
                                     0.21 * std::sin(2.0 * kPi * 1900.0 * t));
    } else if (selector == 1) {
      result[i] = (i == count / 3 || i == (count * 2) / 3) ? 0.875f : 0.0f;
    } else if (selector == 2) {
      result[i] = (i & 1U) ? -0.95f : 0.95f;
    } else {
      result[i] = count == 0 ? 0.0f
                             : static_cast<float>(2.0 * (i % 31) / 30.0 - 1.0);
    }
  }
  return result;
}

std::vector<float> IndependentDoubleSinc(const std::vector<float>& input,
                                         const ResamplerProfile& profile) {
  const std::int64_t total = static_cast<std::int64_t>(input.size()) *
                             profile.output_rate_hz;
  const std::int64_t output_count =
      total == 0 ? 0 : (total + profile.input_rate_hz - 1) /
                            profile.input_rate_hz;
  std::vector<float> output(static_cast<std::size_t>(output_count), 0.0f);
  const double cutoff = profile.cutoff_hz;
  const double half_window = profile.num_zeros / (2.0 * cutoff);
  for (std::int64_t out_index = 0; out_index < output_count; ++out_index) {
    const double output_time =
        static_cast<double>(out_index) / profile.output_rate_hz;
    const std::int64_t first = static_cast<std::int64_t>(std::ceil(
        (output_time - half_window) * profile.input_rate_hz));
    const std::int64_t last = static_cast<std::int64_t>(std::floor(
        (output_time + half_window) * profile.input_rate_hz));
    double sum = 0.0;
    for (std::int64_t in_index = first; in_index <= last; ++in_index) {
      if (in_index < 0 || in_index >= static_cast<std::int64_t>(input.size()))
        continue;
      const double delta = static_cast<double>(in_index) /
                               profile.input_rate_hz - output_time;
      const double window = std::fabs(delta) < half_window
          ? 0.5 * (1.0 + std::cos(2.0 * kPi * cutoff /
                                  profile.num_zeros * delta))
          : 0.0;
      const double filter = delta == 0.0
          ? 2.0 * cutoff
          : std::sin(2.0 * kPi * cutoff * delta) / (kPi * delta);
      sum += static_cast<double>(input[static_cast<std::size_t>(in_index)]) *
             (filter * window / profile.input_rate_hz);
    }
    output[static_cast<std::size_t>(out_index)] = static_cast<float>(sum);
  }
  return output;
}

std::vector<float> ResampleWhole(const std::vector<float>& input,
                                 const ResamplerProfile& profile) {
  StreamResampler resampler;
  audio_test::CheckStatus(resampler.Reset(profile), AudioStatus::kOk, kTest,
                          "whole-input profile rejected");
  std::vector<float> output;
  audio_test::CheckStatus(resampler.Push(input.empty() ? nullptr : input.data(),
                                         input.size(), &output),
                          AudioStatus::kOk, kTest, "whole-input push failed");
  std::vector<float> tail;
  audio_test::CheckStatus(resampler.Finish(&tail), AudioStatus::kOk, kTest,
                          "whole-input finish failed");
  output.insert(output.end(), tail.begin(), tail.end());
  audio_test::Check(resampler.input_samples() == input.size() &&
                        resampler.output_samples() == output.size(),
                    kTest, "sample counters disagree with returned data");
  return output;
}

void CheckOracle(const std::vector<float>& actual,
                 const std::vector<float>& expected, double tolerance,
                 const char* context) {
  audio_test::Check(actual.size() == expected.size(), kTest,
                    "independent oracle output count mismatch");
  double maximum_error = 0.0;
  for (std::size_t i = 0; i < actual.size(); ++i) {
    const double error = std::fabs(static_cast<double>(actual[i]) - expected[i]);
    maximum_error = (std::max)(maximum_error, error);
  }
  if (maximum_error > tolerance) {
    std::cerr << "FAIL " << kTest << ": " << context
              << " max_abs_error=" << maximum_error
              << " tolerance=" << tolerance << '\n';
    std::exit(1);
  }
}

std::vector<float> ResampleChunked(const std::vector<float>& input,
                                   std::vector<std::size_t> chunk_sizes) {
  StreamResampler resampler;
  audio_test::CheckStatus(resampler.Reset(kProfile), AudioStatus::kOk, kTest,
                          "chunked profile rejected");
  std::vector<float> output;
  std::vector<float> piece;
  audio_test::CheckStatus(resampler.Push(nullptr, 0, &piece), AudioStatus::kOk,
                          kTest, "empty push rejected");
  audio_test::Check(piece.empty(), kTest, "empty push produced output");
  std::size_t offset = 0;
  for (std::size_t i = 0; i < chunk_sizes.size(); ++i) {
    const std::size_t count = (std::min)(chunk_sizes[i], input.size() - offset);
    audio_test::CheckStatus(resampler.Push(count == 0 ? nullptr : input.data() + offset,
                                           count, &piece),
                            AudioStatus::kOk, kTest, "chunk push failed");
    output.insert(output.end(), piece.begin(), piece.end());
    offset += count;
  }
  if (offset < input.size()) {
    audio_test::CheckStatus(resampler.Push(input.data() + offset,
                                           input.size() - offset, &piece),
                            AudioStatus::kOk, kTest, "final chunk push failed");
    output.insert(output.end(), piece.begin(), piece.end());
  }
  audio_test::Check(offset <= input.size(), kTest, "chunk generator overflowed input");
  audio_test::CheckStatus(resampler.Finish(&piece), AudioStatus::kOk, kTest,
                          "chunked finish failed");
  output.insert(output.end(), piece.begin(), piece.end());
  return output;
}
}  // namespace

int main() {
  const std::size_t lengths[] = {0, 1, 2, 17, 173, 773};
  for (std::size_t case_index = 0;
       case_index < sizeof(lengths) / sizeof(lengths[0]); ++case_index) {
    const std::size_t count = lengths[case_index];
    const std::vector<float> input = Signal(count, static_cast<int>(case_index % 4));
    const std::vector<float> whole = ResampleWhole(input, kProfile);
    const std::vector<float> oracle = IndependentDoubleSinc(input, kProfile);
    CheckOracle(whole, oracle, 2.0e-6, "double-precision windowed-sinc oracle");

    // Deterministic pseudo-random period boundaries are independent of the
    // implementation's buffering and preserve exact output concatenation.
    std::vector<std::size_t> chunks;
    std::uint32_t state = 0x9e3779b9U + static_cast<std::uint32_t>(count);
    std::size_t remaining = count;
    while (remaining != 0) {
      state = state * 1664525U + 1013904223U;
      const std::size_t chunk = 1U + (state % 37U);
      chunks.push_back(chunk);
      const std::size_t used = (std::min)(chunk, remaining);
      remaining -= used;
    }
    const std::vector<float> chunked = ResampleChunked(input, chunks);
    audio_test::Check(chunked == whole, kTest,
                      "arbitrary chunking changed any output float");
    const std::uint64_t expected_count =
        (static_cast<std::uint64_t>(count) * 16000U + 47999U) / 48000U;
    audio_test::Check(whole.size() == expected_count, kTest,
                      "EOF count is not ceil(N*Fout/Fin)");
  }

  // Empty epoch and short input exercise the delayed filter tail. Reset drops
  // that tail instead of flushing it into the next epoch.
  StreamResampler reset_test;
  audio_test::CheckStatus(reset_test.Reset(kProfile), AudioStatus::kOk, kTest,
                          "reset profile rejected");
  std::vector<float> discard;
  const std::vector<float> abandoned = Signal(29, 1);
  audio_test::CheckStatus(reset_test.Push(abandoned.data(), abandoned.size(),
                                          &discard),
                          AudioStatus::kOk, kTest, "pre-reset push failed");
  audio_test::CheckStatus(reset_test.Reset(kProfile), AudioStatus::kOk, kTest,
                          "second reset failed");
  const std::vector<float> fresh = Signal(81, 3);
  std::vector<float> after_reset;
  audio_test::CheckStatus(reset_test.Push(fresh.data(), fresh.size(),
                                          &after_reset),
                          AudioStatus::kOk, kTest, "post-reset push failed");
  std::vector<float> reset_tail;
  audio_test::CheckStatus(reset_test.Finish(&reset_tail), AudioStatus::kOk,
                          kTest, "post-reset finish failed");
  after_reset.insert(after_reset.end(), reset_tail.begin(), reset_tail.end());
  CheckOracle(after_reset, IndependentDoubleSinc(fresh, kProfile), 2.0e-6,
              "post-Reset independent oracle");

  StreamResampler status_test;
  audio_test::CheckStatus(status_test.Reset(kProfile), AudioStatus::kOk, kTest,
                          "status profile rejected");
  std::vector<float> unchanged(2, 17.0f);
  const float nonfinite[] = {0.25f, std::numeric_limits<float>::infinity()};
  audio_test::CheckStatus(status_test.Push(nonfinite, 2, &unchanged),
                          AudioStatus::kInvalidArgument, kTest,
                          "non-finite input accepted");
  audio_test::Check(unchanged == std::vector<float>(2, 17.0f) &&
                        status_test.input_samples() == 0 &&
                        status_test.output_samples() == 0,
                    kTest, "invalid input changed output or stream counters");
  audio_test::CheckStatus(status_test.Finish(&unchanged), AudioStatus::kOk,
                          kTest, "empty epoch finish failed");
  audio_test::Check(unchanged.empty(), kTest, "empty EOF emitted samples");
  unchanged.assign(1, 8.0f);
  audio_test::CheckStatus(status_test.Finish(&unchanged), AudioStatus::kOk,
                          kTest, "repeated finish failed");
  audio_test::Check(unchanged.empty(), kTest, "repeated finish returned tail twice");
  unchanged.assign(1, 9.0f);
  audio_test::CheckStatus(status_test.Push(nullptr, 0, &unchanged),
                          AudioStatus::kInvalidState, kTest,
                          "push after EOF accepted");
  audio_test::Check(unchanged.size() == 1 && unchanged[0] == 9.0f,
                    kTest, "failed post-EOF push modified output");

  const ResamplerProfile bad_cutoff = {48000, 16000, 8001.0f, 6};
  audio_test::CheckStatus(status_test.Reset(bad_cutoff),
                          AudioStatus::kInvalidArgument, kTest,
                          "unsafe Nyquist cutoff accepted");
  audio_test::CheckStatus(status_test.Push(nullptr, 0, &unchanged),
                          AudioStatus::kInvalidState, kTest,
                          "invalid profile left a usable stream");
  const ResamplerProfile unsupported_lcm = {
      std::numeric_limits<std::int32_t>::max(),
      std::numeric_limits<std::int32_t>::max() - 1, 1.0f, 1};
  audio_test::CheckStatus(status_test.Reset(unsupported_lcm),
                          AudioStatus::kUnsupported, kTest,
                          "unrepresentable phase table was not rejected");
  const ResamplerProfile inconsistent_float_floor = {48000, 16000, 375.0f, 7};
  audio_test::CheckStatus(status_test.Reset(inconsistent_float_floor),
                          AudioStatus::kUnsupported, kTest,
                          "float/double window tick disagreement was accepted");

  std::cout << "PASS M2.S03: 6 lengths, arbitrary splits, empty/short EOF, "
               "Reset drop-tail, finite/profile negatives, independent sinc oracle\n";
  return 0;
}
