P7-002 Conv1 Linux HAL focused verification

Status: PASS for the Linux userspace HAL branches exercised with a GNU ld wrapped ioctl/open/close backend. No physical device/board claim.

Snapshot: base git HEAD 3193c98450300d4c79fd40508d4539dd7106a7bf plus the concurrently present working-tree patch. This agent edited no functional source; the SHA-256 entries below bind the exact relevant files used by this run. Generated profile: build/board/conv1-profile-r2/hal_projection_tables.inc. Candidate schedule SHA-256 observed at runtime: 6cdb07c05c254dc467504c8623706b8f34eba40683e066431b3aded6e2d34fe1.

Independent expectations from docs/spec/implementation/M3_POINTWISE_CONV_GEMM_CANDIDATE.md, section “16×16 Conv1 原生板测合同”: 38 bands × 24 works; any band error/cancellation stops later submits and discards aggregate; complete success publishes one 933,888-byte INT32 tensor in global NCHW order. The Linux ioctl wrapper fabricates each tile independently from the expected global coordinate (m*1000+n), so the successful comparison checks all 608×384 values, not only size or a shared expected implementation path.

Acceptance statuses:
- PASS: success path issued 38 ioctls, completed 912 works, output size 933,888 bytes, and every [m,n] output matched the coordinate-coded expected value.
- PASS: second-band EIO returned error/raw errno EIO, stopped at 2 ioctls, preserved completed count 24, and returned no aggregate.
- PASS: final-band EIO returned error/raw errno EIO, stopped at 38 ioctls, preserved completed count 888, and returned no aggregate.
- PASS: cancellation triggered inside the successful return path of band 37 was observed before aggregation; exactly 38 ioctls, cancelled status, no aggregate. This also shows no post-final extra band.
- NOT_RUN: real /dev/asr-projection-exec, DMA/M6, board hardware, Custom Op commit/publication behavior.

Actual guest command (Ubuntu Linux guest reached over SSH localhost:22422):
`g++ -std=c++11 -Wall -Wextra -Werror -DASR_POINTWISE_CONV1 -I. -pthread conv1_hal_negative_test.cc job_planner.cc linux_projection_backend.cc -Wl,--wrap=open -Wl,--wrap=open64 -Wl,--wrap=ioctl -Wl,--wrap=close -o conv1_hal_negative_test && ./conv1_hal_negative_test`
Exit code: 0. Complete stdout/stderr: full.log. The complete temporary harness is conv1_hal_negative_test.cc.

Evidence files: full.log, conv1_hal_negative_test.cc. Full source snapshot hashes:
- docs/spec/implementation/M3_POINTWISE_CONV_GEMM_CANDIDATE.md SHA-256 59a13e49128a11f01816308a40012d82a1fa8a9b708269c707a240baafb406cd
- ps/pl_hal/job_planner.cc SHA-256 aca517e5ed110e1025d9a563b998facb5b85de33c8967208eace01ef8f5a9187
- build/conv1_hal_negative_test.cc SHA-256 3478132916d4154c4e7d9aa74c5eaa39cfa6f9cbea11e4b60bd67b2d5508ba3f
- ps/include/asr_projection_exec_uapi.h SHA-256 900686a08191e25a3b5437ffb53ba7e817c47b192e1005a4cf6dc33901b5a75f
- build/board/conv1-profile-r2/hal_projection_tables.inc SHA-256 a37821f6ddb1d5c234de6c66ff05cc4499848a9db2f08a76806fc5f37e86d969
- ps/pl_hal/linux_projection_backend.cc SHA-256 4bd2a1cd5c77f42c301b1c99c4c8afbf18d67a47735de7be6d35a7030618b375
- ps/pl_hal/job_planner.h SHA-256 ecae1b9807a25dd07d5ce0952ac37b360ab310b6ea83c77550f9efccaa44578e

