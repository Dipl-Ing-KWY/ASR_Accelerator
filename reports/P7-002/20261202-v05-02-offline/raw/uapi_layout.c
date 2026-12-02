#include <stddef.h>
#include "asr_projection_exec_uapi.h"
_Static_assert(sizeof(struct asr_projection_exec_request) == 40, "base size");
_Static_assert(offsetof(struct asr_projection_exec_request, tx_ptr) == 0, "TX address");
_Static_assert(offsetof(struct asr_projection_exec_request, rx_ptr) == 8, "RX address");
_Static_assert(offsetof(struct asr_projection_exec_request, projection) == 16, "projection");
_Static_assert(offsetof(struct asr_projection_exec_request, tx_bytes) == 20, "TX bytes");
_Static_assert(offsetof(struct asr_projection_exec_request, rx_bytes) == 24, "RX bytes");
_Static_assert(offsetof(struct asr_projection_exec_request, completed_works) == 28, "works");
_Static_assert(offsetof(struct asr_projection_exec_request, job_id) == 32, "job id");
_Static_assert(sizeof(struct asr_projection_exec_u3_request) == 48, "group size");
_Static_assert(offsetof(struct asr_projection_exec_u3_request, cancel_ptr) == 40, "cancel ptr");
_Static_assert(ASR_PROJECTION_EXEC_RUN == 0xc0285020, "T5 opcode");
_Static_assert(ASR_PROJECTION_EXEC_CONV1_BATCH == 0xc0305021, "Conv1 opcode");
_Static_assert(ASR_PROJECTION_EXEC_U3_RUN == 0xc0305022, "BTT19 opcode");
