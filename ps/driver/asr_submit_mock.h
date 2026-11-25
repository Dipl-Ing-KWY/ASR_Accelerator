#ifndef ASR_SUBMIT_MOCK_H
#define ASR_SUBMIT_MOCK_H

/* P3-002 portable C11 reference. Process-local, externally serialized calls.
 * This is an internal validation API, not the Linux UAPI or DMAEngine client.
 */
#include <stdint.h>

enum asr_mock_status {
    ASR_MOCK_OK = 0,
    ASR_MOCK_INVALID,
    ASR_MOCK_BUSY,
    ASR_MOCK_NO_SPACE,
    ASR_MOCK_WAIT_EXPIRED,
    ASR_MOCK_OFFLINE
};

enum asr_mock_terminal {
    ASR_MOCK_PENDING = 0,
    ASR_MOCK_SUCCESS,
    ASR_MOCK_FAILED,
    ASR_MOCK_CANCELLED,
    ASR_MOCK_ISOLATED
};

enum asr_mock_role { ASR_MOCK_TX = 1, ASR_MOCK_RX, ASR_MOCK_OUTPUT };

struct asr_mock;

struct asr_mock_caps {
    uint64_t pool_bytes;
    uint64_t staging_bytes;
    uint32_t buffer_slots;
    uint32_t max_works;
    uint32_t address_alignment;
    uint32_t max_tx_bytes;
    uint32_t max_rx_bytes;
};

struct asr_mock_buffer {
    uint32_t handle;
    uint32_t generation;
};

struct asr_mock_slice {
    struct asr_mock_buffer buffer;
    uint64_t offset;
    uint64_t length;
};

/* Row-major INT32 fixed projection. TX offsets are relative to the TX slice.
 * RX is reused, beginning at the start of the RX slice, for every work.
 */
struct asr_mock_work {
    uint64_t tx_offset;
    uint32_t tx_bytes;
    uint32_t rx_bytes;
    uint32_t m0;
    uint32_t n0;
    uint32_t m_valid;
    uint32_t n_valid;
};

struct asr_mock_table {
    uint8_t identity[32]; /* Trusted fixed deployment/table identity, opaque here. */
    uint32_t rows;
    uint32_t cols;
    uint32_t work_count;
    const struct asr_mock_work *works;
};

struct asr_mock_submit {
    uint8_t identity[32];
    uint32_t work_count;
    const struct asr_mock_work *works;
    struct asr_mock_slice tx;
    struct asr_mock_slice rx;
    struct asr_mock_slice output;
};

struct asr_mock_job_slices {
    struct asr_mock_slice tx;
    struct asr_mock_slice rx;
    struct asr_mock_slice output;
};

struct asr_mock_token {
    uint64_t sequence;
};

struct asr_mock_stats {
    uint64_t allocated_bytes;
    uint32_t allocated_buffers;
    uint64_t mapping_refs;
    uint32_t pinned_buffers;
    uint32_t isolated_buffers;
};

/* Copies and validates the trusted table. Returns NULL for invalid configuration
 * or host allocation failure. No hardware or payload memory is allocated.
 */
struct asr_mock *asr_mock_create(const struct asr_mock_caps *caps, const struct asr_mock_table *table);
/* Explicitly tears down a simulated instance and its metadata. */
void asr_mock_destroy(struct asr_mock *mock);

/* owner is a caller-supplied, unique, nonzero file-context identifier. */
enum asr_mock_status asr_mock_alloc(struct asr_mock *mock, uint64_t owner, enum asr_mock_role role,
                                    uint64_t bytes, struct asr_mock_buffer *buffer);
enum asr_mock_status asr_mock_map(struct asr_mock *mock, uint64_t owner, struct asr_mock_buffer buffer);
enum asr_mock_status asr_mock_unmap(struct asr_mock *mock, uint64_t owner,
                                    struct asr_mock_buffer buffer);
enum asr_mock_status asr_mock_release(struct asr_mock *mock, uint64_t owner,
                                      struct asr_mock_buffer buffer);
/* Caller revokes this owner ID after close. Close retains mapped/pinned buffers
 * and requests cancellation for its live job.
 */
void asr_mock_close(struct asr_mock *mock, uint64_t owner);

/* All three roles require distinct managed buffers. Failed submit leaves prior
 * token/state and allocation refs intact. The fixed plan is snapshotted.
 */
enum asr_mock_status asr_mock_submit(struct asr_mock *mock, uint64_t owner,
                                     const struct asr_mock_submit *request,
                                     struct asr_mock_token *token);
enum asr_mock_status asr_mock_job_work(const struct asr_mock *mock, uint64_t owner,
                                       struct asr_mock_token token, uint32_t index,
                                       struct asr_mock_work *work);
enum asr_mock_status asr_mock_job_slices(const struct asr_mock *mock, uint64_t owner,
                                         struct asr_mock_token token,
                                         struct asr_mock_job_slices *slices);
/* A nonblocking observation of the result at the wait deadline. An active job
 * yields WAIT_EXPIRED, without releasing references or changing the job.
 * The current terminal stays observable until the next accepted submit.
 */
enum asr_mock_status asr_mock_wait(struct asr_mock *mock, uint64_t owner, struct asr_mock_token token,
                                   enum asr_mock_terminal *terminal);
enum asr_mock_status asr_mock_cancel(struct asr_mock *mock, uint64_t owner, struct asr_mock_token token);
/* Injects an already-adjudicated completion fact from the mock backend.
 * SUCCESS/FAILED prove the device is finished, ISOLATED means stop unproved.
 * A cancel request supersedes SUCCESS; FAILED and ISOLATED take precedence.
 */
enum asr_mock_status asr_mock_complete(struct asr_mock *mock, struct asr_mock_token token,
                                       enum asr_mock_terminal fact);
/* Role eligibility only. A mapping is required. RX is private and OUTPUT
 * never user-writable. An observed SUCCESS permits reading only the validated
 * output slice, as recorded by job_slices. Active pins block CPU access.
 */
enum asr_mock_status asr_mock_cpu_access(const struct asr_mock *mock, uint64_t owner,
                                         struct asr_mock_buffer buffer, int write);
void asr_mock_get_stats(const struct asr_mock *mock, struct asr_mock_stats *stats);

#endif
