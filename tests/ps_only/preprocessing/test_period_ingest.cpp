#include "audio_test_support.h"

#include "period_ingest.h"

#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <utility>
#include <vector>

namespace {
using namespace asr::audio;
const char* const kTest = "M2.S01 PeriodIngest";

PeriodMetadata Metadata(std::uint64_t epoch, std::uint64_t sequence,
                        std::uint64_t first_index, std::uint32_t count,
                        std::uint32_t rate = 48000, std::uint8_t bits = 24,
                        std::uint32_t flags = 0) {
  PeriodMetadata result = {};
  result.epoch = epoch;
  result.sequence = sequence;
  result.first_sample_index = first_index;
  result.sample_count = count;
  result.sample_rate_hz = rate;
  result.flags = flags;
  result.valid_bits = bits;
  return result;
}

PeriodLease Lease(const PeriodMetadata& metadata,
                  const std::vector<std::uint8_t>& bytes,
                  int* release_count) {
  return PeriodLease(metadata, bytes.empty() ? nullptr : bytes.data(),
                     bytes.size(), [release_count]() { ++*release_count; });
}

void CheckOutput(const OwnedPcm& actual, const OwnedPcm& expected) {
  audio_test::Check(actual.metadata.epoch == expected.metadata.epoch &&
                        actual.metadata.sequence == expected.metadata.sequence &&
                        actual.metadata.first_sample_index ==
                            expected.metadata.first_sample_index &&
                        actual.metadata.sample_count ==
                            expected.metadata.sample_count &&
                        actual.metadata.sample_rate_hz ==
                            expected.metadata.sample_rate_hz &&
                        actual.metadata.flags == expected.metadata.flags &&
                        actual.metadata.valid_bits == expected.metadata.valid_bits &&
                        actual.bytes == expected.bytes,
                    kTest, "copied PCM or metadata mismatch");
}
}  // namespace

int main() {
  PeriodIngest ingest;
  audio_test::CheckStatus(ingest.Configure(42, 48000, 24), AudioStatus::kOk,
                          kTest, "valid configuration rejected");
  audio_test::CheckStatus(ingest.Configure(42, 0, 24),
                          AudioStatus::kInvalidArgument, kTest,
                          "zero sample rate accepted");
  audio_test::CheckStatus(ingest.Configure(42, 48000, 24), AudioStatus::kOk,
                          kTest, "reconfigure after invalid profile failed");

  std::vector<std::uint8_t> source = {1, 2, 3, 4, 5, 6, 7, 8,
                                      9, 10, 11, 12};
  const PeriodMetadata first = Metadata(42, 0, 0, 3);
  int first_releases = 0;
  OwnedPcm output = {};
  audio_test::CheckStatus(ingest.Consume(Lease(first, source, &first_releases),
                                        &output),
                          AudioStatus::kOk, kTest, "valid period rejected");
  audio_test::Check(first_releases == 1 && ingest.source_samples() == 3,
                    kTest, "successful lease was not released/committed once");
  source.assign(source.size(), 0xee);
  OwnedPcm expected = {};
  expected.metadata = first;
  expected.bytes = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12};
  CheckOutput(output, expected);

  // Each identity/format error releases its own lease exactly once, leaves the
  // prior output untouched, and invalidates this epoch until Configure.
  struct InvalidCase {
    PeriodMetadata metadata;
    std::vector<std::uint8_t> bytes;
    const char* description;
  };
  std::vector<InvalidCase> invalid;
  invalid.push_back({Metadata(42, 0, 0, 3), expected.bytes, "duplicate"});
  invalid.push_back({Metadata(42, 2, 3, 3), expected.bytes, "sequence gap"});
  invalid.push_back({Metadata(41, 1, 3, 3), expected.bytes, "stale epoch"});
  invalid.push_back({Metadata(42, 1, 3, 3, 44100), expected.bytes, "rate"});
  invalid.push_back({Metadata(42, 1, 3, 3, 48000, 16), expected.bytes, "width"});
  invalid.push_back({Metadata(42, 1, 3, 3, 48000, 24, 1), expected.bytes, "flags"});
  invalid.push_back({Metadata(42, 1, 3, 0), expected.bytes, "empty period"});
  invalid.push_back({Metadata(42, 1, 3, 3), std::vector<std::uint8_t>(11),
                     "byte count"});
  for (std::size_t i = 0; i < invalid.size(); ++i) {
    audio_test::CheckStatus(ingest.Configure(42, 48000, 24), AudioStatus::kOk,
                            kTest, "configure before negative case failed");
    // Establish a committed first period so sequence 0/index 0 is truly a
    // duplicate rather than merely the first legal transaction after reset.
    int baseline_releases = 0;
    std::vector<std::uint8_t> baseline_bytes = expected.bytes;
    audio_test::CheckStatus(ingest.Consume(
                                Lease(first, baseline_bytes, &baseline_releases),
                                &output),
                            AudioStatus::kOk, kTest,
                            "valid baseline before negative case failed");
    audio_test::Check(baseline_releases == 1 && ingest.source_samples() == 3,
                      kTest, "baseline lease/counter did not commit exactly once");
    OwnedPcm preserved = output;
    int releases = 0;
    const AudioStatus status = ingest.Consume(
        Lease(invalid[i].metadata, invalid[i].bytes, &releases), &output);
    audio_test::CheckStatus(status, AudioStatus::kDiscontinuity, kTest,
                            invalid[i].description);
    audio_test::Check(releases == 1 && ingest.source_samples() == 3,
                      kTest, "rejected period did not release once/preserve count");
    CheckOutput(output, preserved);
  }

  audio_test::CheckStatus(ingest.Configure(42, 48000, 24), AudioStatus::kOk,
                          kTest, "configure before null-output case failed");
  int null_output_releases = 0;
  audio_test::CheckStatus(ingest.Consume(
                              Lease(Metadata(42, 0, 0, 1),
                                    std::vector<std::uint8_t>(4),
                                    &null_output_releases),
                              nullptr),
                          AudioStatus::kInvalidArgument, kTest,
                          "null output accepted");
  audio_test::Check(null_output_releases == 1, kTest,
                    "null-output failure leaked lease");

  audio_test::CheckStatus(ingest.Configure(42, 48000, 24), AudioStatus::kOk,
                          kTest, "configure before invalid lease failed");
  PeriodLease invalid_lease;
  audio_test::CheckStatus(ingest.Consume(std::move(invalid_lease), &output),
                          AudioStatus::kInvalidArgument, kTest,
                          "empty lease accepted");

  // A successfully released provider buffer may be immediately reused.
  audio_test::CheckStatus(ingest.Configure(99, 48000, 24), AudioStatus::kOk,
                          kTest, "new epoch reconfigure failed");
  std::vector<std::uint8_t> reusable = {0x41, 0x42, 0x43, 0x44};
  int reuse_releases = 0;
  audio_test::CheckStatus(ingest.Consume(
                              Lease(Metadata(99, 0, 0, 1), reusable,
                                    &reuse_releases),
                              &output),
                          AudioStatus::kOk, kTest, "new epoch rejected");
  audio_test::Check(reuse_releases == 1 && output.bytes == reusable,
                    kTest, "new epoch did not copy before releasing lease");

  std::cout << "PASS M2.S01: sequence/epoch/format checks, owned copy, "
               "release-once and failure atomicity\n";
  return 0;
}
