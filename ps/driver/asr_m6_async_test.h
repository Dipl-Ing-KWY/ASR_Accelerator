/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_M6_ASYNC_TEST_H
#define ASR_M6_ASYNC_TEST_H

/* Test-only ABI: not part of the production staging UAPI. */
#include <linux/ioctl.h>
#include <linux/types.h>

#define ASR_M6_ASYNC_VERSION 1u
#define ASR_M6_ASYNC_MAGIC 0xb8

enum asr_m6_async_scenario {
  ASR_M6_ASYNC_SCENARIO_NORMAL = 1,
  ASR_M6_ASYNC_SCENARIO_CLOSE_RX_ARMED = 2,
  ASR_M6_ASYNC_SCENARIO_CANCEL_AFTER_START = 3,
  ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY = 4,
  ASR_M6_ASYNC_SCENARIO_SUPERVISOR_OFFLINE = 5,
};
#define ASR_M6_ASYNC_GATE_RX_ARM 1u
#define ASR_M6_ASYNC_GATE_POST_START 2u
#define ASR_M6_ASYNC_GATE_EVENT_DELIVERY 4u
#define ASR_M6_ASYNC_GATE_RECOVERY 8u
#define ASR_M6_ASYNC_M_ACCEPTED 1u
#define ASR_M6_ASYNC_M_RX_ARMED 2u
#define ASR_M6_ASYNC_M_START_SEEN 4u
#define ASR_M6_ASYNC_M_TX_ISSUED 8u
#define ASR_M6_ASYNC_M_CALLBACKS_CAPTURED 16u
#define ASR_M6_ASYNC_M_OWNER_RELEASED 32u
#define ASR_M6_ASYNC_M_RECOVERY_ENTERED 64u
#define ASR_M6_ASYNC_M_DMA_STOPPED 128u
#define ASR_M6_ASYNC_M_LOCAL_RESET 256u
#define ASR_M6_ASYNC_M_OFFLINE 512u
#define ASR_M6_ASYNC_M_RESOURCES_FREED 1024u
#define ASR_M6_ASYNC_M_PUBLISHED 2048u

struct asr_m6_async_start {
  __u32 size, version, scenario, flags;
  __aligned_u64 token;
};
struct asr_m6_async_token {
  __u32 size, version;
  __aligned_u64 token;
};
struct asr_m6_async_gate {
  __u32 size, version;
  __aligned_u64 token;
  __u32 mask, reserved;
};
struct asr_m6_async_status {
  __u32 size, version;
  __aligned_u64 token, epoch, change_seq, tx_cookie, rx_cookie, late_events,
      stale_events, duplicate_events, conflicting_events, job_deadline_ns,
      recovery_deadline_ns, observed_now_ns;
  __u32 scenario, phase, result, reason;
  __u32 first_trigger, work_seq, host_tag, work_count;
  __u32 completed_works, received_mask, captured_mask, pending_mask;
  __u32 milestones, gate_mask, proof_bits, publication_count;
  __u32 owner_closed, output_valid, output_consumable, release_allowed;
  __u32 device_offline, starts_issued, tx_issued, rx_armed;
  __u32 pl_irqs, buffers_live, buffer_bytes_live, guard_failures;
  __u32 cleanup_done, owner_refs, callback_refs, irq_refs;
  __u32 executor_refs, recovery_refs, timer_refs, envelope_refs;
  __u32 module_pins, callbacks_seen_tx, callbacks_seen_rx, irq_snapshots;
  __u32 auto_gate_opens, reset_count, provider_reacquires, context_refs;
  __u32 buffers_reusable, reserved;
};

#define ASR_M6_ASYNC_IOC_START _IOWR(ASR_M6_ASYNC_MAGIC, 0, struct asr_m6_async_start)
#define ASR_M6_ASYNC_IOC_QUERY _IOWR(ASR_M6_ASYNC_MAGIC, 1, struct asr_m6_async_status)
#define ASR_M6_ASYNC_IOC_CANCEL _IOW(ASR_M6_ASYNC_MAGIC, 2, struct asr_m6_async_token)
#define ASR_M6_ASYNC_IOC_OPEN_GATE _IOW(ASR_M6_ASYNC_MAGIC, 3, struct asr_m6_async_gate)

#endif
