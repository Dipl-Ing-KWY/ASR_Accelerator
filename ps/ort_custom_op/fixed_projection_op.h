#ifndef ASR_FIXED_PROJECTION_OP_H
#define ASR_FIXED_PROJECTION_OP_H
#include "asr_fixed_projection_backend.h"
#include <functional>
#include <memory>
#include <onnxruntime_cxx_api.h>

namespace asr {
namespace fixed {
// Registration must outlive its session options and all associated sessions.
// A run_with_context callback synchronously executes the associated ORT session
// Run and must return only after that Run (including its Compute callbacks) ends.
class Registration {
public:
    Registration(Ort::SessionOptions &, std::shared_ptr<Backend>);
    Registration(Ort::SessionOptions &, std::shared_ptr<Backend>, bool enable_ffn3_next);
    Registration(Ort::SessionOptions &, std::shared_ptr<Backend>, bool enable_ffn3_next,
                 bool enable_ffn_batch);
    ~Registration();
    Registration(const Registration &) = delete;
    Registration &operator=(const Registration &) = delete;
    void begin_run(std::shared_ptr<RunContext>);
    void end_run();
    // Binds context for one synchronous Run, then unbinds it on return or throw.
    // The callback must not start asynchronous work, change this binding, or
    // consume an output until this method returns normally.
    void run_with_context(std::shared_ptr<RunContext>, const std::function<void()> &);
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
} // namespace fixed
} // namespace asr
#endif
