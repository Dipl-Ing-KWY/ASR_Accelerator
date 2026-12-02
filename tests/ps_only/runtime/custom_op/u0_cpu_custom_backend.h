#ifndef ASR_U0_CPU_CUSTOM_BACKEND_H
#define ASR_U0_CPU_CUSTOM_BACKEND_H

#include "asr_fixed_projection_backend.h"
#include "job_planner.h"

#include <onnxruntime_cxx_api.h>

#include <array>
#include <atomic>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace asr { namespace test {

// Test-only adapter that executes the raw U8 A/Za boundary with the frozen
// one-node ARM ORT sessions. It deliberately refuses the packed-job Backend
// entry point, so this measurement cannot silently become scalar OFFLINE_FIXED.
class U0CpuCustomBackend final : public fixed::Backend {
 public:
  U0CpuCustomBackend(const std::string& out_model,
                     const std::string& ffn3_model,
                     const std::string& optimized_dir,
                     int intra_op_threads);
  ~U0CpuCustomBackend() override;

  std::vector<std::int32_t> RunRaw(hal::Projection projection,
                                  const hal::MatrixInputs& input);
  fixed::BackendResult execute(const hal::PreparedJob&,
                               const fixed::CallIdentity&,
                               const fixed::RunContext&) override;

  std::uint64_t calls(hal::Projection projection) const;
  std::uint64_t nanoseconds(hal::Projection projection) const;
  bool verify_first_;

 private:
  struct ProjectionSession;
  Ort::Env env_;
  std::unique_ptr<ProjectionSession> out_;
  std::unique_ptr<ProjectionSession> ffn3_;
};

} }  // namespace asr::test

#endif
