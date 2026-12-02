#ifndef ASR_ACCELERATOR_PS_APP_RUNTIME_SHERPA_ADAPTER_H_
#define ASR_ACCELERATOR_PS_APP_RUNTIME_SHERPA_ADAPTER_H_

#include "asr_fixed_projection_backend.h"
#include "inference_worker.h"

#include <memory>
#include <string>

namespace asr {
namespace runtime {

std::unique_ptr<InferenceBackend> make_sherpa_backend(
    const std::string& model, const std::string& tokens,
    std::shared_ptr<fixed::Backend> projection_backend);

// Construct model/ORT state without creating an OnlineStream. The warm server
// uses this before publishing its socket as ready.
bool prepare_sherpa_backend(InferenceBackend* backend);

}  // namespace runtime
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_APP_RUNTIME_SHERPA_ADAPTER_H_
