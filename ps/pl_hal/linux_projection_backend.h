#ifndef ASR_LINUX_PROJECTION_BACKEND_H
#define ASR_LINUX_PROJECTION_BACKEND_H

#include "asr_fixed_projection_backend.h"
#include <memory>

namespace asr {
namespace hal {

// Explicit synchronous PL backend. The factory opens and owns one exclusive
// /dev/asr-projection-exec file description for the backend lifetime.
std::shared_ptr<fixed::Backend> make_linux_projection_backend();

} // namespace hal
} // namespace asr

#endif
