#ifndef ASR_HOST_PROJECTION_BACKEND_H
#define ASR_HOST_PROJECTION_BACKEND_H
#include "asr_fixed_projection_backend.h"
#include <memory>
namespace asr {
namespace hal {
// Explicit offline backend: no device access or implicit fallback.
std::shared_ptr<fixed::Backend> make_host_projection_backend();
} // namespace hal
} // namespace asr
#endif
