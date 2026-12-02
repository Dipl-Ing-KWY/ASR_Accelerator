#include "host_projection_backend.h"

#include <stdexcept>

namespace asr { namespace hal {

std::shared_ptr<fixed::Backend> make_host_projection_backend() {
  throw std::logic_error("OFFLINE_FIXED scalar host backend disabled in U0 CPU_CUSTOM probe");
}

} }  // namespace asr::hal
