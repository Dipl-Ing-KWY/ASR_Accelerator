#ifndef ASR_ACCELERATOR_PS_INCLUDE_ASR_WARM_IPC_H_
#define ASR_ACCELERATOR_PS_INCLUDE_ASR_WARM_IPC_H_

// Private AF_UNIX/SOCK_SEQPACKET protocol used by the CPU_ONLY warm runtime.
// A session is one packet carrying exactly three SCM_RIGHTS descriptors,
// followed by a one-byte FINISH or ABORT packet and a one-byte completion.

#include <cstddef>
#include <cstring>

#ifndef _WIN32
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#endif

namespace asr {
namespace warm_ipc {

static const char kSessionHello[] = "ASR_WARM_SESSION_V1";
static const char kReady = 'R';
static const char kFinish = 'F';
static const char kAbort = 'A';
static const char kSuccess = 'S';
static const char kFailure = 'E';
static const int kHandshakeTimeoutMs = 90000;
static const int kNoProgressTimeoutMs = 90000;

#ifndef _WIN32
inline bool Connect(const char* path, sockaddr_un* address, socklen_t* length) {
  if (!path || !*path || !address || !length) return false;
  const std::size_t size = std::strlen(path);
  if (size >= sizeof(address->sun_path)) return false;
  std::memset(address, 0, sizeof(*address));
  address->sun_family = AF_UNIX;
  std::memcpy(address->sun_path, path, size + 1);
  *length = static_cast<socklen_t>(offsetof(sockaddr_un, sun_path) + size + 1);
  return true;
}
#endif

}  // namespace warm_ipc
}  // namespace asr

#endif  // ASR_ACCELERATOR_PS_INCLUDE_ASR_WARM_IPC_H_
