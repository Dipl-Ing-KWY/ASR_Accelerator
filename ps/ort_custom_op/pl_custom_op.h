#pragma once

#include <cstdint>
#include <memory>
#include <onnxruntime_cxx_api.h>

// P1-003 host/ABI probe only; this is not the PL implementation.
// Keep Registration alive until all sessions AND session options that use it
// have been destroyed. ASR_POC_TRACE=1 emits successful invocation counts.
namespace asr_poc {
class Registration {
 public:
  explicit Registration(Ort::SessionOptions& options);
  ~Registration();
  Registration(const Registration&) = delete;
  Registration& operator=(const Registration&) = delete;

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

std::uint64_t GetComputeCount();
void ResetComputeCount();
}  // namespace asr_poc
