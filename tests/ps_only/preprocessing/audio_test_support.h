#ifndef ASR_ACCELERATOR_TESTS_AUDIO_TEST_SUPPORT_H_
#define ASR_ACCELERATOR_TESTS_AUDIO_TEST_SUPPORT_H_

#include "audio_types.h"

#include <cstdlib>
#include <iostream>

namespace audio_test {

inline void Check(bool condition, const char* test, const char* message) {
  if (!condition) {
    std::cerr << "FAIL " << test << ": " << message << '\n';
    std::exit(1);
  }
}

inline const char* StatusName(asr::audio::AudioStatus status) {
  using asr::audio::AudioStatus;
  switch (status) {
    case AudioStatus::kOk: return "kOk";
    case AudioStatus::kEmpty: return "kEmpty";
    case AudioStatus::kFull: return "kFull";
    case AudioStatus::kInvalidArgument: return "kInvalidArgument";
    case AudioStatus::kInvalidState: return "kInvalidState";
    case AudioStatus::kDiscontinuity: return "kDiscontinuity";
    case AudioStatus::kStale: return "kStale";
    case AudioStatus::kClosed: return "kClosed";
    case AudioStatus::kNoMemory: return "kNoMemory";
    case AudioStatus::kUnsupported: return "kUnsupported";
    case AudioStatus::kIoError: return "kIoError";
    case AudioStatus::kTimeout: return "kTimeout";
  }
  return "unknown";
}

inline void CheckStatus(asr::audio::AudioStatus actual,
                        asr::audio::AudioStatus expected,
                        const char* test, const char* message) {
  if (actual != expected) {
    std::cerr << "FAIL " << test << ": " << message << " (expected "
              << StatusName(expected) << ", got " << StatusName(actual)
              << ")\n";
    std::exit(1);
  }
}

}  // namespace audio_test

#endif  // ASR_ACCELERATOR_TESTS_AUDIO_TEST_SUPPORT_H_
