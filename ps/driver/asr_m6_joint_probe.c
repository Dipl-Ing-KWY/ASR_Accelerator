// SPDX-License-Identifier: GPL-2.0
/* P3-004 test-only DMAEngine transport probe; no production UAPI. */
#include <linux/completion.h>
#include <linux/interrupt.h>
#include <linux/ioport.h>
#include <linux/of_irq.h>
#include <linux/ktime.h>
#include <linux/spinlock.h>
#include <linux/string.h>
#include "asr_m6_control_generated.h"
#ifdef ASR_BTT19_GROUP_EXEC
#include <linux/clk.h>
#include <linux/workqueue.h>
#include "asr_btt19_board_generated.h"
#include "asr_btt19_groups_generated.h"
#define ASR_M6_JOINT_DMA_BASE ASR_BTT19_DMA_BASE
#define ASR_M6_JOINT_M6_BASE ASR_BTT19_M6_BASE
#define ASR_M6_JOINT_GPIO_BASE ASR_BTT19_GPIO_BASE
#define ASR_M6_JOINT_WINDOW_BYTES ASR_BTT19_WINDOW_BYTES
#define ASR_M6_JOINT_BTT_BITS ASR_BTT19_BTT_BITS
#define ASR_M6_JOINT_FIXTURE_ID ASR_BTT19_USERID
#define ASR_M6_JOINT_GPIO_RESET 0x00u
#define ASR_M6_JOINT_GPIO_STATUS 0x08u
#define ASR_M6_JOINT_RESET_BIT 1u
#else
#include "asr_m6_joint_board_generated.h"
#endif
#ifndef ASR_M6_JOINT_BTT_BITS
#define ASR_M6_JOINT_BTT_BITS 16u
#endif
#ifdef ASR_PROJECTION_REPLAY
#include "asr_projection_replay_vectors_generated.h"
#include <linux/build_bug.h>
#include <linux/firmware.h>
#include <linux/slab.h>
#include <linux/vmalloc.h>
#define ASR_P4_REPLAY_SHA256_SOURCE_SHA256 "09ad1c8a9821eb3f620867c350765943e5b3f97d34f5e1c073dea7e9e2e0ad9c"
void asr_p4_replay_sha256(const u8 *data, unsigned int len, u8 *out);
#if ASR_M6_JOINT_BTT_BITS == 17u
#define REPLAY_OUT_TX_BYTES 77832u
#define REPLAY_FFN3_TX_BYTES 20488u
#define REPLAY_RX_BYTES 1024u
static_assert(ASR_M6_JOINT_FIXTURE_ID == 0xf6001000u, "16x16 replay fixture identity changed");
#else
#define REPLAY_OUT_TX_BYTES 38920u
#define REPLAY_FFN3_TX_BYTES 10248u
#define REPLAY_RX_BYTES 256u
#endif
static_assert(ASR_M6_WORK_OUT_0_BLOCK_ID == 1u, "P4 OUT block identity changed");
static_assert(ASR_M6_WORK_OUT_0_SHAPE_ID == 1u, "P4 OUT shape identity changed");
static_assert(ASR_M6_WORK_OUT_0_WORK_ID == 0u, "P4 OUT work identity changed");
static_assert(ASR_M6_WORK_OUT_0_EXPECT_IN_BYTES == REPLAY_OUT_TX_BYTES, "P4 OUT input length changed");
static_assert(ASR_M6_WORK_OUT_0_EXPECT_OUT_BYTES == REPLAY_RX_BYTES, "P4 OUT result length changed");
static_assert(ASR_M6_WORK_FFN3_0_BLOCK_ID == 2u, "P4 FFN3 block identity changed");
static_assert(ASR_M6_WORK_FFN3_0_SHAPE_ID == 1u, "P4 FFN3 shape identity changed");
static_assert(ASR_M6_WORK_FFN3_0_WORK_ID == 0u, "P4 FFN3 work identity changed");
static_assert(ASR_M6_WORK_FFN3_0_EXPECT_IN_BYTES == REPLAY_FFN3_TX_BYTES, "P4 FFN3 input length changed");
static_assert(ASR_M6_WORK_FFN3_0_EXPECT_OUT_BYTES == REPLAY_RX_BYTES, "P4 FFN3 result length changed");
static_assert(ASR_P4_OUT_TX_BYTES == REPLAY_OUT_TX_BYTES && ASR_P4_OUT_GOLD_BYTES == REPLAY_RX_BYTES, "P4 OUT vector lengths changed");
static_assert(ASR_P4_FFN3_TX_BYTES == REPLAY_FFN3_TX_BYTES && ASR_P4_FFN3_GOLD_BYTES == REPLAY_RX_BYTES, "P4 FFN3 vector lengths changed");
static_assert(ASR_P4_OUT_TX_OFFSET == 0u, "P4 OUT TX offset changed");
static_assert(ASR_P4_OUT_TX_OFFSET + ASR_P4_OUT_TX_BYTES == ASR_P4_OUT_GOLD_OFFSET, "P4 OUT TX/GOLD layout mismatch");
static_assert(ASR_P4_OUT_GOLD_OFFSET + ASR_P4_OUT_GOLD_BYTES == ASR_P4_FFN3_TX_OFFSET, "P4 OUT/FFN3 layout mismatch");
static_assert(ASR_P4_FFN3_TX_OFFSET + ASR_P4_FFN3_TX_BYTES == ASR_P4_FFN3_GOLD_OFFSET, "P4 FFN3 TX/GOLD layout mismatch");
static_assert(ASR_P4_FFN3_GOLD_OFFSET + ASR_P4_FFN3_GOLD_BYTES == ASR_P4_REPLAY_FW_BYTES, "P4 firmware size mismatch");
#endif
#ifdef ASR_PROJECTION_FULL_REPLAY
#include <linux/build_bug.h>
#include <linux/firmware.h>
#include <linux/slab.h>
#ifdef ASR_PROJECTION_EXEC
#include <linux/capability.h>
#include <linux/miscdevice.h>
#include <linux/mutex.h>
#include <linux/uaccess.h>
#include <linux/vmalloc.h>
#include "asr_projection_exec_uapi.h"
#endif
#define ASR_P4_FULL_REPLAY_SHA256_SOURCE_SHA256 "09ad1c8a9821eb3f620867c350765943e5b3f97d34f5e1c073dea7e9e2e0ad9c"
void asr_p4_full_replay_sha256(const u8 *data, unsigned int len, u8 *out);
struct asr_full_replay_record {
	u32 block, shape, work, in_len, out_len;
	u32 tx_offset, golden_offset, m0, n0, m_valid, n_valid;
	u32 cache_cmd, job_last;
};
#include "asr_projection_full_replay_vectors_generated.h"
#ifndef ASR_P4_FULL_ARRAY_SIDE
/* Legacy frozen 8x8 headers predate the table profile metadata. */
#if ASR_M6_JOINT_BTT_BITS == 16u
#define ASR_P4_FULL_ARRAY_SIDE 8u
#define ASR_P4_FULL_M_ROWS 32u
#define ASR_P4_FULL_N_COLS 192u
#define ASR_P4_FULL_TILE_BYTES 256u
#define ASR_P4_FULL_OUT_K 2432u
#define ASR_P4_FULL_FFN3_K 640u
#else
#error "16x16 full replay requires generated table profile metadata"
#endif
#endif
#if ASR_P4_FULL_ARRAY_SIDE == 8u
#define ASR_P4_FULL_EXPECT_WORKS 96u
#define ASR_P4_FULL_EXPECT_TILE_BYTES 256u
#define ASR_P4_FULL_EXPECT_OUT_TX_BYTES 38920u
#define ASR_P4_FULL_EXPECT_FFN3_TX_BYTES 10248u
#define ASR_P4_FULL_EXPECT_M_VALID 8u
#define ASR_P4_FULL_EXPECT_N_VALID 8u
static_assert(ASR_M6_JOINT_BTT_BITS == 16u, "legacy full replay requires 16-bit BTT");
#elif ASR_P4_FULL_ARRAY_SIDE == 16u
#define ASR_P4_FULL_EXPECT_WORKS 24u
#define ASR_P4_FULL_EXPECT_TILE_BYTES 1024u
#define ASR_P4_FULL_EXPECT_OUT_TX_BYTES 77832u
#define ASR_P4_FULL_EXPECT_FFN3_TX_BYTES 20488u
#define ASR_P4_FULL_EXPECT_M_VALID 16u
#define ASR_P4_FULL_EXPECT_N_VALID 16u
#ifdef ASR_BTT19_GROUP_EXEC
static_assert(ASR_M6_JOINT_BTT_BITS == 19u, "BTT19 length width changed");
static_assert(ASR_M6_JOINT_FIXTURE_ID == 0xf6060400u, "BTT19 fixture identity changed");
static_assert(ASR_M6_ABI_VERSION == 0x80000004u, "BTT19 M6 ABI identity changed");
static_assert(ASR_M6_BUILD_ID == 0xf6060002u, "BTT19 M6 build identity changed");
static_assert(ASR_M6_CONFIG_ID == 0xf6060401u, "BTT19 M6 config identity changed");
static_assert(sizeof(struct asr_projection_exec_request) == 40);
static_assert(sizeof(struct asr_projection_exec_u3_request) == 48);
static_assert(offsetof(struct asr_projection_exec_u3_request, cancel_ptr) == 40);
#if !defined(ASR_P4_FULL_T5_PANEL_CACHE) || defined(ASR_U1_EXACT_TX_SLOTS) || defined(ASR_P4_FULL_CONV1_WORK_COUNT)
#error "BTT19 requires compact T5 source records and its own group DMA buffer"
#endif
#else
static_assert(ASR_M6_JOINT_BTT_BITS == 17u, "16x16 full replay requires 17-bit BTT");
#ifdef ASR_P4_FULL_CONV1_WORK_COUNT
static_assert(ASR_M6_JOINT_FIXTURE_ID == 0xf7001000u, "native Conv1 fixture identity changed");
static_assert(ASR_M6_BUILD_ID == 0xf7000011u, "native Conv1 M6 build identity changed");
static_assert(ASR_M6_CONFIG_ID == 0xf7000311u, "native Conv1 M6 config identity changed");
#else
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
static_assert(ASR_M6_JOINT_FIXTURE_ID == 0xf6051000u, "T5 panel-cache fixture identity changed");
static_assert(ASR_M6_ABI_VERSION == 0x80000002u, "T5 M6 ABI identity changed");
static_assert(ASR_M6_BUILD_ID == 0xf6050001u, "T5 M6 build identity changed");
static_assert(ASR_M6_CONFIG_ID == 0xf6050301u, "T5 M6 config identity changed");
#else
static_assert(ASR_M6_JOINT_FIXTURE_ID == 0xf6001000u, "16x16 replay fixture identity changed");
#endif
#endif
#endif
#else
#error "unsupported generated full replay array profile"
#endif
#define ASR_P4_FULL_EXPECT_AGGREGATE_BYTES (ASR_P4_FULL_M_ROWS * ASR_P4_FULL_N_COLS * 4u)
#ifdef ASR_PROJECTION_EXEC
/* The ioctl buffer remains the full 32x192 INT32 aggregate for both profiles. */
#define ASR_P4_EXEC_WORK_COUNT ASR_P4_FULL_EXPECT_WORKS
#define ASR_P4_EXEC_TILE_BYTES ASR_P4_FULL_EXPECT_TILE_BYTES
static_assert(ASR_P4_FULL_EXPECT_AGGREGATE_BYTES == ASR_PROJECTION_EXEC_RX_BYTES,
	"runtime aggregate size changed; preserve the ioctl ABI");
#endif
static_assert(ASR_P4_FULL_M_ROWS == 32u && ASR_P4_FULL_N_COLS == 192u,
	"full replay projection dimensions changed");
static_assert(ASR_P4_FULL_TILE_BYTES == ASR_P4_FULL_EXPECT_TILE_BYTES,
	"full replay tile size does not match generated array profile");
static_assert(ASR_P4_FULL_OUT_K == 2432u && ASR_P4_FULL_FFN3_K == 640u,
	"full replay K dimensions changed");
#ifndef ASR_BTT19_GROUP_EXEC
static_assert(ASR_M6_WORK_OUT_0_BLOCK_ID == 1u && ASR_M6_WORK_OUT_0_SHAPE_ID == 1u,
	"full replay OUT identity changed");
static_assert(ASR_M6_WORK_OUT_0_EXPECT_IN_BYTES == ASR_P4_FULL_EXPECT_OUT_TX_BYTES &&
	ASR_M6_WORK_OUT_0_EXPECT_OUT_BYTES == ASR_P4_FULL_EXPECT_TILE_BYTES,
	"full replay OUT M6 profile changed");
static_assert(ASR_M6_WORK_FFN3_0_BLOCK_ID == 2u && ASR_M6_WORK_FFN3_0_SHAPE_ID == 1u,
	"full replay FFN3 identity changed");
static_assert(ASR_M6_WORK_FFN3_0_EXPECT_IN_BYTES == ASR_P4_FULL_EXPECT_FFN3_TX_BYTES &&
	ASR_M6_WORK_FFN3_0_EXPECT_OUT_BYTES == ASR_P4_FULL_EXPECT_TILE_BYTES,
	"full replay FFN3 M6 profile changed");
#endif
static_assert(ASR_P4_FULL_OUT_WORK_COUNT == ASR_P4_FULL_EXPECT_WORKS &&
	ASR_P4_FULL_FFN3_WORK_COUNT == ASR_P4_FULL_EXPECT_WORKS,
	"full replay record count changed");
#ifdef ASR_PROJECTION_EXEC
#ifdef ASR_P4_FULL_CONV1_WORK_COUNT
#if ASR_P4_FULL_ARRAY_SIDE != 16u
#error "native Conv1 records require the 16x16 full replay profile"
#endif
static_assert(ASR_PROJECTION_EXEC_CONV1 == 174u, "native Conv1 projection ID changed");
static_assert(ASR_P4_FULL_CONV1_WORK_COUNT == 24u, "native Conv1 work count changed");
static_assert(ASR_P4_FULL_EXPECT_TILE_BYTES == 1024u, "native Conv1 output tile changed");
#endif
#ifndef ASR_P4_FULL_CONV1_WORK_COUNT
#define ASR_P4_FULL_CONV1_WORK_COUNT 0u
#define ASR_P4_FULL_CONV1_SUPPORTED 0u
#else
#define ASR_P4_FULL_CONV1_SUPPORTED 1u
#endif
#endif
#endif
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/dmaengine.h>
#include <linux/dma-mapping.h>
#include <linux/err.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/string.h>
#include <linux/utsname.h>

#define BASE ASR_M6_JOINT_DMA_BASE
#define SIZE ASR_M6_JOINT_WINDOW_BYTES
#define TX_CR 0x00
#define TX_SR 0x04
#define RX_CR 0x30
#define RX_SR 0x34
#define RX_ADDR 0x48
#define RX_LEN 0x58
#define CR_RUN BIT(0)
#define CR_RESET BIT(2)
#define SR_HALTED BIT(0)
#define SR_IDLE BIT(1)
#define SR_SG BIT(3)
#define SR_ERRORS 0x770
#define GUARD 8
#define MAX_LEN 4096
#define BUF_SIZE (GUARD + MAX_LEN + 32 + 32)
#define TIMEOUT_MS 2000
#define MISSING_MS 50
#define FULL_REPLAY_TIMEOUT_MS 240000

#ifdef ASR_PROJECTION_EXEC
#define trace_info pr_debug
#else
#define trace_info pr_info
#endif

#ifdef ASR_PROJECTION_REPLAY
#define TRACE_PREFIX "ASR_P4_005_REPLAY_TRACE"
#define RESULT_PREFIX "ASR_P4_005_REPLAY"
#define CONSUMER_COMPAT "asr,navigator-projection-replay-v1"
#define TRACE_FIXTURE ASR_M6_JOINT_FIXTURE_ID
#undef MAX_LEN
#define MAX_LEN REPLAY_OUT_TX_BYTES
#undef BUF_SIZE
#define BUF_SIZE (GUARD + MAX_LEN + 32 + 32)
#elif defined(ASR_PROJECTION_FULL_REPLAY)
#define TRACE_PREFIX "ASR_P6_002_FULL_REPLAY_TRACE"
#define RESULT_PREFIX "ASR_P6_002_FULL_REPLAY"
#ifdef ASR_BTT19_GROUP_EXEC
#define CONSUMER_COMPAT "asr,navigator-u3-btt19-test-v1"
#define ASR_BTT19_POLL_MS 10
/* Development recovery bound. Board evidence is required for qualification. */
#define ASR_BTT19_RECOVERY_MS 3000
#else
#define CONSUMER_COMPAT "asr,navigator-projection-replay-v1"
#endif
#define TRACE_FIXTURE ASR_M6_JOINT_FIXTURE_ID
#undef MAX_LEN
#ifdef ASR_BTT19_GROUP_EXEC
#define MAX_LEN ASR_BTT19_MAX_GROUP_TX_BYTES
#define REPLAY_RX_BYTES ASR_BTT19_MAX_GROUP_RX_BYTES
#else
#define MAX_LEN ASR_M6_WORK_OUT_0_EXPECT_IN_BYTES
#define REPLAY_RX_BYTES ASR_P4_FULL_EXPECT_TILE_BYTES
#endif
#undef BUF_SIZE
#define BUF_SIZE (GUARD + MAX_LEN + 32 + 32)
#else
#define TRACE_PREFIX "ASR_P3004_M6_TRACE"
#define RESULT_PREFIX "ASR_P3004_M6"
#define CONSUMER_COMPAT "asr,navigator-m6-joint-v1"
#define TRACE_FIXTURE ASR_M6_JOINT_FIXTURE_ID
#endif

static bool enable;
module_param(enable, bool, 0400);
static char *run_id;
module_param(run_id, charp, 0400);
#ifdef ASR_PROJECTION_FULL_REPLAY
static char *projection = "out";
#ifndef ASR_PROJECTION_EXEC
module_param(projection, charp, 0400);
#endif
#endif
static int result = -EINPROGRESS;
module_param(result, int, 0444);

struct callback_state {
	struct completion done;
	enum dmaengine_tx_result result;
	dma_cookie_t cookie;
	u32 tag, epoch;
	const char *name;
	bool result_valid, seen;
#ifdef ASR_BTT19_GROUP_EXEC
	u64 generation;
	u32 residue;
#endif
#ifdef ASR_PROJECTION_EXEC
	u64 when_ns;
#endif
};
#ifdef ASR_PROJECTION_EXEC
enum {
#if defined(ASR_P4_FULL_T5_PANEL_CACHE) && defined(ASR_U1_EXACT_TX_SLOTS)
	EXEC_TX_OUT_HIT_SLOT = 3,
	EXEC_TX_FFN_HIT_SLOT = 4,
	EXEC_TX_SLOT_COUNT = 5,
#else
	EXEC_TX_SLOT_COUNT = 3,
#endif
};

struct exec_dma_buffer {
	u8 *cpu;
	dma_addr_t dma;
	size_t bytes;
};
#endif
struct probe_state {
	struct platform_device *consumer;
	struct dma_chan *tx, *rx;
	struct device *dma_dev;
	void __iomem *regs, *m6, *gpio;
	struct resource *m6_region, *gpio_region;
	int irq;
#ifdef ASR_BTT19_GROUP_EXEC
	int tx_irq, rx_irq;
	struct clk *fclk;
	u64 cancel_ptr;
	bool callback_conflict, dma_irqs_fenced;
#endif
	bool irq_requested, irq_disabled;
	struct completion irq_done, activity;
	u32 irq_status, irq_tag, irq_state, irq_error, irq_in, irq_out;
#ifdef ASR_PROJECTION_EXEC
	u64 irq_when_ns;
#endif
	u32 current_tag, epoch, seq;
	bool unexpected_irq;
	spinlock_t event_lock;
	u8 *txbuf, *rxbuf;
	dma_addr_t txdma, rxdma;
	size_t txbuf_bytes, rxbuf_bytes;
#ifdef ASR_PROJECTION_EXEC
	struct exec_dma_buffer exec_tx[EXEC_TX_SLOT_COUNT];
	struct exec_dma_buffer exec_rx;
#endif
	struct callback_state txcb, rxcb;
	bool quarantine, pinned;
#if defined(ASR_PROJECTION_REPLAY) || defined(ASR_PROJECTION_FULL_REPLAY)
	const struct firmware *vectors;
#endif
#ifdef ASR_PROJECTION_FULL_REPLAY
	u8 *aggregate;
	size_t aggregate_bytes;
	unsigned int completed_works;
	u8 aggregate_sha[32];
	bool full_success;
	u64 job_gen;
#ifdef ASR_PROJECTION_EXEC
	const u8 *user_tx;
	size_t user_tx_offset;
	size_t user_tx_bytes;
	u32 tag_base;
	u64 job_id;
	bool batch_active;
	u32 batch_band;
	struct {
		u64 copy_ns, prepare_ns, start_ns, wait_ns, verify_ns, ack_ns, aggregate_ns;
		u64 irq_wait_ns, status_readback_ns, callback_sync_ns, ack_readback_ns;
		u64 m6_cycles, tx_when_ns, rx_when_ns, pl_when_ns, start_when_ns;
	} work_profile;
	u64 profile_cycles[ASR_P4_EXEC_WORK_COUNT];
	u64 profile_start_ns[ASR_P4_EXEC_WORK_COUNT];
	u64 profile_tx_delta_ns[ASR_P4_EXEC_WORK_COUNT];
	u64 profile_rx_delta_ns[ASR_P4_EXEC_WORK_COUNT];
	u64 profile_pl_delta_ns[ASR_P4_EXEC_WORK_COUNT];
	u64 profile_phase_ns[7];
	u64 profile_split_ns[4];
#endif
#endif
};
static struct probe_state p;
#ifdef ASR_PROJECTION_EXEC
static DEFINE_MUTEX(exec_lock);
static atomic_t exec_opened = ATOMIC_INIT(0);
static atomic64_t exec_job_sequence = ATOMIC64_INIT(0);
static atomic_t exec_tag_sequence = ATOMIC_INIT(1);
static bool profile_detail = true;
module_param(profile_detail, bool, 0400);
static bool profile_work_windows;
module_param(profile_work_windows, bool, 0400);
static bool test_guard_fault_once;
module_param(test_guard_fault_once, bool, 0400);
static uint test_guard_fault_band;
module_param(test_guard_fault_band, uint, 0400);
static bool test_guard_fault_consumed;
static bool exec_offline;
static bool exec_initialized;
#endif
#ifdef ASR_BTT19_GROUP_EXEC
static bool btt19_exact_tx_slots;
module_param(btt19_exact_tx_slots, bool, 0400);
MODULE_PARM_DESC(btt19_exact_tx_slots, "Allocate a separate exact-sized coherent TX slot for FFN3");

static int projection_exec_batch_cancelled(u64 cancel_ptr);

static void btt19_stop_expired(struct work_struct *work)
{
	WRITE_ONCE(exec_offline, true);
	pr_err("ASR_BTT19 retirement deadline expired; retaining resources\n");
}

static DECLARE_DELAYED_WORK(btt19_stop_watchdog, btt19_stop_expired);

static unsigned long btt19_arm_stop_watchdog(void)
{
	unsigned long delay = msecs_to_jiffies(ASR_BTT19_RECOVERY_MS);
	unsigned long deadline = jiffies + delay;

	schedule_delayed_work(&btt19_stop_watchdog, delay);
	return deadline;
}

static bool btt19_stop_watchdog_expired(unsigned long deadline)
{
	cancel_delayed_work_sync(&btt19_stop_watchdog);
	if (time_after_eq(jiffies, deadline))
		WRITE_ONCE(exec_offline, true);
	return READ_ONCE(exec_offline);
}

static int btt19_cancelled(void)
{
	if (signal_pending(current))
		return -ERESTARTSYS;
	return p.cancel_ptr ? projection_exec_batch_cancelled(p.cancel_ptr) : 0;
}

static bool btt19_clock_ready(void)
{
	unsigned long hz = clk_get_rate(p.fclk);

	return hz == ASR_BTT19_FCLK_HZ || hz == ASR_BTT19_FCLK_HZ - 1;
}

static int btt19_dma_irq(struct device_node *channel, u32 spi)
{
	struct of_phandle_args irq;
	bool valid;

	if (of_irq_parse_one(channel, 0, &irq))
		return -EINVAL;
	valid = irq.args_count == 3 && !irq.args[0] &&
		irq.args[1] == spi && irq.args[2] == 4;
	of_node_put(irq.np);
	return valid ? of_irq_get(channel, 0) : -EINVAL;
}

static int btt19_bind_clock(struct device_node *dma)
{
	struct of_phandle_args assigned, input;
	u32 rate;
	bool valid;
	int ret;

	if (of_property_read_u32(dma, "assigned-clock-rates", &rate) || rate != ASR_BTT19_FCLK_HZ)
		return -EINVAL;
	ret = of_parse_phandle_with_args(dma, "assigned-clocks", "#clock-cells", 0, &assigned);
	if (ret)
		return ret;
	ret = of_parse_phandle_with_args(dma, "clocks", "#clock-cells", 0, &input);
	if (ret) {
		of_node_put(assigned.np);
		return ret;
	}
	valid = assigned.np == input.np && of_node_name_eq(input.np, "clkc") &&
		assigned.args_count == 1 && input.args_count == 1 &&
		assigned.args[0] == ASR_BTT19_FCLK_INDEX && input.args[0] == ASR_BTT19_FCLK_INDEX;
	of_node_put(input.np);
	of_node_put(assigned.np);
	if (!valid)
		return -EINVAL;
	p.fclk = of_clk_get(dma, 0);
	if (IS_ERR(p.fclk)) {
		ret = PTR_ERR(p.fclk);
		p.fclk = NULL;
		return ret;
	}
	return btt19_clock_ready() ? 0 : -ERANGE;
}
#endif

static void done_cb(void *arg, const struct dmaengine_result *res)
{
	struct callback_state *cb = arg;
	unsigned long flags;
	u32 seq;
	bool duplicate;
	u64 when = ktime_get_ns();

	spin_lock_irqsave(&p.event_lock, flags);
	duplicate = cb->seen;
#ifdef ASR_BTT19_GROUP_EXEC
	if (duplicate && (cb->result_valid != !!res ||
	    (res && (cb->result != res->result || cb->residue != res->residue))))
		p.callback_conflict = true;
#endif
	if (!duplicate) {
		cb->seen = true;
		cb->result = res ? res->result : DMA_TRANS_ABORTED;
		cb->result_valid = !!res;
#ifdef ASR_BTT19_GROUP_EXEC
		cb->residue = res ? res->residue : 0;
#endif
#ifdef ASR_PROJECTION_EXEC
		cb->when_ns = when;
#endif
	}
	seq = ++p.seq;
	spin_unlock_irqrestore(&p.event_lock, flags);
	trace_info(TRACE_PREFIX " %s EVENT kind=%s epoch=%u tag=%u seq=%u ns=%llu cookie=%d valid=%d result=%d duplicate=%d\n",
		run_id, cb->name, cb->epoch, cb->tag, seq, (unsigned long long)when, cb->cookie, cb->result_valid, cb->result, duplicate);
	if (!duplicate) { complete(&cb->done); complete(&p.activity); }
#ifdef ASR_BTT19_GROUP_EXEC
	if (duplicate && READ_ONCE(p.callback_conflict))
		complete(&p.activity);
#endif
}

#ifndef ASR_PROJECTION_EXEC
static bool valid_id(const char *s)
{
	size_t i, n;

	if (!s)
		return false;
	n = strlen(s);
	if (n < 8 || n > 32)
		return false;
	for (i = 0; i < n; i++)
		if (!((s[i] >= 'a' && s[i] <= 'z') ||
		      (s[i] >= 'A' && s[i] <= 'Z') ||
		      (s[i] >= '0' && s[i] <= '9') || s[i] == '_'))
			return false;
	return true;
}
#endif

#ifdef ASR_PROJECTION_REPLAY
struct work_case;
static int verify_vectors_firmware(const struct firmware *fw)
{
	u8 digest[32], expected[32];

	if (!fw || fw->size != ASR_P4_REPLAY_FW_BYTES ||
	    hex2bin(expected, ASR_P4_REPLAY_FW_SHA256, sizeof(expected)))
		return -EINVAL;
	asr_p4_replay_sha256(fw->data, fw->size, digest);
	return memcmp(digest, expected, sizeof(digest)) ? -EBADMSG : 0;
}

static const u8 *projection_tx(const struct work_case *w);
static const u8 *projection_golden(const struct work_case *w);
#endif

#ifdef ASR_PROJECTION_FULL_REPLAY
struct work_case;
#ifndef ASR_PROJECTION_EXEC
static int verify_full_vectors_firmware(const struct firmware *fw)
{
	const struct asr_full_replay_record *groups[] = {
		asr_p4_full_out_records, asr_p4_full_ffn3_records
	};
	const u32 counts[] = {
		ARRAY_SIZE(asr_p4_full_out_records), ARRAY_SIZE(asr_p4_full_ffn3_records)
	};
	u8 digest[32], expected[32];
	unsigned int g, i;

	if (!fw || fw->size != ASR_P4_FULL_REPLAY_FW_BYTES ||
	    hex2bin(expected, ASR_P4_FULL_REPLAY_FW_SHA256, sizeof(expected)))
		return -EINVAL;
	asr_p4_full_replay_sha256(fw->data, fw->size, digest);
	if (memcmp(digest, expected, sizeof(digest)))
		return -EBADMSG;
	for (g = 0; g < ARRAY_SIZE(groups); g++) {
		if (counts[g] != ASR_P4_FULL_EXPECT_WORKS)
			return -EPROTO;
		for (i = 0; i < counts[g]; i++) {
			const struct asr_full_replay_record *r = &groups[g][i];
			u32 expected_block = g ? 2u : 1u;
			u32 expected_len = g ? ASR_P4_FULL_EXPECT_FFN3_TX_BYTES :
				ASR_P4_FULL_EXPECT_OUT_TX_BYTES;
			u32 tiles_per_row = ASR_P4_FULL_N_COLS / ASR_P4_FULL_EXPECT_N_VALID;
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
			u32 expected_cmd = (i == 0u || i == 12u) ? 1u : 2u;
			u32 expected_work_len = expected_len - (expected_cmd == 2u ?
				(g ? 10240u : 38912u) : 0u);
			if (r->cache_cmd != expected_cmd || r->job_last != (i == 23u) ||
			    r->in_len != expected_work_len)
				return -EPROTO;
#else
			if (r->in_len != expected_len)
				return -EPROTO;
#endif
			if (r->block != expected_block || r->shape != 1u || r->work != i ||
			    r->out_len != ASR_P4_FULL_EXPECT_TILE_BYTES ||
			    r->m_valid != ASR_P4_FULL_EXPECT_M_VALID ||
			    r->n_valid != ASR_P4_FULL_EXPECT_N_VALID ||
			    r->m0 != (i / tiles_per_row) * ASR_P4_FULL_EXPECT_M_VALID ||
			    r->n0 != (i % tiles_per_row) * ASR_P4_FULL_EXPECT_N_VALID ||
			    r->m0 >= 32u || r->n0 >= 192u || r->m0 + r->m_valid > 32u ||
			    r->n0 + r->n_valid > 192u ||
			    r->tx_offset > fw->size || r->in_len > fw->size - r->tx_offset ||
			    r->golden_offset > fw->size || r->out_len > fw->size - r->golden_offset)
				return -EPROTO;
		}
	}
	if (ASR_P4_FULL_OUT_AGGREGATE_OFFSET > fw->size ||
	    ASR_P4_FULL_OUT_AGGREGATE_BYTES > fw->size - ASR_P4_FULL_OUT_AGGREGATE_OFFSET ||
	    ASR_P4_FULL_FFN3_AGGREGATE_OFFSET > fw->size ||
	    ASR_P4_FULL_FFN3_AGGREGATE_BYTES > fw->size - ASR_P4_FULL_FFN3_AGGREGATE_OFFSET ||
	    ASR_P4_FULL_OUT_AGGREGATE_BYTES != ASR_P4_FULL_EXPECT_AGGREGATE_BYTES ||
	    ASR_P4_FULL_FFN3_AGGREGATE_BYTES != ASR_P4_FULL_EXPECT_AGGREGATE_BYTES)
		return -EPROTO;
	return 0;
}
#endif

static const u8 *projection_tx(const struct work_case *w);
#ifndef ASR_PROJECTION_EXEC
static const u8 *projection_golden(const struct work_case *w);
#endif
#endif

static int validate_dt(struct device_node **consumer)
{
	struct device_node *root, *n, *other, *ch;
	struct resource r;
	struct of_phandle_args a, b;
	u32 val;
	int rc = -EINVAL, channels = 0, tx_channels = 0, rx_channels = 0;

	root = of_find_node_by_path("/");
	if (!root || of_property_count_strings(root, "compatible") != 1 ||
	    !of_device_is_compatible(root, "xlnx,zynq-7000")) {
		pr_err(TRACE_PREFIX " %s DT_FAIL root=%pOF compatible_count=%d zynq=%d\n", run_id,
		       root, root ? of_property_count_strings(root, "compatible") : -1,
		       root ? of_device_is_compatible(root, "xlnx,zynq-7000") : 0);
		goto out_root;
	}
	n = of_find_compatible_node(NULL, NULL, CONSUMER_COMPAT);
	if (!n) {
		pr_err(TRACE_PREFIX " %s DT_FAIL missing_consumer\n", run_id);
		goto out_root;
	}
	other = of_find_compatible_node(of_node_get(n), NULL, CONSUMER_COMPAT);
	if (other) {
		pr_err(TRACE_PREFIX " %s DT_FAIL duplicate_consumer=%pOF\n", run_id, other);
		of_node_put(other);
		goto out_n;
	}
	if (of_parse_phandle_with_args(n, "dmas", "#dma-cells", 0, &a)) {
		pr_err(TRACE_PREFIX " %s DT_FAIL tx_phandle\n", run_id);
		goto out_n;
	}
	if (of_parse_phandle_with_args(n, "dmas", "#dma-cells", 1, &b)) {
		pr_err(TRACE_PREFIX " %s DT_FAIL rx_phandle\n", run_id);
		goto out_a;
	}
	{
		struct resource trace_r = { };
		u32 aw = 0, lw = 0;
		int ar = of_address_to_resource(a.np, 0, &trace_r);
		int av = of_property_read_u32(a.np, "xlnx,addrwidth", &aw);
		int lv = of_property_read_u32(a.np, "xlnx,sg-length-width", &lw);

		trace_info(TRACE_PREFIX " %s DT consumer=%pOF tx=%pOF/%d/%u rx=%pOF/%d/%u names=%d,%d compatible=%d resource_ret=%d start=%pa end=%pa addrwidth=%d/%u lengthwidth=%d/%u sg=%d\n",
			run_id, n, a.np, a.args_count, a.args[0], b.np, b.args_count, b.args[0],
			of_property_match_string(n, "dma-names", "mm2s"),
			of_property_match_string(n, "dma-names", "s2mm"),
			!!of_device_is_compatible(a.np, "xlnx,axi-dma-1.00.a"), ar,
			&trace_r.start, &trace_r.end, av, aw, lv, lw,
			of_property_read_bool(a.np, "xlnx,include-sg"));
	}
	if (a.np != b.np || a.args_count != 1 || b.args_count != 1 ||
	    a.args[0] != 0 || b.args[0] != 1 ||
	    of_property_match_string(n, "dma-names", "mm2s") != 0 ||
	    of_property_match_string(n, "dma-names", "s2mm") != 1 ||
	    !of_device_is_compatible(a.np, "xlnx,axi-dma-1.00.a") ||
	    of_address_to_resource(a.np, 0, &r) || r.start != BASE ||
	    resource_size(&r) != SIZE ||
	    of_property_read_u32(a.np, "xlnx,addrwidth", &val) || val != 32 ||
	    of_property_read_u32(a.np, "xlnx,sg-length-width", &val) || val != ASR_M6_JOINT_BTT_BITS ||
	    of_property_read_bool(a.np, "xlnx,include-sg"))
	{
		pr_err(TRACE_PREFIX " %s DT_FAIL provider_properties\n", run_id);
		goto out_b;
	}
	for_each_available_child_of_node(a.np, ch) {
		u32 width = 0;
		int wr = of_property_read_u32(ch, "xlnx,datawidth", &width);

		trace_info(TRACE_PREFIX " %s DT child=%pOF tx=%d rx=%d width=%d/%u dre=%d\n",
			run_id, ch, !!of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel"),
			!!of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel"), wr, width,
			of_property_read_bool(ch, "xlnx,include-dre"));
		if ((!of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel") &&
		     !of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel")) ||
		    of_property_read_u32(ch, "xlnx,datawidth", &val) || val != 64 ||
		    of_property_read_bool(ch, "xlnx,include-dre")) {
			pr_err(TRACE_PREFIX " %s DT_FAIL child_properties\n", run_id);
			of_node_put(ch);
			goto out_b;
		}
#ifdef ASR_BTT19_GROUP_EXEC
		if (of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel")) {
			p.tx_irq = btt19_dma_irq(ch, ASR_BTT19_MM2S_SPI);
			val = p.tx_irq > 0;
		} else {
			p.rx_irq = btt19_dma_irq(ch, ASR_BTT19_S2MM_SPI);
			val = p.rx_irq > 0;
		}
		if (!val) {
			of_node_put(ch);
			goto out_b;
		}
#endif
		tx_channels += !!of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel");
		rx_channels += !!of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel");
		channels++;
	}
	if (channels != 2 || tx_channels != 1 || rx_channels != 1) {
		pr_err(TRACE_PREFIX " %s DT_FAIL channel_counts=%d/%d/%d\n", run_id, channels, tx_channels, rx_channels);
		goto out_b;
	}
	*consumer = of_node_get(n);
	rc = 0;
out_b:
	of_node_put(b.np);
out_a:
	of_node_put(a.np);
out_n:
	of_node_put(n);
out_root:
	of_node_put(root);
	return rc;
}

static bool ready_to_start(void)
{
	u32 tc = readl(p.regs + TX_CR), ts = readl(p.regs + TX_SR);
	u32 rc = readl(p.regs + RX_CR), rs = readl(p.regs + RX_SR);
	u32 irqs = BIT(12) | BIT(14);

	trace_info(TRACE_PREFIX " %s READY tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x\n",
		run_id, tc, ts, rc, rs);
	return !(tc & (CR_RUN | CR_RESET)) && !(rc & (CR_RUN | CR_RESET)) &&
		(ts & SR_HALTED) && (rs & SR_HALTED) &&
		!(ts & (SR_SG | SR_ERRORS)) && !(rs & (SR_SG | SR_ERRORS)) &&
		(tc & irqs) == irqs && (rc & irqs) == irqs;
}

#ifdef ASR_BTT19_GROUP_EXEC
static void btt19_fence_dma_irqs(void)
{
	if (!p.dma_irqs_fenced) {
		disable_irq_nosync(p.tx_irq);
		disable_irq_nosync(p.rx_irq);
		p.dma_irqs_fenced = true;
	}
	synchronize_irq(p.tx_irq);
	synchronize_irq(p.rx_irq);
}

static void btt19_unfence_dma_irqs(void)
{
	if (p.dma_irqs_fenced) {
		enable_irq(p.rx_irq);
		enable_irq(p.tx_irq);
		p.dma_irqs_fenced = false;
	}
}
#endif

/* Provider's terminate reports success even when reset fails. Read back both. */
static bool stop_and_prove(void)
{
	u32 v, tc, ts, rc, rs;
	int t, r, poll;
	bool stopped;

#ifdef ASR_BTT19_GROUP_EXEC
	/* Fixed provider resets may re-enable hardware IRQs. Fence IRQ handlers first. */
	btt19_fence_dma_irqs();
	t = dmaengine_terminate_async(p.tx);
	r = dmaengine_terminate_async(p.rx);
#else
	t = dmaengine_terminate_sync(p.tx);
	r = dmaengine_terminate_sync(p.rx);
#endif
	poll = readl_poll_timeout(p.regs + RX_CR, v,
		!(v & (CR_RUN | CR_RESET)) &&
		!(readl(p.regs + TX_CR) & (CR_RUN | CR_RESET)) &&
		(readl(p.regs + RX_SR) & SR_HALTED) &&
		(readl(p.regs + TX_SR) & SR_HALTED), 100, 1000000);
#ifdef ASR_BTT19_GROUP_EXEC
	if (!poll) {
		dmaengine_synchronize(p.tx);
		dmaengine_synchronize(p.rx);
	}
#endif
	tc = readl(p.regs + TX_CR); ts = readl(p.regs + TX_SR);
	rc = readl(p.regs + RX_CR); rs = readl(p.regs + RX_SR);
	trace_info(TRACE_PREFIX " %s STOP tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x terminate_tx=%d terminate_rx=%d\n",
		run_id, tc, ts, rc, rs, t, r);
	stopped = !t && !r && !poll &&
		!(tc & (CR_RUN | CR_RESET)) && !(rc & (CR_RUN | CR_RESET)) &&
		(ts & SR_HALTED) && (rs & SR_HALTED);
#ifdef ASR_BTT19_GROUP_EXEC
	stopped = stopped && !((ts | rs) & GENMASK(14, 12));
#endif
	if (!stopped) {
#ifdef ASR_PROJECTION_EXEC
		pr_err("ASR_HYBRID M5_STOP_FAIL tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x terminate_tx=%d terminate_rx=%d poll=%d\n",
		       tc, ts, rc, rs, t, r, poll);
#endif
	}
	return stopped;
}

#if !defined(ASR_PROJECTION_REPLAY) && !defined(ASR_PROJECTION_FULL_REPLAY)
static u8 pattern(size_t i, u32 tag)
{
	return (u8)((i * 37 + 19) ^ (i >> 3) ^ tag);
}
#endif

static int submit(struct dma_chan *chan, dma_addr_t addr, size_t len,
		  enum dma_transfer_direction dir, struct callback_state *cb)
{
	struct dma_async_tx_descriptor *desc;
	dma_cookie_t cookie;

	init_completion(&cb->done);
#ifdef ASR_PROJECTION_EXEC
	cb->when_ns = 0;
#endif
	cb->result = DMA_TRANS_ABORTED;
	cb->result_valid = false;
	cb->seen = false;
	desc = dmaengine_prep_slave_single(chan, addr, len, dir,
					 DMA_PREP_INTERRUPT | DMA_CTRL_ACK);
	if (!desc)
		return -EIO;
	desc->callback_result = done_cb;
	desc->callback_param = cb;
	cookie = dmaengine_submit(desc);
	if (dma_submit_error(cookie))
		return cookie;
	cb->cookie = cookie;
	dma_wmb();
	dma_async_issue_pending(chan);
	return 0;
}

static irqreturn_t joint_irq(int irq, void *data)
{
	struct probe_state *st = data;
	u32 event = readl(st->m6 + ASR_M6_REG_IRQ_STATUS);
	u32 tag, state, error, in_count, out_count, seq, epoch;
	bool duplicate = false, unexpected = false;
	unsigned long flags;
	u64 when = ktime_get_ns();

	if (!event)
		return IRQ_NONE;
	tag = readl(st->m6 + ASR_M6_REG_ACTIVE_TAG);
	state = readl(st->m6 + ASR_M6_REG_STATUS);
	error = readl(st->m6 + ASR_M6_REG_ERROR_CODE);
	in_count = readl(st->m6 + ASR_M6_REG_IN_BYTES_ACCEPTED);
	out_count = readl(st->m6 + ASR_M6_REG_OUT_BYTES_ACCEPTED);
	/* Mask first; busy ERROR is not legal to acknowledge with W1C. */
	writel(0, st->m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(st->m6 + ASR_M6_REG_IRQ_ENABLE);
	spin_lock_irqsave(&st->event_lock, flags);
	epoch = st->epoch;
	if (tag == st->current_tag && !completion_done(&st->irq_done)) {
		seq = ++st->seq;
		st->irq_status = event; st->irq_tag = tag; st->irq_state = state;
		st->irq_error = error; st->irq_in = in_count; st->irq_out = out_count;
#ifdef ASR_PROJECTION_EXEC
		st->irq_when_ns = when;
#endif
		complete(&st->irq_done);
		complete(&st->activity);
	} else if (tag == st->current_tag && tag == st->irq_tag &&
		   event == st->irq_status && state == st->irq_state && error == st->irq_error &&
		   in_count == st->irq_in && out_count == st->irq_out) {
		duplicate = true;
		seq = 0;
	} else {
		/* Before rebinding a tag, the group path drains the previous M6 ISR
		 * and clears its event register. A different live tag is a fault.
		 */
		unexpected = true;
		seq = 0;
		st->unexpected_irq = true;
		complete(&st->activity);
	}
	spin_unlock_irqrestore(&st->event_lock, flags);
	if (unexpected)
		pr_err(TRACE_PREFIX " %s IRQ_BAD epoch=%u tag=%u ns=%llu irq=%08x status=%08x error=%08x in=%u out=%u\n",
			run_id, epoch, tag, (unsigned long long)when,
			event, state, error, in_count, out_count);
	else if (duplicate)
		trace_info(TRACE_PREFIX " %s IRQ_DUP epoch=%u tag=%u ns=%llu irq=%08x status=%08x error=%08x in=%u out=%u\n",
			run_id, epoch, tag, (unsigned long long)when,
			event, state, error, in_count, out_count);
	else
		trace_info(TRACE_PREFIX " %s EVENT kind=PL epoch=%u tag=%u seq=%u ns=%llu irq=%08x status=%08x error=%08x in=%u out=%u\n",
			run_id, epoch, tag, seq, (unsigned long long)when, event, state, error, in_count, out_count);
	return IRQ_HANDLED;
}

static bool m6_reset_state(void)
{
	static const u32 offsets[] = {
		ASR_M6_REG_STATUS, ASR_M6_REG_IRQ_STATUS, ASR_M6_REG_IRQ_ENABLE,
		ASR_M6_REG_BLOCK_ID, ASR_M6_REG_SHAPE_ID, ASR_M6_REG_WORK_ID,
		ASR_M6_REG_HOST_TAG, ASR_M6_REG_EXPECT_IN_BYTES, ASR_M6_REG_EXPECT_OUT_BYTES,
		ASR_M6_REG_ACTIVE_TAG, ASR_M6_REG_IN_BYTES_ACCEPTED, ASR_M6_REG_OUT_BYTES_ACCEPTED,
		ASR_M6_REG_ERROR_CODE, ASR_M6_REG_ELAPSED_CYCLES_HI, ASR_M6_REG_ELAPSED_CYCLES_LO,
		ASR_M6_REG_ELAPSED_CYCLES_HI,
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
		ASR_M6_REG_JOB_GEN_LO, ASR_M6_REG_JOB_GEN_HI,
#endif
	};
	u32 values[ARRAY_SIZE(offsets)], ip, abi, build, config;
	size_t i;
	bool valid;

	ip = readl(p.m6 + ASR_M6_REG_IP_ID); abi = readl(p.m6 + ASR_M6_REG_ABI_VERSION);
	build = readl(p.m6 + ASR_M6_REG_BUILD_ID); config = readl(p.m6 + ASR_M6_REG_CONFIG_ID);
	valid = ip == ASR_M6_IP_ID && abi == ASR_M6_ABI_VERSION && build == ASR_M6_BUILD_ID && config == ASR_M6_CONFIG_ID;
	for (i = 0; i < ARRAY_SIZE(offsets); i++) {
		values[i] = readl(p.m6 + offsets[i]);
		if (values[i]) valid = false;
	}
	trace_info(TRACE_PREFIX " %s RESET_STATE ip=%08x abi=%08x build=%08x config=%08x status=%08x irq=%08x enable=%08x block=%08x shape=%08x work=%08x host=%08x expect_in=%08x expect_out=%08x active=%08x in=%08x out=%08x error=%08x hi_before=%08x lo=%08x hi_after=%08x\n",
		run_id, ip, abi, build, config, values[0], values[1], values[2], values[3], values[4], values[5], values[6], values[7], values[8], values[9], values[10], values[11], values[12], values[13], values[14], values[15]);
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
	trace_info(TRACE_PREFIX " %s RESET_JOB_GEN lo=%08x hi=%08x\n",
		run_id, values[ARRAY_SIZE(offsets) - 2], values[ARRAY_SIZE(offsets) - 1]);
#endif
	return valid;
}

/* Only call after DMA stop was proved; never access M6 during assertion. */
static bool reset_local(void)
{
	u32 before, asserted, released;
	bool valid;

	/* Disable and drain the GIC line itself before reset can block AXI-Lite. */
	disable_irq(p.irq);
	p.irq_disabled = true;
	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	before = readl(p.gpio + ASR_M6_JOINT_GPIO_STATUS);
	if (before != ASR_M6_JOINT_FIXTURE_ID) {
		p.quarantine = true;
		return false;
	}
	writel(ASR_M6_JOINT_RESET_BIT, p.gpio + ASR_M6_JOINT_GPIO_RESET);
	asserted = readl(p.gpio + ASR_M6_JOINT_GPIO_STATUS);
	udelay(10);
	writel(0, p.gpio + ASR_M6_JOINT_GPIO_RESET);
	released = readl(p.gpio + ASR_M6_JOINT_GPIO_STATUS);
	udelay(10);
	trace_info(TRACE_PREFIX " %s RESET before=%08x asserted=%08x released=%08x\n",
		run_id, before, asserted, released);
	valid = asserted == (ASR_M6_JOINT_FIXTURE_ID | ASR_M6_JOINT_RESET_BIT) &&
		released == ASR_M6_JOINT_FIXTURE_ID && m6_reset_state();
	if (!valid) {
		p.quarantine = true;
		return false;
	}
	enable_irq(p.irq);
	p.irq_disabled = false;
	return true;
}

struct work_case {
	u32 block, shape, work, in_len, out_len, tag;
#ifdef ASR_PROJECTION_FULL_REPLAY
	const struct asr_full_replay_record *full_record;
#endif
};
static int run_work(const struct work_case *w, bool missing, bool retry);

#if defined(ASR_PROJECTION_EXEC) && defined(ASR_P4_FULL_T5_PANEL_CACHE) && defined(ASR_U1_EXACT_TX_SLOTS)
static int projection_exec_select_t5_tx(const struct work_case *w);
#endif

#ifdef ASR_PROJECTION_REPLAY
static const u8 *projection_tx(const struct work_case *w)
{
	if (w->block == ASR_M6_WORK_OUT_0_BLOCK_ID)
		return p.vectors->data + ASR_P4_OUT_TX_OFFSET;
	if (w->block == ASR_M6_WORK_FFN3_0_BLOCK_ID)
		return p.vectors->data + ASR_P4_FFN3_TX_OFFSET;
	return NULL;
}

#ifndef ASR_PROJECTION_EXEC
static const u8 *projection_golden(const struct work_case *w)
{
	if (w->block == ASR_M6_WORK_OUT_0_BLOCK_ID)
		return p.vectors->data + ASR_P4_OUT_GOLD_OFFSET;
	if (w->block == ASR_M6_WORK_FFN3_0_BLOCK_ID)
		return p.vectors->data + ASR_P4_FFN3_GOLD_OFFSET;
	return NULL;
}

#endif
#endif

#ifdef ASR_PROJECTION_FULL_REPLAY
static const u8 *projection_tx(const struct work_case *w)
{
	const struct asr_full_replay_record *r = w->full_record;
#ifdef ASR_PROJECTION_EXEC
#ifdef ASR_BTT19_GROUP_EXEC
	if (!p.user_tx || w->in_len > p.user_tx_bytes ||
	    p.user_tx_offset > p.user_tx_bytes - w->in_len)
		return NULL;
	(void)r;
#else
	if (!p.user_tx || !r || r->in_len > p.user_tx_bytes ||
	    p.user_tx_offset > p.user_tx_bytes - r->in_len)
		return NULL;
#endif
	return p.user_tx + p.user_tx_offset;
#else
	if (!r || r->tx_offset > p.vectors->size || r->in_len > p.vectors->size - r->tx_offset)
		return NULL;
	return p.vectors->data + r->tx_offset;
#endif
}

#ifdef ASR_PROJECTION_EXEC
#define EXEC_VERIFY_CHUNK_BYTES 512u
static bool projection_exec_span_matches(const u8 *src, const u8 *expected,
					 size_t len, u8 fill)
{
	u8 scratch[EXEC_VERIFY_CHUNK_BYTES] __aligned(64);
	size_t offset = 0;

	while (offset < len) {
		size_t count = min_t(size_t, len - offset, sizeof(scratch));

		memcpy(scratch, src + offset, count);
		if (expected) {
			if (memcmp(scratch, expected + offset, count))
				return false;
		} else if (memchr_inv(scratch, fill, count)) {
			return false;
		}
		offset += count;
	}
	return true;
}

static bool projection_exec_verify_buffers(const struct work_case *w)
{
	const u8 *tx = projection_tx(w);
	size_t tx_end = GUARD + w->in_len;
	size_t rx_end = GUARD + w->out_len;

	if (!tx || tx_end > p.txbuf_bytes || rx_end > p.rxbuf_bytes)
		return false;
	return projection_exec_span_matches(p.txbuf, NULL, GUARD, 0xa5) &&
		projection_exec_span_matches(p.txbuf + GUARD, tx, w->in_len, 0) &&
		projection_exec_span_matches(p.txbuf + tx_end, NULL, p.txbuf_bytes - tx_end, 0xa5) &&
		projection_exec_span_matches(p.rxbuf, NULL, GUARD, 0xa5) &&
		projection_exec_span_matches(p.rxbuf + rx_end, NULL, p.rxbuf_bytes - rx_end, 0xa5);
}
#undef EXEC_VERIFY_CHUNK_BYTES
#endif

#ifndef ASR_PROJECTION_EXEC
static const u8 *projection_golden(const struct work_case *w)
{
	const struct asr_full_replay_record *r = w->full_record;
	if (!r || r->golden_offset > p.vectors->size || r->out_len > p.vectors->size - r->golden_offset)
		return NULL;
	return p.vectors->data + r->golden_offset;
}
#endif
#endif

#ifdef ASR_P4_FULL_T5_PANEL_CACHE
static int t5_program_job_generation(void)
{
	u32 lo, hi;

	if (!p.job_gen || readl(p.m6 + ASR_M6_REG_STATUS))
		return -EBUSY;
	writel(lower_32_bits(p.job_gen), p.m6 + ASR_M6_REG_JOB_GEN_LO);
	readl(p.m6 + ASR_M6_REG_JOB_GEN_LO);
	writel(upper_32_bits(p.job_gen), p.m6 + ASR_M6_REG_JOB_GEN_HI);
	lo = readl(p.m6 + ASR_M6_REG_JOB_GEN_LO);
	hi = readl(p.m6 + ASR_M6_REG_JOB_GEN_HI);
	if (lo != lower_32_bits(p.job_gen) || hi != upper_32_bits(p.job_gen))
		return -EIO;
	trace_info(TRACE_PREFIX " %s JOB_GEN job_id=%llu value=%08x%08x lo=%08x hi=%08x writes=1 readback=1 pass=1\n",
		run_id, (unsigned long long)p.job_gen, hi, lo, lo, hi);
	return 0;
}
#endif

#ifdef ASR_PROJECTION_FULL_REPLAY
static int run_full_projection(void)
{
	const struct asr_full_replay_record *records;
#ifndef ASR_PROJECTION_EXEC
	const u8 *expected_aggregate = NULL;
	u8 expected_sha[32];
	u32 aggregate_offset;
#endif
	u32 block, expected_count = ASR_P4_FULL_OUT_WORK_COUNT;
	unsigned int i;
#ifndef ASR_PROJECTION_EXEC
	unsigned int row;
#endif
	unsigned long overall_deadline = jiffies + msecs_to_jiffies(FULL_REPLAY_TIMEOUT_MS);

	if (!strcmp(projection, "out")) {
		records = asr_p4_full_out_records;
		block = 1u;
#ifndef ASR_PROJECTION_EXEC
		aggregate_offset = ASR_P4_FULL_OUT_AGGREGATE_OFFSET;
		expected_aggregate = p.vectors->data + aggregate_offset;
		if (hex2bin(expected_sha, ASR_P4_FULL_OUT_AGGREGATE_SHA256, sizeof(expected_sha)))
			return -EINVAL;
#endif
	} else if (!strcmp(projection, "ffn3")) {
		records = asr_p4_full_ffn3_records;
		block = 2u;
#ifndef ASR_PROJECTION_EXEC
		aggregate_offset = ASR_P4_FULL_FFN3_AGGREGATE_OFFSET;
		expected_aggregate = p.vectors->data + aggregate_offset;
		if (hex2bin(expected_sha, ASR_P4_FULL_FFN3_AGGREGATE_SHA256, sizeof(expected_sha)))
			return -EINVAL;
#endif
	} else if (!strcmp(projection, "conv1")) {
#ifdef ASR_PROJECTION_EXEC
#if ASR_P4_FULL_CONV1_WORK_COUNT > 0
		records = asr_p4_full_conv1_records;
		block = ASR_PROJECTION_EXEC_CONV1;
		expected_count = ASR_P4_FULL_CONV1_WORK_COUNT;
#else
		return -EINVAL;
#endif
#else
		/* Conv1 is deliberately available only through the bounded runtime job. */
		return -EINVAL;
#endif
	} else {
		return -EINVAL;
	}
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
	if (strcmp(projection, "out") && strcmp(projection, "ffn3"))
		return -EINVAL;
	if (!p.job_gen)
		return -EINVAL;
	{
		int ret = t5_program_job_generation();
		if (ret)
			return ret;
	}
#endif
#ifdef ASR_PROJECTION_EXEC
	if (!p.aggregate || p.aggregate_bytes != ASR_PROJECTION_EXEC_RX_BYTES)
#else
	if (!p.aggregate || p.aggregate_bytes != ASR_P4_FULL_EXPECT_AGGREGATE_BYTES)
#endif
		return -EINVAL;
#ifdef ASR_PROJECTION_EXEC
	{
		u64 clear_begin_ns = ktime_get_ns();
		memset(p.aggregate, 0, p.aggregate_bytes);
		p.profile_phase_ns[0] += ktime_get_ns() - clear_begin_ns;
	}
#else
	memset(p.aggregate, 0, p.aggregate_bytes);
#endif
	for (i = 0; i < expected_count; i++) {
		const struct asr_full_replay_record *r = &records[i];
		struct work_case w = {
			.block = r->block, .shape = r->shape, .work = r->work,
			.in_len = r->in_len, .out_len = r->out_len,
#ifdef ASR_PROJECTION_EXEC
			.tag = p.tag_base + i,
#else
			.tag = i + 1u,
#endif
			.full_record = r,
		};
		int ret;
#ifdef ASR_PROJECTION_EXEC
		u64 aggregate_begin_ns, aggregate_end_ns;
#endif

		if (time_after_eq(jiffies, overall_deadline))
			return -ETIMEDOUT;
#ifdef ASR_PROJECTION_EXEC
		if (signal_pending(current))
			return -ERESTARTSYS;
#endif
		if (r->block != block || r->shape != 1u || r->work != i)
			return -EPROTO;
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
		{
			u32 expected_cmd = (i == 0u || i == 12u) ? 1u : 2u;
			u32 fill_len = block == 1u ? ASR_P4_FULL_EXPECT_OUT_TX_BYTES :
				ASR_P4_FULL_EXPECT_FFN3_TX_BYTES;
			u32 hit_delta = block == 1u ? 38912u : 10240u;
			if (r->cache_cmd != expected_cmd || r->job_last != (i == 23u) ||
			    r->in_len != fill_len - (expected_cmd == 2u ? hit_delta : 0u))
				return -EPROTO;
		}
#endif
#ifdef ASR_PROJECTION_EXEC
		if (!strcmp(projection, "conv1")) {
			if (r->in_len != 4104u || r->out_len != 1024u ||
			    r->m0 != 0u || r->n0 != 16u * i ||
			    r->m_valid != 16u || r->n_valid != 16u ||
			    r->m0 + r->m_valid > 16u || r->n0 + r->n_valid > 384u)
				return -EPROTO;
		} else
#endif
		if (r->m_valid != ASR_P4_FULL_EXPECT_M_VALID ||
		    r->n_valid != ASR_P4_FULL_EXPECT_N_VALID ||
		    r->m0 + r->m_valid > ASR_P4_FULL_M_ROWS ||
		    r->n0 + r->n_valid > ASR_P4_FULL_N_COLS)
			return -EPROTO;
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
		trace_info(TRACE_PREFIX " %s TABLE projection=%s index=%u block=%u shape=%u work=%u cache_cmd=%u job_last=%u m0=%u n0=%u in=%u out=%u pass=1\n",
			run_id, projection, i, r->block, r->shape, r->work,
			r->cache_cmd, r->job_last, r->m0, r->n0, r->in_len, r->out_len);
#endif
#if defined(ASR_PROJECTION_EXEC) && defined(ASR_P4_FULL_T5_PANEL_CACHE) && defined(ASR_U1_EXACT_TX_SLOTS)
		/* The previous synchronous work already verified/acked all three sides. */
		ret = projection_exec_select_t5_tx(&w);
		if (ret)
			return ret;
#endif
		ret = run_work(&w, false, false);
		if (ret)
			return ret;
#ifdef ASR_PROJECTION_EXEC
		if (r->out_len != ASR_P4_EXEC_TILE_BYTES ||
		    (size_t)i * ASR_P4_EXEC_TILE_BYTES + r->out_len > p.aggregate_bytes)
			return -EPROTO;
		aggregate_begin_ns = ktime_get_ns();
		memcpy(p.aggregate + (size_t)i * ASR_P4_EXEC_TILE_BYTES,
		       p.rxbuf + GUARD, r->out_len);
		aggregate_end_ns = ktime_get_ns();
		p.work_profile.aggregate_ns = aggregate_end_ns - aggregate_begin_ns;
		p.profile_cycles[i] = p.work_profile.m6_cycles;
		p.profile_start_ns[i] = p.work_profile.start_when_ns;
		p.profile_tx_delta_ns[i] = p.work_profile.tx_when_ns >= p.work_profile.start_when_ns ?
			p.work_profile.tx_when_ns - p.work_profile.start_when_ns : 0;
		p.profile_rx_delta_ns[i] = p.work_profile.rx_when_ns >= p.work_profile.start_when_ns ?
			p.work_profile.rx_when_ns - p.work_profile.start_when_ns : 0;
		p.profile_pl_delta_ns[i] = p.work_profile.pl_when_ns >= p.work_profile.start_when_ns ?
			p.work_profile.pl_when_ns - p.work_profile.start_when_ns : 0;
		p.profile_phase_ns[0] += p.work_profile.copy_ns + p.work_profile.aggregate_ns;
		p.profile_phase_ns[1] += p.work_profile.prepare_ns;
		p.profile_phase_ns[2] += p.work_profile.start_ns;
		p.profile_phase_ns[3] += p.work_profile.wait_ns;
		p.profile_phase_ns[4] += p.work_profile.verify_ns;
		p.profile_phase_ns[5] += p.work_profile.ack_ns;
		p.profile_split_ns[0] += p.work_profile.irq_wait_ns;
		p.profile_split_ns[1] += p.work_profile.status_readback_ns;
		p.profile_split_ns[2] += p.work_profile.callback_sync_ns;
		p.profile_split_ns[3] += p.work_profile.ack_readback_ns;
#else
		for (row = 0; row < r->m_valid; row++) {
			size_t src = (size_t)row * r->n_valid * 4u;
			size_t dst = ((size_t)r->m0 + row) * ASR_P4_FULL_N_COLS * 4u + (size_t)r->n0 * 4u;
			size_t len = (size_t)r->n_valid * 4u;
			if (src > r->out_len || len > r->out_len - src ||
			    dst > p.aggregate_bytes || len > p.aggregate_bytes - dst)
				return -EPROTO;
			memcpy(p.aggregate + dst, p.rxbuf + GUARD + src, len);
		}
#endif
		p.completed_works++;
#ifdef ASR_PROJECTION_EXEC
		p.user_tx_offset += r->in_len;
#endif
#ifndef ASR_PROJECTION_EXEC
		pr_info(RESULT_PREFIX " %s WORK projection=%s index=%u block=%u shape=%u work_id=%u in=%u out=%u tx=1 rx=1 m6=1 golden=1 guards=1 aggregate=1 pass=1\n",
			run_id, projection, i, r->block, r->shape, r->work, r->in_len, r->out_len);
#endif
	}
	if (p.completed_works != expected_count)
		return -EPROTO;
	#ifdef ASR_PROJECTION_EXEC
	if (p.user_tx_offset != p.user_tx_bytes)
		return -EMSGSIZE;
	#else
	if (memcmp(p.aggregate, expected_aggregate, p.aggregate_bytes))
		return -EBADMSG;
	asr_p4_full_replay_sha256(p.aggregate, p.aggregate_bytes, p.aggregate_sha);
	if (memcmp(p.aggregate_sha, expected_sha, sizeof(expected_sha)))
		return -EBADMSG;
	#endif
	return 0;
}
#endif

static int m6_config(const struct work_case *w)
{
	unsigned long flags;

	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	synchronize_irq(p.irq);
	if (readl(p.m6 + ASR_M6_REG_STATUS) || readl(p.m6 + ASR_M6_REG_IRQ_STATUS))
		return -EBUSY;
	spin_lock_irqsave(&p.event_lock, flags);
	reinit_completion(&p.irq_done);
	reinit_completion(&p.activity);
	p.irq_status = 0; p.irq_tag = 0; p.irq_state = 0;
	p.irq_error = 0; p.irq_in = 0; p.irq_out = 0;
#ifdef ASR_PROJECTION_EXEC
	p.irq_when_ns = 0;
#endif
	p.unexpected_irq = false;
#ifdef ASR_BTT19_GROUP_EXEC
	p.callback_conflict = false;
#endif
	p.current_tag = w->tag;
	spin_unlock_irqrestore(&p.event_lock, flags);
	writel(w->block, p.m6 + ASR_M6_REG_BLOCK_ID);
	writel(w->shape, p.m6 + ASR_M6_REG_SHAPE_ID);
	writel(w->work, p.m6 + ASR_M6_REG_WORK_ID);
	writel(w->tag, p.m6 + ASR_M6_REG_HOST_TAG);
	writel(w->in_len, p.m6 + ASR_M6_REG_EXPECT_IN_BYTES);
	writel(w->out_len, p.m6 + ASR_M6_REG_EXPECT_OUT_BYTES);
	if (readl(p.m6 + ASR_M6_REG_BLOCK_ID) != w->block ||
	    readl(p.m6 + ASR_M6_REG_SHAPE_ID) != w->shape ||
	    readl(p.m6 + ASR_M6_REG_WORK_ID) != w->work ||
	    readl(p.m6 + ASR_M6_REG_HOST_TAG) != w->tag ||
	    readl(p.m6 + ASR_M6_REG_EXPECT_IN_BYTES) != w->in_len ||
	    readl(p.m6 + ASR_M6_REG_EXPECT_OUT_BYTES) != w->out_len)
		return -EIO;
	writel(ASR_M6_MASK_IRQ_STATUS, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	if (readl(p.m6 + ASR_M6_REG_IRQ_ENABLE) != ASR_M6_MASK_IRQ_STATUS)
		return -EIO;
	trace_info(TRACE_PREFIX " %s CONFIG epoch=%u tag=%u block=%08x shape=%08x work=%08x in=%u out=%u irq_enable=7 ns=%llu\n",
		run_id, p.epoch, w->tag, w->block, w->shape, w->work, w->in_len, w->out_len, (unsigned long long)ktime_get_ns());
	return 0;
}

static int m6_start(const struct work_case *w)
{
	u32 status, tag;

	writel(ASR_M6_CMD_START, p.m6 + ASR_M6_REG_COMMAND);
	tag = readl(p.m6 + ASR_M6_REG_ACTIVE_TAG);
	status = readl(p.m6 + ASR_M6_REG_STATUS);
	trace_info(TRACE_PREFIX " %s START epoch=%u tag=%u active=%08x status=%08x ns=%llu\n", run_id, p.epoch, w->tag, tag, status, (unsigned long long)ktime_get_ns());
	if (tag != w->tag || !(status & (ASR_M6_STATUS_BUSY | ASR_M6_STATUS_DONE |
					 ASR_M6_STATUS_ERROR | ASR_M6_STATUS_ABORTED)) ||
	    (status & (ASR_M6_STATUS_DONE | ASR_M6_STATUS_ERROR | ASR_M6_STATUS_ABORTED)))
		return -EIO;
	return 0;
}

static bool wait_until(struct completion *done, unsigned long deadline)
{
	unsigned long now = jiffies;

	if (time_after_eq(now, deadline)) return false;
#ifdef ASR_PROJECTION_EXEC
	return wait_for_completion_interruptible_timeout(done,
#ifdef ASR_BTT19_GROUP_EXEC
		min(deadline - now, msecs_to_jiffies(ASR_BTT19_POLL_MS))
#else
		deadline - now
#endif
		) > 0;
#else
	return wait_for_completion_timeout(done, deadline - now) != 0;
#endif
}

static int run_work(const struct work_case *w, bool missing, bool retry)
{
#ifndef ASR_PROJECTION_EXEC
	size_t i;
#endif
#ifdef ASR_BTT19_GROUP_EXEC
	size_t cap = w->out_len;
	unsigned long retire_deadline;
#else
	size_t cap = ALIGN(w->out_len + 32, 8);
#endif
	u32 cr, sr, addr, btt, actual = 0, state, ev, in_count, out_count;
	bool armed = false, tx = false, rx = false, irq = false, guards = true;
#if defined(ASR_PROJECTION_REPLAY) || defined(ASR_PROJECTION_FULL_REPLAY)
	bool golden = false;
#endif
	unsigned long deadline = jiffies + msecs_to_jiffies(missing ? MISSING_MS : TIMEOUT_MS);
	unsigned long prep_deadline = jiffies + msecs_to_jiffies(100);
	int ret;
#ifdef ASR_PROJECTION_EXEC
	u64 phase_ns, phase_end_ns, start_when_ns = 0, wait_loop_begin_ns;
#endif
#if defined(ASR_P4_FULL_T5_PANEL_CACHE) && !defined(ASR_PROJECTION_EXEC)
	u64 diagnostic_cycles, diagnostic_complete_ns;
	u32 diagnostic_cycles_lo, diagnostic_cycles_hi;
#endif

	trace_info(TRACE_PREFIX " %s CASE epoch=%u tag=%u in=%u out=%u begin_ns=%llu budget_ms=%u\n",
		run_id, p.epoch, w->tag, w->in_len, w->out_len, (unsigned long long)ktime_get_ns(), missing ? MISSING_MS : TIMEOUT_MS);
#ifdef ASR_PROJECTION_EXEC
	phase_ns = ktime_get_ns();
#endif
#ifndef ASR_P4_FULL_T5_PANEL_CACHE
	memset(p.txbuf, 0xa5, p.txbuf_bytes);
#endif
	memset(p.rxbuf, 0xa5, p.rxbuf_bytes);
#if defined(ASR_PROJECTION_REPLAY) || defined(ASR_PROJECTION_FULL_REPLAY)
		if (!projection_tx(w) ||
#ifndef ASR_PROJECTION_EXEC
		    !projection_golden(w) ||
#endif
	    w->in_len > MAX_LEN || w->out_len != REPLAY_RX_BYTES) {
		ret = -EINVAL;
		goto stop;
	}
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
	/* The payload copy initializes every submitted byte. Keep the full
	 * leading and trailing guard, including bytes left by a longer work.
	 */
	if (p.txbuf_bytes < 2 * GUARD || w->in_len > p.txbuf_bytes - 2 * GUARD) {
		ret = -EINVAL;
		goto stop;
	}
	memset(p.txbuf, 0xa5, GUARD);
	memset(p.txbuf + GUARD + w->in_len, 0xa5, p.txbuf_bytes - GUARD - w->in_len);
#endif
	memcpy(p.txbuf + GUARD, projection_tx(w), w->in_len);
#else
	for (i = 0; i < w->in_len; i++) p.txbuf[GUARD + i] = pattern(i, w->tag);
#endif
#ifdef ASR_PROJECTION_EXEC
	phase_end_ns = ktime_get_ns();
	p.work_profile.copy_ns = phase_end_ns - phase_ns;
	phase_ns = phase_end_ns;
#endif
	p.txcb.name = "TX"; p.txcb.tag = w->tag; p.txcb.epoch = p.epoch;
	p.rxcb.name = "RX"; p.rxcb.tag = w->tag; p.rxcb.epoch = p.epoch;
#ifdef ASR_BTT19_GROUP_EXEC
	p.txcb.generation = p.job_gen;
	p.rxcb.generation = p.job_gen;
#endif
	ret = m6_config(w);
	if (ret) goto stop;
#ifdef ASR_BTT19_GROUP_EXEC
	ret = btt19_cancelled();
	if (ret) goto stop;
#endif
	if (time_after_eq(jiffies, deadline)) { ret = -ETIMEDOUT; goto stop; }
	ret = submit(p.rx, p.rxdma + GUARD, cap, DMA_DEV_TO_MEM, &p.rxcb);
	if (ret) goto stop;
	cr = readl(p.regs + RX_CR); sr = readl(p.regs + RX_SR);
	addr = readl(p.regs + RX_ADDR); btt = readl(p.regs + RX_LEN);
	armed = (cr & CR_RUN) && (cr & (BIT(12) | BIT(14))) == (BIT(12) | BIT(14)) && !(cr & CR_RESET) &&
		!(sr & (SR_HALTED | SR_IDLE | SR_SG | SR_ERRORS)) &&
		addr == lower_32_bits(p.rxdma + GUARD) && btt == cap;
	trace_info(TRACE_PREFIX " %s ARM epoch=%u tag=%u cr=%08x sr=%08x addr=%08x btt=%u expected_addr=%08x expected_btt=%zu ns=%llu\n",
		run_id, p.epoch, w->tag, cr, sr, addr, btt, lower_32_bits(p.rxdma + GUARD), cap, (unsigned long long)ktime_get_ns());
	if (!armed || time_after_eq(jiffies, prep_deadline)) { ret = -EIO; goto stop; }
	if (time_after_eq(jiffies, deadline)) { ret = -ETIMEDOUT; goto stop; }
#ifdef ASR_PROJECTION_EXEC
	phase_end_ns = ktime_get_ns();
	p.work_profile.prepare_ns = phase_end_ns - phase_ns;
	phase_ns = phase_end_ns;
#endif
#ifdef ASR_PROJECTION_EXEC
	phase_ns = ktime_get_ns();
	start_when_ns = phase_ns;
#endif
#ifdef ASR_BTT19_GROUP_EXEC
	ret = btt19_cancelled();
	if (ret) goto stop;
#endif
	ret = m6_start(w);
	if (ret || time_after_eq(jiffies, prep_deadline)) { if (!ret) ret = -ETIMEDOUT; goto stop; }
	if (missing) {
		while (time_before(jiffies, deadline) && !completion_done(&p.rxcb.done) &&
		       !completion_done(&p.irq_done) && !READ_ONCE(p.unexpected_irq))
			wait_until(&p.activity, deadline);
#ifdef ASR_PROJECTION_EXEC
		if (signal_pending(current)) { ret = -ERESTARTSYS; goto stop; }
#endif
		if (completion_done(&p.rxcb.done) || completion_done(&p.irq_done) || READ_ONCE(p.unexpected_irq) ||
		    (readl(p.regs + RX_SR) & (SR_ERRORS | SR_SG | SR_HALTED | SR_IDLE))) {
			ret = -EIO;
			goto stop;
		}
		trace_info(TRACE_PREFIX " %s DEADLINE epoch=%u tag=%u ns=%llu tx_issued=0\n", run_id, p.epoch, w->tag, (unsigned long long)ktime_get_ns());
		writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
		readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
		synchronize_irq(p.irq);
		writel(ASR_M6_CMD_ABORT, p.m6 + ASR_M6_REG_COMMAND);
		goto stop;
	}
	if (time_after_eq(jiffies, deadline)) { ret = -ETIMEDOUT; goto stop; }
#ifdef ASR_PROJECTION_EXEC
	if (signal_pending(current)) { ret = -ERESTARTSYS; goto stop; }
#endif
#ifdef ASR_BTT19_GROUP_EXEC
	ret = btt19_cancelled();
	if (ret) goto stop;
#endif
	if (completion_done(&p.irq_done) || READ_ONCE(p.unexpected_irq) ||
	    (readl(p.m6 + ASR_M6_REG_STATUS) & (ASR_M6_STATUS_ERROR | ASR_M6_STATUS_ABORTED | ASR_M6_STATUS_DONE))) {
		ret = -EIO; goto stop;
	}
	trace_info(TRACE_PREFIX " %s TX_BEGIN epoch=%u tag=%u ns=%llu\n", run_id, p.epoch, w->tag, (unsigned long long)ktime_get_ns());
	ret = submit(p.tx, p.txdma + GUARD, w->in_len, DMA_MEM_TO_DEV, &p.txcb);
	if (ret) goto stop;
	trace_info(TRACE_PREFIX " %s TX_ISSUE epoch=%u tag=%u cookie=%d ns=%llu\n", run_id, p.epoch, w->tag, p.txcb.cookie, (unsigned long long)ktime_get_ns());
#ifdef ASR_PROJECTION_EXEC
	phase_end_ns = ktime_get_ns();
	p.work_profile.start_ns = phase_end_ns - phase_ns;
	p.work_profile.start_when_ns = start_when_ns;
	phase_ns = phase_end_ns;
#endif
#ifdef ASR_PROJECTION_EXEC
	wait_loop_begin_ns = ktime_get_ns();
#endif
	while (time_before(jiffies, deadline)) {
#ifdef ASR_BTT19_GROUP_EXEC
		if (READ_ONCE(p.callback_conflict)) { ret = -EIO; goto stop; }
#elif defined(ASR_PROJECTION_EXEC)
		if (signal_pending(current)) { ret = -ERESTARTSYS; break; }
#endif
		if (READ_ONCE(p.unexpected_irq) ||
		    (completion_done(&p.txcb.done) && (!p.txcb.result_valid || p.txcb.result != DMA_TRANS_NOERROR)) ||
		    (completion_done(&p.rxcb.done) && (!p.rxcb.result_valid || p.rxcb.result != DMA_TRANS_NOERROR)))
			break;
		if (completion_done(&p.irq_done) && (p.irq_status != ASR_M6_IRQ_DONE || p.irq_error))
			break;
		if (completion_done(&p.txcb.done) && completion_done(&p.rxcb.done) && completion_done(&p.irq_done))
			break;
#ifdef ASR_BTT19_GROUP_EXEC
		ret = btt19_cancelled();
		if (ret) goto stop;
#endif
		wait_until(&p.activity, deadline);
	}
	#ifdef ASR_PROJECTION_EXEC
	p.work_profile.irq_wait_ns = ktime_get_ns() - wait_loop_begin_ns;
	#endif
	tx = completion_done(&p.txcb.done) && p.txcb.result_valid &&
		p.txcb.result == DMA_TRANS_NOERROR && dma_async_is_tx_complete(p.tx, p.txcb.cookie, NULL, NULL) == DMA_COMPLETE;
	rx = completion_done(&p.rxcb.done) && p.rxcb.result_valid &&
		p.rxcb.result == DMA_TRANS_NOERROR && dma_async_is_tx_complete(p.rx, p.rxcb.cookie, NULL, NULL) == DMA_COMPLETE;
	irq = completion_done(&p.irq_done);
	#ifdef ASR_PROJECTION_EXEC
	phase_end_ns = ktime_get_ns();
	#endif
	cr = readl(p.regs + TX_SR); sr = readl(p.regs + RX_SR); actual = readl(p.regs + RX_LEN);
	state = readl(p.m6 + ASR_M6_REG_STATUS); ev = readl(p.m6 + ASR_M6_REG_IRQ_STATUS);
	in_count = readl(p.m6 + ASR_M6_REG_IN_BYTES_ACCEPTED); out_count = readl(p.m6 + ASR_M6_REG_OUT_BYTES_ACCEPTED);
	#ifdef ASR_PROJECTION_EXEC
	p.work_profile.status_readback_ns = ktime_get_ns() - phase_end_ns;
	#endif
	trace_info(TRACE_PREFIX " %s COMPLETE epoch=%u tag=%u tx_sr=%08x rx_sr=%08x actual=%u irq=%08x irq_state=%08x irq_tag=%08x status=%08x in=%u out=%u\n",
		run_id, p.epoch, w->tag, cr, sr, actual, p.irq_status, p.irq_state, p.irq_tag, state, in_count, out_count);
	if (time_after_eq(jiffies, deadline) || READ_ONCE(p.unexpected_irq) || !tx || !rx || !irq || p.irq_status != ASR_M6_IRQ_DONE || p.irq_tag != w->tag || p.irq_error ||
	    state != ASR_M6_STATUS_DONE || ev != ASR_M6_IRQ_DONE ||
	    in_count != w->in_len || out_count != w->out_len ||
	    readl(p.m6 + ASR_M6_REG_ACTIVE_TAG) != w->tag || readl(p.m6 + ASR_M6_REG_ERROR_CODE) ||
	    !(cr & SR_IDLE) || !(sr & SR_IDLE) || (cr & (SR_ERRORS | SR_SG | SR_HALTED)) ||
	    (sr & (SR_ERRORS | SR_SG | SR_HALTED)) || actual != w->out_len)
		ret = -EIO;
#ifdef ASR_BTT19_GROUP_EXEC
	if (p.txcb.generation != p.job_gen || p.rxcb.generation != p.job_gen ||
	    p.txcb.epoch != p.epoch || p.rxcb.epoch != p.epoch ||
	    p.txcb.tag != w->tag || p.rxcb.tag != w->tag)
		ret = -EIO;
#endif
#ifdef ASR_PROJECTION_EXEC
	phase_end_ns = ktime_get_ns();
	p.work_profile.wait_ns = phase_end_ns - phase_ns;
	phase_ns = phase_end_ns;
	/* LO latches the 64-bit pre-read snapshot; HI must follow before IRQ ack. */
	p.work_profile.m6_cycles = readl(p.m6 + ASR_M6_REG_ELAPSED_CYCLES_LO);
	p.work_profile.m6_cycles |= (u64)readl(p.m6 + ASR_M6_REG_ELAPSED_CYCLES_HI) << 32;
#endif
	if (!ret) {
		dma_rmb();
#ifdef ASR_PROJECTION_EXEC
		{
			bool injected = false;
			size_t fault_offset = GUARD + w->out_len;

			if (p.batch_active && test_guard_fault_once && !test_guard_fault_consumed &&
			    p.batch_band == test_guard_fault_band &&
			    w->block == ASR_PROJECTION_EXEC_CONV1 &&
			    fault_offset < p.rxbuf_bytes) {
				dmaengine_synchronize(p.tx);
				dmaengine_synchronize(p.rx);
				dma_rmb();
				test_guard_fault_consumed = true;
				p.rxbuf[fault_offset] = 0x5a;
				injected = true;
				pr_info("ASR_HYBRID TEST_GUARD_FAULT projection=conv1 band=%u work=%u side=rx offset=%zu phase=after_dma_rmb\n",
					p.batch_band, w->work, fault_offset);
			}
			guards = projection_exec_verify_buffers(w);
			if (injected)
				p.rxbuf[fault_offset] = 0xa5;
			if (!guards)
				ret = -EIO;
		}
#else
		for (i = 0; i < BUF_SIZE; i++) {
#if defined(ASR_PROJECTION_REPLAY) || defined(ASR_PROJECTION_FULL_REPLAY)
			u8 tx_expected = i >= GUARD && i < GUARD + w->in_len ? projection_tx(w)[i - GUARD] : 0xa5;
			u8 rx_expected = i >= GUARD && i < GUARD + w->out_len ? projection_golden(w)[i - GUARD] : 0xa5;
#else
			u8 tx_expected = i >= GUARD && i < GUARD + w->in_len ? pattern(i - GUARD, w->tag) : 0xa5;
			u8 rx_expected = i >= GUARD && i < GUARD + w->out_len ? pattern(i - GUARD, w->tag) : 0xa5;
#endif
			if (p.txbuf[i] != tx_expected || p.rxbuf[i] != rx_expected) { guards = false; ret = -EIO; break; }
		}
#endif
		if (!ret) {
#if defined(ASR_PROJECTION_REPLAY) || defined(ASR_PROJECTION_FULL_REPLAY)
			golden = true;
#endif
		}
		if (time_after_eq(jiffies, deadline)) ret = -ETIMEDOUT;
	}
#ifdef ASR_PROJECTION_EXEC
	phase_end_ns = ktime_get_ns();
	p.work_profile.verify_ns = phase_end_ns - phase_ns;
	phase_ns = phase_end_ns;
#endif
	if (!ret) {
#if defined(ASR_P4_FULL_T5_PANEL_CACHE) && !defined(ASR_PROJECTION_EXEC)
		/* Timestamp completion before the read-only M6 cycle snapshot. */
		diagnostic_complete_ns = ktime_get_ns();
		diagnostic_cycles_lo = readl(p.m6 + ASR_M6_REG_ELAPSED_CYCLES_LO);
		diagnostic_cycles_hi = readl(p.m6 + ASR_M6_REG_ELAPSED_CYCLES_HI);
		diagnostic_cycles = ((u64)diagnostic_cycles_hi << 32) | diagnostic_cycles_lo;
		pr_info(TRACE_PREFIX " %s M6_CYCLES tag=%u cycles=%llu complete_ns=%llu lo=%08x hi=%08x\n",
			run_id, w->tag, (unsigned long long)diagnostic_cycles,
			(unsigned long long)diagnostic_complete_ns,
			diagnostic_cycles_lo, diagnostic_cycles_hi);
#endif
		#ifdef ASR_PROJECTION_EXEC
		phase_end_ns = ktime_get_ns();
		#endif
#ifdef ASR_BTT19_GROUP_EXEC
		retire_deadline = btt19_arm_stop_watchdog();
		btt19_fence_dma_irqs();
#endif
		dmaengine_synchronize(p.tx); dmaengine_synchronize(p.rx);
		synchronize_irq(p.irq);
#ifdef ASR_BTT19_GROUP_EXEC
		cr = readl(p.regs + TX_SR);
		sr = readl(p.regs + RX_SR);
		if (READ_ONCE(p.callback_conflict) || READ_ONCE(p.unexpected_irq) ||
		    !(cr & SR_IDLE) || !(sr & SR_IDLE) ||
		    ((cr | sr) & (SR_ERRORS | SR_SG | SR_HALTED | GENMASK(14, 12))) ||
		    readl(p.m6 + ASR_M6_REG_STATUS) != ASR_M6_STATUS_DONE ||
		    readl(p.m6 + ASR_M6_REG_IRQ_STATUS) != ASR_M6_IRQ_DONE ||
		    readl(p.m6 + ASR_M6_REG_ACTIVE_TAG) != w->tag ||
		    readl(p.m6 + ASR_M6_REG_ERROR_CODE) ||
		    readl(p.regs + RX_LEN) != w->out_len) {
			ret = -EIO;
			btt19_stop_watchdog_expired(retire_deadline);
			goto stop;
		}
#endif
		#ifdef ASR_PROJECTION_EXEC
		p.work_profile.callback_sync_ns = ktime_get_ns() - phase_end_ns;
		phase_end_ns = ktime_get_ns();
		#endif
		writel(ASR_M6_IRQ_DONE, p.m6 + ASR_M6_REG_IRQ_STATUS);
		if (readl_poll_timeout(p.m6 + ASR_M6_REG_STATUS, state,
			!state && !readl(p.m6 + ASR_M6_REG_IRQ_STATUS), 10, 100000))
			ret = -EIO;
#ifdef ASR_BTT19_GROUP_EXEC
		if (btt19_stop_watchdog_expired(retire_deadline) && !ret)
			ret = -ETIMEDOUT;
		if (!ret)
			btt19_unfence_dma_irqs();
#endif
		#ifdef ASR_PROJECTION_EXEC
		p.work_profile.ack_readback_ns = ktime_get_ns() - phase_end_ns;
		#endif
	}
#ifdef ASR_PROJECTION_EXEC
	phase_end_ns = ktime_get_ns();
	p.work_profile.ack_ns = phase_end_ns - phase_ns;
	p.work_profile.tx_when_ns = p.txcb.when_ns;
	p.work_profile.rx_when_ns = p.rxcb.when_ns;
	p.work_profile.pl_when_ns = p.irq_when_ns;
#endif
stop:
#ifdef ASR_BTT19_GROUP_EXEC
	/* The group ioctl owns recovery and the private two-panel result. */
	if (ret)
		return ret;
#endif
	if (missing || ret) {
		writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
		readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
		synchronize_irq(p.irq);
		if (readl(p.m6 + ASR_M6_REG_STATUS) & ASR_M6_STATUS_BUSY)
			writel(ASR_M6_CMD_ABORT, p.m6 + ASR_M6_REG_COMMAND);
		if (!stop_and_prove()) { p.quarantine = true; return -EBUSY; }
		if (ret) {
			/* DMA is stopped: retire/mask the old interrupt before cleanup. */
			reset_local();
			return ret;
		}
		if (missing && !ret) {
			if (readl_poll_timeout(p.m6 + ASR_M6_REG_STATUS, state,
				!(state & ASR_M6_STATUS_BUSY), 100, 1000000) ||
			    state != ASR_M6_STATUS_ABORTED || completion_done(&p.rxcb.done) ||
			    readl(p.m6 + ASR_M6_REG_IRQ_STATUS) != ASR_M6_IRQ_ABORTED ||
			    readl(p.m6 + ASR_M6_REG_ERROR_CODE) ||
			    readl(p.m6 + ASR_M6_REG_IN_BYTES_ACCEPTED) ||
			    readl(p.m6 + ASR_M6_REG_OUT_BYTES_ACCEPTED)) ret = -EIO;
			trace_info(TRACE_PREFIX " %s ABORT tag=%u status=%08x rx_callback=%d\n",
				run_id, w->tag, state, completion_done(&p.rxcb.done));
			if (ret) reset_local();
		}
	}
	if (!missing && !ret)
#ifdef ASR_PROJECTION_FULL_REPLAY
		trace_info(TRACE_PREFIX " %s WORK_COMPLETE projection=%s epoch=%u tag=%u block=%u shape=%u work=%u in=%u out=%u actual=%u armed=%d start=1 tx=%d rx=%d m6=%d golden=%d guards=%d pass=1\n",
			run_id, projection, p.epoch, w->tag, w->block, w->shape, w->work,
			w->in_len, w->out_len, actual, armed, tx, rx, irq, golden, guards);
#elif defined(ASR_PROJECTION_REPLAY)
		pr_info(RESULT_PREFIX " %s %s block=%u shape=%u work=%u in=%u out=%u actual=%u armed=%d start=1 tx=%d rx=%d m6=%d golden=%d guards=%d pass=1\n",
			run_id, retry ? "RETRY projection=ffn3" : (w->block == ASR_M6_WORK_OUT_0_BLOCK_ID ? "OUT" : "FFN3"),
			w->block, w->shape, w->work, w->in_len, w->out_len, actual, armed, tx, rx, irq, golden, guards);
#else
		pr_info(RESULT_PREFIX " %s %s in=%u out=%u actual=%u armed=%d start=1 tx=%d rx=%d pl=%d guards=%d pass=1\n",
			run_id, retry ? "RETRY" : (w->in_len == ASR_M6_WORK_SYNTH_FULL_EXPECT_IN_BYTES ? "FULL" : "TAIL"),
			w->in_len, w->out_len, actual, armed, tx, rx, irq, guards);
#endif
	return ret;
}

static bool timeout_guards(const struct work_case *w)
{
	size_t i;

	dma_rmb();
	if (completion_done(&p.rxcb.done)) return false;
	for (i = 0; i < BUF_SIZE; i++) {
#if defined(ASR_PROJECTION_REPLAY) || defined(ASR_PROJECTION_FULL_REPLAY)
		u8 expected = i >= GUARD && i < GUARD + w->in_len ? projection_tx(w)[i - GUARD] : 0xa5;
#else
		u8 expected = i >= GUARD && i < GUARD + w->in_len ? pattern(i - GUARD, w->tag) : 0xa5;
#endif
		if (p.txbuf[i] != expected || p.rxbuf[i] != 0xa5) return false;
	}
	return true;
}

static void cleanup(void)
{
	if (p.irq_requested) free_irq(p.irq, &p);
#ifdef ASR_BTT19_GROUP_EXEC
	if (p.fclk)
		clk_put(p.fclk);
	btt19_unfence_dma_irqs();
#endif
#ifdef ASR_PROJECTION_EXEC
	{
		unsigned int i;

		for (i = 0; i < ARRAY_SIZE(p.exec_tx); ++i) {
			if (p.exec_tx[i].cpu)
				dma_free_coherent(p.dma_dev, p.exec_tx[i].bytes,
						  p.exec_tx[i].cpu, p.exec_tx[i].dma);
			memset(&p.exec_tx[i], 0, sizeof(p.exec_tx[i]));
		}
		if (p.exec_rx.cpu)
			dma_free_coherent(p.dma_dev, p.exec_rx.bytes,
					  p.exec_rx.cpu, p.exec_rx.dma);
		memset(&p.exec_rx, 0, sizeof(p.exec_rx));
		p.txbuf = p.rxbuf = NULL;
		p.txbuf_bytes = p.rxbuf_bytes = 0;
	}
#else
	if (p.rxbuf) dma_free_coherent(p.dma_dev, BUF_SIZE, p.rxbuf, p.rxdma);
	if (p.txbuf) dma_free_coherent(p.dma_dev, BUF_SIZE, p.txbuf, p.txdma);
#endif
	if (p.regs) iounmap(p.regs);
	if (p.m6) iounmap(p.m6);
	if (p.gpio) iounmap(p.gpio);
	if (p.m6_region) release_mem_region(ASR_M6_JOINT_M6_BASE, ASR_M6_JOINT_WINDOW_BYTES);
	if (p.gpio_region) release_mem_region(ASR_M6_JOINT_GPIO_BASE, ASR_M6_JOINT_WINDOW_BYTES);
	if (p.rx) dma_release_channel(p.rx);
	if (p.tx) dma_release_channel(p.tx);
	if (p.dma_dev) put_device(p.dma_dev);
#if defined(ASR_PROJECTION_REPLAY) || defined(ASR_PROJECTION_FULL_REPLAY)
	if (p.vectors) release_firmware(p.vectors);
#endif
	if (p.consumer) put_device(&p.consumer->dev);
#ifdef ASR_PROJECTION_FULL_REPLAY
	kfree(p.aggregate);
	if (p.full_success)
		pr_info(RESULT_PREFIX " %s FINAL_STOP projection=%s works=%u mm2s_halted=1 s2mm_halted=1 callbacks_drained=1 irq_drained=1 m6_reset=1 buffers_freed=1 channels_released=1 firmware_released=1 pass=1\n",
			run_id, projection, p.completed_works);
#endif
}

#ifdef ASR_PROJECTION_EXEC
static size_t exec_expected_tx_bytes(u32 id)
{
	const struct asr_full_replay_record *records;
	size_t total = 0;
	unsigned int i;

	if (id == ASR_PROJECTION_EXEC_OUT)
		records = asr_p4_full_out_records;
	else if (id == ASR_PROJECTION_EXEC_FFN3)
		records = asr_p4_full_ffn3_records;
	else if (id == ASR_PROJECTION_EXEC_CONV1)
	{
#if ASR_P4_FULL_CONV1_WORK_COUNT > 0
		records = asr_p4_full_conv1_records;
	#else
		return 0;
#endif
	}
	else
		return 0;
	for (i = 0; i < (id == ASR_PROJECTION_EXEC_CONV1 ?
			ASR_P4_FULL_CONV1_WORK_COUNT : ASR_P4_EXEC_WORK_COUNT); ++i) {
		u32 expected_block = id == ASR_PROJECTION_EXEC_OUT ? 1u :
			(id == ASR_PROJECTION_EXEC_FFN3 ? 2u : ASR_PROJECTION_EXEC_CONV1);
		u32 expected_in = id == ASR_PROJECTION_EXEC_CONV1 ? 4104u : 0u;

		if (records[i].work != i || records[i].shape != 1u ||
		    records[i].block != expected_block ||
		    records[i].out_len != ASR_P4_EXEC_TILE_BYTES ||
		    !records[i].in_len || records[i].in_len > MAX_LEN ||
		    (expected_in && records[i].in_len != expected_in))
			return 0;
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
		if (id != ASR_PROJECTION_EXEC_OUT && id != ASR_PROJECTION_EXEC_FFN3)
			return 0;
		if (records[i].cache_cmd != ((i == 0u || i == 12u) ? 1u : 2u) ||
		    records[i].job_last != (i == 23u) ||
		    records[i].in_len != (id == ASR_PROJECTION_EXEC_OUT ?
			((i == 0u || i == 12u) ? 77832u : 38920u) :
			((i == 0u || i == 12u) ? 20488u : 10248u)))
			return 0;
#endif
		if (id == ASR_PROJECTION_EXEC_CONV1 &&
		    (records[i].m0 != 0u || records[i].n0 != 16u * i ||
		     records[i].m_valid != 16u || records[i].n_valid != 16u ||
		     records[i].m0 + records[i].m_valid > 16u ||
		     records[i].n0 + records[i].n_valid > 384u))
			return 0;
		total += records[i].in_len;
	}
	if (id == ASR_PROJECTION_EXEC_CONV1 && total != 98496u)
		return 0;
	return total;
}

static unsigned int exec_projection_slot(u32 id)
{
	if (id == ASR_PROJECTION_EXEC_OUT)
		return 0;
	if (id == ASR_PROJECTION_EXEC_FFN3)
		return 1;
	if (id == ASR_PROJECTION_EXEC_CONV1)
		return 2;
	return 3;
}

#ifndef ASR_BTT19_GROUP_EXEC
static size_t exec_work_tx_capacity(u32 id, bool hits_only)
{
	const struct asr_full_replay_record *records;
	unsigned int count, i;
	size_t max = 0;

	if (id == ASR_PROJECTION_EXEC_OUT) {
		records = asr_p4_full_out_records;
		count = ASR_P4_FULL_OUT_WORK_COUNT;
	} else if (id == ASR_PROJECTION_EXEC_FFN3) {
		records = asr_p4_full_ffn3_records;
		count = ASR_P4_FULL_FFN3_WORK_COUNT;
	} else if (id == ASR_PROJECTION_EXEC_CONV1) {
#if ASR_P4_FULL_CONV1_WORK_COUNT > 0
		records = asr_p4_full_conv1_records;
		count = ASR_P4_FULL_CONV1_WORK_COUNT;
#else
		return 0;
#endif
	} else {
		return 0;
	}
	for (i = 0; i < count; ++i) {
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
		if (hits_only && records[i].cache_cmd != 2u)
			continue;
#else
		if (hits_only)
			return 0;
#endif
		max = max_t(size_t, max, records[i].in_len);
	}
	return max;
}
#endif

static int projection_exec_alloc_tx(struct exec_dma_buffer *buf, size_t work_bytes)
{
	buf->bytes = GUARD + work_bytes + 64u;
	buf->cpu = dma_alloc_coherent(p.dma_dev, buf->bytes, &buf->dma, GFP_KERNEL);
	if (!buf->cpu)
		return -ENOMEM;
	if (upper_32_bits((u64)buf->dma + buf->bytes - 1) ||
	    !IS_ALIGNED(buf->dma + GUARD, 8))
		return -ERANGE;
	return 0;
}

static int projection_exec_alloc_buffers(void)
{
#ifndef ASR_BTT19_GROUP_EXEC
	static const u32 projection_ids[] = {
		ASR_PROJECTION_EXEC_OUT, ASR_PROJECTION_EXEC_FFN3,
		ASR_PROJECTION_EXEC_CONV1,
	};
	unsigned int i;
#endif
	int ret;

#ifdef ASR_BTT19_GROUP_EXEC
	ret = projection_exec_alloc_tx(&p.exec_tx[0], MAX_LEN);
	if (ret)
		return ret;
	if (btt19_exact_tx_slots) {
		const u32 ffn3_bytes = asr_btt19_groups[2].tx_bytes;

		if (!ffn3_bytes || ffn3_bytes > MAX_LEN ||
		    ffn3_bytes != asr_btt19_groups[3].tx_bytes ||
		    asr_btt19_groups[0].tx_bytes != MAX_LEN ||
		    asr_btt19_groups[1].tx_bytes != MAX_LEN)
			return -EINVAL;
		ret = projection_exec_alloc_tx(&p.exec_tx[1], ffn3_bytes);
		if (ret)
			return ret;
	}
#else
	for (i = 0; i < ARRAY_SIZE(projection_ids); ++i) {
		size_t work_bytes = exec_work_tx_capacity(projection_ids[i], false);

		if (!work_bytes)
			continue;
		ret = projection_exec_alloc_tx(&p.exec_tx[i], work_bytes);
		if (ret)
			return ret;
	}
#if defined(ASR_P4_FULL_T5_PANEL_CACHE) && defined(ASR_U1_EXACT_TX_SLOTS)
	for (i = 0; i < 2; ++i) {
		size_t work_bytes = exec_work_tx_capacity(projection_ids[i], true);

		if (!work_bytes)
			return -EINVAL;
		ret = projection_exec_alloc_tx(&p.exec_tx[EXEC_TX_OUT_HIT_SLOT + i],
					       work_bytes);
		if (ret)
			return ret;
	}
#endif
#endif
	p.exec_rx.bytes = GUARD + REPLAY_RX_BYTES + 64u;
	p.exec_rx.cpu = dma_alloc_coherent(p.dma_dev, p.exec_rx.bytes,
					   &p.exec_rx.dma, GFP_KERNEL);
	if (!p.exec_rx.cpu)
		return -ENOMEM;
	if (upper_32_bits((u64)p.exec_rx.dma + p.exec_rx.bytes - 1) ||
	    !IS_ALIGNED(p.exec_rx.dma + GUARD, 8))
		return -ERANGE;
	return 0;
}

#if defined(ASR_P4_FULL_T5_PANEL_CACHE) && defined(ASR_U1_EXACT_TX_SLOTS)
static int projection_exec_select_t5_tx(const struct work_case *w)
{
	unsigned int slot;
	struct exec_dma_buffer *buf;

	switch (w->block) {
	case ASR_PROJECTION_EXEC_OUT:
		slot = w->full_record->cache_cmd == 2u ? EXEC_TX_OUT_HIT_SLOT : 0u;
		break;
	case ASR_PROJECTION_EXEC_FFN3:
		slot = w->full_record->cache_cmd == 2u ? EXEC_TX_FFN_HIT_SLOT : 1u;
		break;
	default:
		return -EINVAL;
	}
	buf = &p.exec_tx[slot];
	if (!buf->cpu || buf->bytes != GUARD + w->in_len + 64u)
		return -EINVAL;
	p.txbuf = buf->cpu;
	p.txdma = buf->dma;
	p.txbuf_bytes = buf->bytes;
	return 0;
}
#endif

static int projection_exec_select_buffers(u32 id)
{
	unsigned int slot = exec_projection_slot(id);

	if (slot >= ARRAY_SIZE(p.exec_tx) || !p.exec_tx[slot].cpu || !p.exec_rx.cpu)
		return -EINVAL;
	p.txbuf = p.exec_tx[slot].cpu;
	p.txdma = p.exec_tx[slot].dma;
	p.txbuf_bytes = p.exec_tx[slot].bytes;
	p.rxbuf = p.exec_rx.cpu;
	p.rxdma = p.exec_rx.dma;
	p.rxbuf_bytes = p.exec_rx.bytes;
	return 0;
}

static int projection_exec_open(struct inode *inode, struct file *file)
{
	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
#ifdef ASR_BTT19_GROUP_EXEC
	if (READ_ONCE(exec_offline) || !btt19_clock_ready())
		return -ESHUTDOWN;
#endif
	if (atomic_cmpxchg(&exec_opened, 0, 1))
		return -EBUSY;
	return nonseekable_open(inode, file);
}

static int projection_exec_reacquire_channels(void)
{
	int ret;

	if (p.rx) {
		dma_release_channel(p.rx);
		p.rx = NULL;
	}
	if (p.tx) {
		dma_release_channel(p.tx);
		p.tx = NULL;
	}
	p.tx = dma_request_chan(&p.consumer->dev, "mm2s");
	if (IS_ERR(p.tx)) {
		ret = PTR_ERR(p.tx);
		p.tx = NULL;
		return ret;
	}
	p.rx = dma_request_chan(&p.consumer->dev, "s2mm");
	if (IS_ERR(p.rx)) {
		ret = PTR_ERR(p.rx);
		p.rx = NULL;
		dma_release_channel(p.tx);
		p.tx = NULL;
		return ret;
	}
	if (dmaengine_get_dma_device(p.tx) != p.dma_dev ||
	    dmaengine_get_dma_device(p.rx) != p.dma_dev || !ready_to_start())
		return -EIO;
#ifdef ASR_BTT19_GROUP_EXEC
	if ((readl(p.regs + TX_SR) | readl(p.regs + RX_SR)) & GENMASK(14, 12))
		return -EIO;
	btt19_unfence_dma_irqs();
#endif
	return 0;
}

/* exec_lock protects session state and all submissions to the retained channels. */
static bool exec_needs_stop, exec_needs_rearm;

static bool projection_exec_job_idle(void)
{
	const u32 cr_mask = CR_RUN | CR_RESET | BIT(12) | BIT(14);
	const u32 cr_ready = CR_RUN | BIT(12) | BIT(14);
	const u32 sr_mask = SR_IDLE | SR_HALTED | SR_SG | SR_ERRORS | GENMASK(14, 12);

	return (readl(p.regs + TX_CR) & cr_mask) == cr_ready &&
	       (readl(p.regs + RX_CR) & cr_mask) == cr_ready &&
	       (readl(p.regs + TX_SR) & sr_mask) == SR_IDLE &&
	       (readl(p.regs + RX_SR) & sr_mask) == SR_IDLE &&
	       !readl(p.m6 + ASR_M6_REG_STATUS) &&
	       !readl(p.m6 + ASR_M6_REG_IRQ_STATUS);
}

static void projection_exec_quarantine(void)
{
	p.quarantine = true;
	exec_offline = true;
	if (!p.pinned) {
		__module_get(THIS_MODULE);
		p.pinned = true;
	}
	pr_err("ASR_HYBRID M5_OFFLINE job_id=%llu reason=stop_unproved resources_retained=1\n",
	       (unsigned long long)p.job_id);
}

static bool projection_exec_stop_session(void)
{
#ifdef ASR_BTT19_GROUP_EXEC
	bool stopped, expired;
	unsigned long deadline;

	if (p.quarantine)
		return false;
	deadline = btt19_arm_stop_watchdog();
	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	synchronize_irq(p.irq);
	if (readl(p.m6 + ASR_M6_REG_STATUS) & ASR_M6_STATUS_BUSY)
		writel(ASR_M6_CMD_ABORT, p.m6 + ASR_M6_REG_COMMAND);
	stopped = stop_and_prove() && reset_local();
	expired = btt19_stop_watchdog_expired(deadline);
	if (!stopped) {
		projection_exec_quarantine();
		return false;
	}
	if (expired) {
		WRITE_ONCE(exec_offline, true);
		exec_needs_stop = false;
		exec_needs_rearm = false;
		pr_info("ASR_BTT19 late stop proof permits cleanup; device remains offline\n");
		return false;
	}
	pr_info("ASR_BTT19 STOP job_id=%llu mm2s_halted=1 s2mm_halted=1 provider_irqs_drained=1 callbacks_drained=1 m6_reset=1\n",
		(unsigned long long)p.job_id);
#else
	if (p.quarantine || !stop_and_prove() || !reset_local()) {
		projection_exec_quarantine();
		return false;
	}
#endif
	exec_needs_stop = false;
	/* Shared DMA reset clears the peer channel's interrupt enables. */
	exec_needs_rearm = true;
	return true;
}

static int projection_exec_release(struct inode *inode, struct file *file)
{
	mutex_lock(&exec_lock);
	if (exec_needs_stop && !p.quarantine)
		projection_exec_stop_session();
	atomic_set(&exec_opened, 0);
	mutex_unlock(&exec_lock);
	return 0;
}

static void projection_exec_profile_vector(u64 job_id, const char *name,
					   const u64 *values)
{
	unsigned int base, i;
	char values_text[512];

	for (base = 0; base < ASR_P4_EXEC_WORK_COUNT; base += 24) {
		size_t len = 0;
		values_text[0] = '\0';
		for (i = base; i < base + 24 && i < ASR_P4_EXEC_WORK_COUNT; ++i)
			len += scnprintf(values_text + len, sizeof(values_text) - len,
					 "%s%llu", i == base ? "" : ",",
					 (unsigned long long)values[i]);
		pr_info("ASR_HYBRID PROFILE_VECTOR job_id=%llu metric=%s first=%u values=%s\n",
			(unsigned long long)job_id, name, base, values_text);
	}
}

static int projection_exec_batch_cancelled(u64 cancel_ptr)
{
	u8 value;

	if (get_user(value, (const u8 __user *)u64_to_user_ptr(cancel_ptr)))
		return -EFAULT;
	if (value > 1)
		return -EINVAL;
	return value ? -ECANCELED : 0;
}

#ifdef ASR_BTT19_GROUP_EXEC
static long btt19_projection_ioctl(unsigned long arg)
{
	struct asr_projection_exec_u3_request u3;
	struct asr_projection_exec_request *req = &u3.run;
	const struct asr_btt19_group_record *groups;
	void __user *request = (void __user *)arg;
	u8 *input;
	u32 tag, tx_bytes = 0, rx_bytes = 0;
	unsigned int i;
	int ret;

	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
	if (READ_ONCE(exec_offline))
		return -ESHUTDOWN;
	if (copy_from_user(&u3, request, sizeof(u3)))
		return -EFAULT;
	if (req->projection == ASR_PROJECTION_EXEC_OUT)
		groups = &asr_btt19_groups[0];
	else if (req->projection == ASR_PROJECTION_EXEC_FFN3)
		groups = &asr_btt19_groups[2];
	else
		return -EINVAL;
	if (req->job_id || req->completed_works || !req->tx_ptr || !req->rx_ptr || !u3.cancel_ptr)
		return -EINVAL;
	if (upper_32_bits(req->tx_ptr | req->rx_ptr | u3.cancel_ptr) ||
	    !access_ok(u64_to_user_ptr(req->tx_ptr), req->tx_bytes) ||
	    !access_ok(u64_to_user_ptr(req->rx_ptr), req->rx_bytes))
		return -EFAULT;
	for (i = 0; i < 2; ++i) {
		const struct asr_btt19_group_record *g = &groups[i];

		if (g->block_id != req->projection || g->job_tx_offset_bytes != tx_bytes ||
		    g->job_rx_offset_bytes != rx_bytes || !g->tx_bytes ||
		    !g->rx_bytes || g->tx_bytes > MAX_LEN || g->rx_bytes > REPLAY_RX_BYTES ||
		    (g->tx_bytes | g->rx_bytes) & 7u)
			return -EINVAL;
		tx_bytes += g->tx_bytes;
		rx_bytes += g->rx_bytes;
	}
	if (req->tx_bytes != tx_bytes || req->rx_bytes != rx_bytes ||
	    rx_bytes != ASR_PROJECTION_EXEC_RX_BYTES)
		return -EINVAL;
	ret = projection_exec_batch_cancelled(u3.cancel_ptr);
	if (ret)
		return ret;
	if (mutex_lock_interruptible(&exec_lock))
		return -ERESTARTSYS;
	input = NULL;
	if (!exec_initialized || READ_ONCE(exec_offline) || p.quarantine ||
	    !btt19_clock_ready()) {
		ret = -ESHUTDOWN;
		goto out;
	}
	p.cancel_ptr = u3.cancel_ptr;
	ret = btt19_cancelled();
	if (ret)
		goto out;
	input = vmemdup_user(u64_to_user_ptr(req->tx_ptr), tx_bytes);
	if (IS_ERR(input)) {
		ret = PTR_ERR(input);
		input = NULL;
		goto out;
	}
	if (exec_needs_rearm) {
		ret = projection_exec_reacquire_channels();
		if (ret) {
			WRITE_ONCE(exec_offline, true);
			goto out;
		}
		exec_needs_rearm = false;
	}
	if (exec_needs_stop ? !projection_exec_job_idle() : !ready_to_start()) {
		ret = -EBUSY;
		goto out;
	}
	tag = atomic_read(&exec_tag_sequence);
	p.job_gen = atomic64_inc_return(&exec_job_sequence);
	if (!p.job_gen || !tag || tag > U32_MAX - (2 * ASR_BTT19_LEAF_COUNT - 1)) {
		WRITE_ONCE(exec_offline, true);
		ret = -EOVERFLOW;
		goto out;
	}
	atomic_set(&exec_tag_sequence, tag + 2 * ASR_BTT19_LEAF_COUNT);
	p.job_id = p.job_gen;
	p.user_tx = input;
	p.user_tx_bytes = tx_bytes;
	/* Bind the slot once per job under exec_lock, after prior retirement. */
	ret = projection_exec_select_buffers(btt19_exact_tx_slots ?
					    req->projection : ASR_PROJECTION_EXEC_OUT);
	if (ret)
		goto out;
	for (i = 0; i < 2; ++i) {
		const struct asr_btt19_group_record *g = &groups[i];
		struct work_case work = {
			.block = g->block_id, .shape = g->shape_id, .work = g->selector,
			.in_len = g->tx_bytes, .out_len = g->rx_bytes,
			.tag = tag + i * ASR_BTT19_LEAF_COUNT,
		};

		ret = btt19_cancelled();
		if (ret && !i)
			goto out;
		if (ret)
			goto recover;
		exec_needs_stop = true;
		p.user_tx_offset = g->job_tx_offset_bytes;
		ret = t5_program_job_generation();
		if (!ret)
			ret = run_work(&work, false, false);
		if (ret)
			goto recover;
		memcpy(p.aggregate + g->job_rx_offset_bytes, p.rxbuf + GUARD, g->rx_bytes);
		if (profile_detail)
			pr_info("ASR_BTT19 GROUP job_id=%llu tag=%u selector=%08x tx=%u rx=%u cycles=%llu tx_slot_bytes=%zu tx_tail_bytes=%zu stage_ns=%llu verify_ns=%llu\n",
				(unsigned long long)p.job_id, work.tag, work.work, work.in_len,
				work.out_len, (unsigned long long)p.work_profile.m6_cycles,
				p.txbuf_bytes, p.txbuf_bytes - GUARD - work.in_len,
				(unsigned long long)p.work_profile.copy_ns,
				(unsigned long long)p.work_profile.verify_ns);
	}
	ret = btt19_cancelled();
	if (ret)
		goto recover;
	/* Userspace receives only private scratch. HAL publishes after final arbitration. */
	if (copy_to_user(u64_to_user_ptr(req->rx_ptr), p.aggregate, rx_bytes)) {
		ret = -EFAULT;
		goto recover;
	}
	ret = btt19_cancelled();
	if (ret)
		goto recover;
	req->completed_works = 2 * ASR_BTT19_LEAF_COUNT;
	req->job_id = p.job_id;
	if (copy_to_user(request, &u3, sizeof(u3))) {
		ret = -EFAULT;
		goto recover;
	}
	goto out;

recover:
	pr_err("ASR_BTT19 job_id=%llu group=%u first_error=%d\n",
	       (unsigned long long)p.job_id, i, ret);
	/* A signal after accepting a group may not transparently replay the job. */
	if (ret == -ERESTARTSYS)
		ret = -EINTR;
	if (projection_exec_stop_session()) {
		if (!++p.epoch)
			projection_exec_quarantine();
	} else {
		ret = -ESHUTDOWN;
	}
out:
	p.cancel_ptr = 0;
	p.user_tx = NULL;
	p.user_tx_offset = 0;
	p.user_tx_bytes = 0;
	memzero_explicit(p.aggregate, p.aggregate_bytes);
	mutex_unlock(&exec_lock);
	kvfree(input);
	return ret;
}
#endif

static long projection_exec_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct asr_projection_exec_request req;
	struct asr_projection_exec_conv1_batch_request batch_req;
	const char *name;
	u8 *input = NULL;
	u8 *batch_output = NULL;
	bool batch;
	u64 cancel_ptr = 0;
	size_t expected;
	u64 job_id;
	u32 tag_base;
	u64 snapshot_begin_ns, snapshot_ns, work_begin_ns, work_ns;
	u64 stop_begin_ns, stop_ns, copyout_begin_ns, copyout_ns;
	u64 ioctl_start_ns, ioctl_end_ns;
	u64 total_cycles = 0;
	u32 total_works = 0;
	unsigned int work;
	int ret;

#ifdef ASR_BTT19_GROUP_EXEC
	if (cmd == ASR_PROJECTION_EXEC_U3_RUN)
		return btt19_projection_ioctl(arg);
	return -ENOTTY;
#endif
	ioctl_start_ns = ktime_get_ns();
	batch = cmd == ASR_PROJECTION_EXEC_CONV1_BATCH;
	if (!batch && cmd != ASR_PROJECTION_EXEC_RUN)
		return -ENOTTY;
	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
	if (batch) {
		if (copy_from_user(&batch_req, (void __user *)arg, sizeof(batch_req)))
			return -EFAULT;
		req = batch_req.run;
		cancel_ptr = batch_req.cancel_ptr;
	} else if (copy_from_user(&req, (void __user *)arg, sizeof(req))) {
		return -EFAULT;
	}
	if (req.completed_works || req.job_id || !req.tx_ptr || !req.rx_ptr ||
	    req.rx_bytes != (batch ? ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES :
				ASR_PROJECTION_EXEC_RX_BYTES))
		return -EINVAL;
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
	if (batch || req.projection == ASR_PROJECTION_EXEC_CONV1)
		return -EINVAL;
#endif
	if (upper_32_bits(req.tx_ptr) || upper_32_bits(req.rx_ptr) ||
	    (batch && (!cancel_ptr || upper_32_bits(cancel_ptr))))
		return -EFAULT;
	if (batch && req.projection != ASR_PROJECTION_EXEC_CONV1)
		return -EINVAL;
	expected = batch ? ASR_PROJECTION_EXEC_CONV1_BATCH_TX_BYTES :
		exec_expected_tx_bytes(req.projection);
	if (!expected || req.tx_bytes != expected)
		return -EMSGSIZE;
	if (batch) {
		ret = projection_exec_batch_cancelled(cancel_ptr);
		if (ret)
			return ret;
#if ASR_P4_FULL_CONV1_WORK_COUNT > 0
		batch_output = kvzalloc(ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES, GFP_KERNEL);
		if (!batch_output)
			return -ENOMEM;
#else
		return -EINVAL;
#endif
	}
	snapshot_begin_ns = ktime_get_ns();
	input = vmemdup_user(u64_to_user_ptr(req.tx_ptr), expected);
	if (IS_ERR(input)) {
		ret = PTR_ERR(input);
		input = NULL;
		goto free_batch;
	}
	snapshot_ns = ktime_get_ns() - snapshot_begin_ns;
	if (mutex_lock_interruptible(&exec_lock)) {
		ret = -ERESTARTSYS;
		goto free_batch;
	}
	if (!exec_initialized || exec_offline || p.quarantine) {
		ret = -ESHUTDOWN;
		goto out;
	}
	if (signal_pending(current)) {
		ret = -ERESTARTSYS;
		goto out;
	}
	if (exec_needs_rearm) {
		ret = projection_exec_reacquire_channels();
		if (ret) {
			/* The last session proved stop. No new transfer was submitted. */
			exec_offline = true;
			pr_err("ASR_HYBRID M5_OFFLINE reason=rearm_failed result=%d\n", ret);
			goto out;
		}
		exec_needs_rearm = false;
	}
	if (req.projection == ASR_PROJECTION_EXEC_OUT) {
		projection = "out";
		name = "1";
	} else if (req.projection == ASR_PROJECTION_EXEC_FFN3) {
		projection = "ffn3";
		name = "2";
	} else if (req.projection == ASR_PROJECTION_EXEC_CONV1) {
		projection = "conv1";
		name = "174";
	} else {
		ret = -EINVAL;
		goto out;
	}
	/* Fresh or rearmed channels are halted before their first DMA submit. */
	if (exec_needs_stop ? !projection_exec_job_idle() : !ready_to_start()) {
		ret = -EBUSY;
		goto out;
	}
	ret = projection_exec_select_buffers(req.projection);
	if (ret)
		goto out;
	job_id = atomic64_inc_return(&exec_job_sequence);
	tag_base = atomic_read(&exec_tag_sequence);
	if (tag_base == 0 || tag_base > U32_MAX -
	    ((batch ? ASR_PROJECTION_EXEC_CONV1_BATCH_WORKS : ASR_P4_EXEC_WORK_COUNT) - 1u)) {
		ret = -EOVERFLOW;
		exec_offline = true;
		goto out;
	}
	atomic_add(batch ? ASR_PROJECTION_EXEC_CONV1_BATCH_WORKS : ASR_P4_EXEC_WORK_COUNT,
		   &exec_tag_sequence);
	p.job_id = job_id;
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
	p.job_gen = job_id;
#endif
	p.tag_base = tag_base;
	p.user_tx = input;
	p.user_tx_bytes = expected;
	p.user_tx_offset = 0;
	p.completed_works = 0;
	memset(p.profile_phase_ns, 0, sizeof(p.profile_phase_ns));
	memset(p.profile_cycles, 0, sizeof(p.profile_cycles));
	memset(p.profile_tx_delta_ns, 0, sizeof(p.profile_tx_delta_ns));
	memset(p.profile_rx_delta_ns, 0, sizeof(p.profile_rx_delta_ns));
	memset(p.profile_pl_delta_ns, 0, sizeof(p.profile_pl_delta_ns));
	memset(p.profile_split_ns, 0, sizeof(p.profile_split_ns));
	p.epoch = lower_32_bits(job_id);
	if (!p.epoch)
		p.epoch = 1;
	work_begin_ns = ktime_get_ns();
	exec_needs_stop = true;
	if (batch) {
		unsigned int band;

		p.batch_active = true;
		for (band = 0; band < ASR_PROJECTION_EXEC_CONV1_BATCH_BANDS; ++band) {
			u64 aggregate_begin_ns;

			if (ktime_get_ns() - work_begin_ns >=
			    (u64)FULL_REPLAY_TIMEOUT_MS * NSEC_PER_MSEC) {
				ret = -ETIMEDOUT;
				break;
			}
			ret = projection_exec_batch_cancelled(cancel_ptr);
			if (ret)
				break;
			p.batch_band = band;
			p.tag_base = tag_base + band * ASR_P4_FULL_CONV1_WORK_COUNT;
			p.user_tx = input + (size_t)band * 98496u;
			p.user_tx_bytes = 98496u;
			p.user_tx_offset = 0;
			p.completed_works = 0;
			ret = run_full_projection();
			if (ret)
				break;
			if (!projection_exec_job_idle()) {
				ret = -EIO;
				break;
			}
			if (p.completed_works != ASR_P4_FULL_CONV1_WORK_COUNT) {
				ret = -EPROTO;
				break;
			}
			if (ktime_get_ns() - work_begin_ns >=
			    (u64)FULL_REPLAY_TIMEOUT_MS * NSEC_PER_MSEC) {
				ret = -ETIMEDOUT;
				break;
			}
			total_works += p.completed_works;
			for (work = 0; work < p.completed_works; ++work)
				total_cycles += p.profile_cycles[work];
			aggregate_begin_ns = ktime_get_ns();
			memcpy(batch_output + (size_t)band * ASR_PROJECTION_EXEC_RX_BYTES,
			       p.aggregate, ASR_PROJECTION_EXEC_RX_BYTES);
			p.profile_phase_ns[0] += ktime_get_ns() - aggregate_begin_ns;
		}
		p.batch_active = false;
		if (!ret && total_works != ASR_PROJECTION_EXEC_CONV1_BATCH_WORKS)
			ret = -EPROTO;
		if (!ret)
			p.completed_works = total_works;
	} else {
		ret = run_full_projection();
		total_works = p.completed_works;
		for (work = 0; work < p.completed_works; ++work)
			total_cycles += p.profile_cycles[work];
	}
	work_ns = ktime_get_ns() - work_begin_ns;
	if (!ret && !batch && p.completed_works != ASR_P4_EXEC_WORK_COUNT)
		ret = -EPROTO;
	if (batch && !ret)
		ret = projection_exec_batch_cancelled(cancel_ptr);
	stop_begin_ns = ktime_get_ns();
	/* The last work already drained callbacks and acknowledged M6 DONE. */
	if (!ret && !projection_exec_job_idle())
		ret = -EIO;
	if (ret && !projection_exec_stop_session())
		ret = -EBUSY;
	stop_ns = ktime_get_ns() - stop_begin_ns;
	p.profile_phase_ns[6] = stop_ns;
	if (ret)
		goto out;
	if (batch) {
		ret = projection_exec_batch_cancelled(cancel_ptr);
		if (ret)
			goto out;
	}
	copyout_begin_ns = ktime_get_ns();
	if (copy_to_user(u64_to_user_ptr(req.rx_ptr), batch ? batch_output : p.aggregate,
			 batch ? ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES :
			 ASR_PROJECTION_EXEC_RX_BYTES)) {
		ret = -EFAULT;
		goto out;
	}
	req.completed_works = batch ? ASR_PROJECTION_EXEC_CONV1_BATCH_WORKS :
		ASR_P4_EXEC_WORK_COUNT;
	req.job_id = job_id;
	if (batch) {
		batch_req.run = req;
		if (copy_to_user((void __user *)arg, &batch_req, sizeof(batch_req))) {
			ret = -EFAULT;
			goto out;
		}
	} else if (copy_to_user((void __user *)arg, &req, sizeof(req))) {
		ret = -EFAULT;
		goto out;
	}
	copyout_ns = ktime_get_ns() - copyout_begin_ns;
	ioctl_end_ns = ktime_get_ns();
	if (!batch && profile_detail) {
		pr_info("ASR_HYBRID PROFILE job_id=%llu projection=%s works=%u start_ns=%llu end_ns=%llu snapshot_ns=%llu work_loop_ns=%llu copy_and_aggregate_ns=%llu dma_prepare_ns=%llu m6_start_tx_submit_ns=%llu wait_status_ns=%llu full_buffer_verify_ns=%llu work_ack_sync_ns=%llu stop_reset_reacquire_ns=%llu copyout_ns=%llu cycle_boundary=START_to_output_handshakes\n",
			(unsigned long long)job_id, name, p.completed_works,
			(unsigned long long)ioctl_start_ns, (unsigned long long)ioctl_end_ns,
			(unsigned long long)snapshot_ns, (unsigned long long)work_ns,
			(unsigned long long)p.profile_phase_ns[0], (unsigned long long)p.profile_phase_ns[1],
			(unsigned long long)p.profile_phase_ns[2], (unsigned long long)p.profile_phase_ns[3],
			(unsigned long long)p.profile_phase_ns[4], (unsigned long long)p.profile_phase_ns[5],
			(unsigned long long)p.profile_phase_ns[6], (unsigned long long)copyout_ns);
		projection_exec_profile_vector(job_id, "m6_elapsed_cycles_raw", p.profile_cycles);
		projection_exec_profile_vector(job_id, "tx_callback_delta_ns_from_start", p.profile_tx_delta_ns);
		projection_exec_profile_vector(job_id, "rx_callback_delta_ns_from_start", p.profile_rx_delta_ns);
		projection_exec_profile_vector(job_id, "pl_irq_delta_ns_from_start", p.profile_pl_delta_ns);
		if (profile_work_windows)
			projection_exec_profile_vector(job_id, "m6_start_monotonic_ns", p.profile_start_ns);
	} else if (!batch) {
		pr_info("ASR_HYBRID M5_TIMING job_id=%llu projection=%s ioctl_ns=%llu snapshot_ns=%llu work_loop_ns=%llu copy_and_aggregate_ns=%llu dma_prepare_ns=%llu m6_start_tx_submit_ns=%llu wait_status_ns=%llu full_buffer_verify_ns=%llu work_ack_sync_ns=%llu stop_ns=%llu copyout_ns=%llu m6_elapsed_cycles=%llu irq_wait_ns=%llu status_readback_ns=%llu callback_sync_ns=%llu ack_readback_ns=%llu\n",
			(unsigned long long)job_id, name,
			(unsigned long long)(ioctl_end_ns - ioctl_start_ns),
			(unsigned long long)snapshot_ns, (unsigned long long)work_ns,
			(unsigned long long)p.profile_phase_ns[0], (unsigned long long)p.profile_phase_ns[1],
			(unsigned long long)p.profile_phase_ns[2], (unsigned long long)p.profile_phase_ns[3],
			(unsigned long long)p.profile_phase_ns[4], (unsigned long long)p.profile_phase_ns[5],
			(unsigned long long)stop_ns, (unsigned long long)copyout_ns,
			(unsigned long long)total_cycles,
			(unsigned long long)p.profile_split_ns[0],
			(unsigned long long)p.profile_split_ns[1],
			(unsigned long long)p.profile_split_ns[2],
			(unsigned long long)p.profile_split_ns[3]);
	}
	if (batch) {
		pr_info("ASR_HYBRID M5_BATCH job_id=%llu projection=174 bands=38 works=912 tx=912 rx=912 m6=912 irq_done=912 irq_error=0 tx_bytes=3742848 rx_bytes=933888\n",
			(unsigned long long)job_id);
		pr_info("ASR_HYBRID M5_BATCH_TIMING job_id=%llu projection=174 ioctl_ns=%llu snapshot_ns=%llu work_loop_ns=%llu copy_and_aggregate_ns=%llu dma_prepare_ns=%llu m6_start_tx_submit_ns=%llu wait_status_ns=%llu full_buffer_verify_ns=%llu work_ack_sync_ns=%llu stop_ns=%llu copyout_ns=%llu m6_elapsed_cycles=%llu irq_wait_ns=%llu status_readback_ns=%llu callback_sync_ns=%llu ack_readback_ns=%llu\n",
			(unsigned long long)job_id,
			(unsigned long long)(ioctl_end_ns - ioctl_start_ns),
			(unsigned long long)snapshot_ns, (unsigned long long)work_ns,
			(unsigned long long)p.profile_phase_ns[0], (unsigned long long)p.profile_phase_ns[1],
			(unsigned long long)p.profile_phase_ns[2], (unsigned long long)p.profile_phase_ns[3],
			(unsigned long long)p.profile_phase_ns[4], (unsigned long long)p.profile_phase_ns[5],
			(unsigned long long)stop_ns, (unsigned long long)copyout_ns,
			(unsigned long long)total_cycles,
			(unsigned long long)p.profile_split_ns[0],
			(unsigned long long)p.profile_split_ns[1],
			(unsigned long long)p.profile_split_ns[2],
			(unsigned long long)p.profile_split_ns[3]);
	} else {
		pr_info("ASR_HYBRID M5 job_id=%llu projection=%s works=%u tx=%u rx=%u m6=%u irq_done=%u irq_error=0\n",
			(unsigned long long)job_id, name, ASR_P4_EXEC_WORK_COUNT,
			ASR_P4_EXEC_WORK_COUNT, ASR_P4_EXEC_WORK_COUNT,
			ASR_P4_EXEC_WORK_COUNT, ASR_P4_EXEC_WORK_COUNT);
	}
	ret = 0;
out:
	p.batch_active = false;
	p.user_tx = NULL;
	p.user_tx_bytes = 0;
	p.user_tx_offset = 0;
	mutex_unlock(&exec_lock);
	kvfree(input);
	kvfree(batch_output);
	return ret;
free_batch:
	kvfree(input);
	kvfree(batch_output);
	return ret;
}

static const struct file_operations projection_exec_fops = {
	.owner = THIS_MODULE,
	.open = projection_exec_open,
	.release = projection_exec_release,
	.unlocked_ioctl = projection_exec_ioctl,
#ifdef CONFIG_COMPAT
	.compat_ioctl = compat_ptr_ioctl,
#endif
};

static struct miscdevice projection_exec_misc = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "asr-projection-exec",
	.fops = &projection_exec_fops,
	.mode = 0600,
};
#endif

static int __init joint_init(void)
{
	struct device_node *node = NULL;
	struct device *txdev, *rxdev;
	struct of_phandle_args provider, irqspec;
	struct resource m6res, gpiores, extra;
	struct work_case cases[] = {
#ifdef ASR_PROJECTION_REPLAY
		{ ASR_M6_WORK_OUT_0_BLOCK_ID, ASR_M6_WORK_OUT_0_SHAPE_ID,
		  ASR_M6_WORK_OUT_0_WORK_ID, ASR_M6_WORK_OUT_0_EXPECT_IN_BYTES,
		  ASR_M6_WORK_OUT_0_EXPECT_OUT_BYTES, 1 },
		{ ASR_M6_WORK_FFN3_0_BLOCK_ID, ASR_M6_WORK_FFN3_0_SHAPE_ID,
		  ASR_M6_WORK_FFN3_0_WORK_ID, ASR_M6_WORK_FFN3_0_EXPECT_IN_BYTES,
		  ASR_M6_WORK_FFN3_0_EXPECT_OUT_BYTES, 2 },
#elif defined(ASR_PROJECTION_FULL_REPLAY)
		{ 1u, 1u, 0u, ASR_P4_FULL_EXPECT_OUT_TX_BYTES, ASR_P4_FULL_EXPECT_TILE_BYTES, 1u, &asr_p4_full_out_records[0] },
		{ 2u, 1u, 0u, ASR_P4_FULL_EXPECT_FFN3_TX_BYTES, ASR_P4_FULL_EXPECT_TILE_BYTES, 1u, &asr_p4_full_ffn3_records[0] },
#else
		{ ASR_M6_WORK_SYNTH_FULL_BLOCK_ID, ASR_M6_WORK_SYNTH_FULL_SHAPE_ID,
		  ASR_M6_WORK_SYNTH_FULL_WORK_ID, ASR_M6_WORK_SYNTH_FULL_EXPECT_IN_BYTES,
		  ASR_M6_WORK_SYNTH_FULL_EXPECT_OUT_BYTES, 1 },
		{ ASR_M6_WORK_SYNTH_TAIL_BLOCK_ID, ASR_M6_WORK_SYNTH_TAIL_SHAPE_ID,
		  ASR_M6_WORK_SYNTH_TAIL_WORK_ID, ASR_M6_WORK_SYNTH_TAIL_EXPECT_IN_BYTES,
		  ASR_M6_WORK_SYNTH_TAIL_EXPECT_OUT_BYTES, 2 },
#endif
	};
	int ret;

#ifdef ASR_PROJECTION_EXEC
	run_id = "runtime";
	atomic64_set(&exec_job_sequence, ktime_get_ns());
#else
	if (!enable || !valid_id(run_id)) return -EINVAL;
#endif
#ifdef ASR_PROJECTION_FULL_REPLAY
#ifndef ASR_PROJECTION_EXEC
	if (strcmp(projection, "out") && strcmp(projection, "ffn3"))
		return -EINVAL;
#endif
#endif
	spin_lock_init(&p.event_lock);
	p.epoch = 1;
	if (strcmp(utsname()->release, "6.12.40-xilinx-g31626ef92ff1")) { ret = -ENODEV; goto fail; }
	ret = validate_dt(&node);
	if (ret) goto fail;
	if (of_address_to_resource(node, 0, &m6res) || of_address_to_resource(node, 1, &gpiores) ||
	    m6res.start != ASR_M6_JOINT_M6_BASE || resource_size(&m6res) != ASR_M6_JOINT_WINDOW_BYTES ||
	    gpiores.start != ASR_M6_JOINT_GPIO_BASE || resource_size(&gpiores) != ASR_M6_JOINT_WINDOW_BYTES ||
	    !of_address_to_resource(node, 2, &extra)) { ret = -EINVAL; goto put_node; }
	if (of_irq_parse_one(node, 0, &irqspec)) { ret = -EINVAL; goto put_node; }
	if (irqspec.args_count != 3 || irqspec.args[0] != 0 || irqspec.args[1] != 31 || irqspec.args[2] != 4) {
		of_node_put(irqspec.np); ret = -EINVAL; goto put_node;
	}
	of_node_put(irqspec.np);
	p.consumer = of_find_device_by_node(node);
	of_node_put(node); node = NULL;
	if (!p.consumer) { ret = -ENODEV; goto fail; }
#ifdef ASR_PROJECTION_EXEC
	p.aggregate_bytes = ASR_PROJECTION_EXEC_RX_BYTES;
	p.aggregate = kzalloc(p.aggregate_bytes, GFP_KERNEL);
	if (!p.aggregate) { ret = -ENOMEM; goto fail; }
#elif defined(ASR_PROJECTION_REPLAY)
	ret = request_firmware(&p.vectors, ASR_P4_REPLAY_FW_NAME, &p.consumer->dev);
	if (ret) goto fail;
	ret = verify_vectors_firmware(p.vectors);
	if (ret) {
		pr_err(TRACE_PREFIX " %s VECTOR_FAIL firmware_sha256=%s result=%d before_hardware_access=1\n",
			run_id, ASR_P4_REPLAY_FW_SHA256, ret);
		goto fail;
	}
	trace_info(TRACE_PREFIX " %s VECTOR firmware=%s bytes=%u sha256=%s sha256_impl=kernel_private:%s manifest_sha256=%s validation_sha256=%s out_tx_sha256=%s out_golden_sha256=%s ffn3_tx_sha256=%s ffn3_golden_sha256=%s\n",
		run_id, ASR_P4_REPLAY_FW_NAME, ASR_P4_REPLAY_FW_BYTES, ASR_P4_REPLAY_FW_SHA256,
		ASR_P4_REPLAY_SHA256_SOURCE_SHA256, ASR_P4_REPLAY_MANIFEST_SHA256, ASR_P4_REPLAY_VALIDATION_SHA256,
		ASR_P4_OUT_TX_SHA256, ASR_P4_OUT_GOLD_SHA256,
		ASR_P4_FFN3_TX_SHA256, ASR_P4_FFN3_GOLD_SHA256);
#elif defined(ASR_PROJECTION_FULL_REPLAY)
	ret = request_firmware(&p.vectors, ASR_P4_FULL_REPLAY_FW_NAME, &p.consumer->dev);
	if (ret) goto fail;
	ret = verify_full_vectors_firmware(p.vectors);
	if (ret) {
		pr_err(TRACE_PREFIX " %s VECTOR_FAIL firmware_sha256=%s result=%d before_hardware_access=1\n",
			run_id, ASR_P4_FULL_REPLAY_FW_SHA256, ret);
		goto fail;
	}
	p.aggregate_bytes = ASR_P4_FULL_EXPECT_AGGREGATE_BYTES;
	p.aggregate = kzalloc(p.aggregate_bytes, GFP_KERNEL);
	if (!p.aggregate) { ret = -ENOMEM; goto fail; }
	trace_info(TRACE_PREFIX " %s VECTOR firmware=%s bytes=%u sha256=%s sha256_impl=kernel_private:%s manifest_sha256=%s validation_sha256=%s control_profile_sha256=%s projection=%s array_side=%u tx_bytes_out=%u tx_bytes_ffn3=%u tile_bytes=%u works=%u\n",
		run_id, ASR_P4_FULL_REPLAY_FW_NAME, ASR_P4_FULL_REPLAY_FW_BYTES,
		ASR_P4_FULL_REPLAY_FW_SHA256, ASR_P4_FULL_REPLAY_SHA256_SOURCE_SHA256,
		ASR_P4_FULL_REPLAY_MANIFEST_SHA256, ASR_P4_FULL_REPLAY_VALIDATION_SHA256,
		ASR_P4_FULL_REPLAY_CONTROL_PROFILE_SHA256, projection, ASR_P4_FULL_ARRAY_SIDE,
		ASR_P4_FULL_EXPECT_OUT_TX_BYTES, ASR_P4_FULL_EXPECT_FFN3_TX_BYTES,
		ASR_P4_FULL_EXPECT_TILE_BYTES, ASR_P4_FULL_EXPECT_WORKS);
#endif
	device_lock(&p.consumer->dev);
	if (p.consumer->dev.driver) { ret = -EBUSY; goto unlock; }
	p.tx = dma_request_chan(&p.consumer->dev, "mm2s");
	if (IS_ERR(p.tx)) { ret = PTR_ERR(p.tx); p.tx = NULL; goto unlock; }
	p.rx = dma_request_chan(&p.consumer->dev, "s2mm");
	if (IS_ERR(p.rx)) { ret = PTR_ERR(p.rx); p.rx = NULL; goto unlock; }
	txdev = dmaengine_get_dma_device(p.tx); rxdev = dmaengine_get_dma_device(p.rx);
	if (!txdev || txdev != rxdev || !txdev->of_node ||
	    !of_device_is_compatible(txdev->of_node, "xlnx,axi-dma-1.00.a") ||
	    !of_node_name_eq(txdev->of_node, "dma") || !txdev->driver ||
	    strcmp(txdev->driver->name, "xilinx-vdma")) { ret = -ENODEV; goto unlock; }
	if (of_parse_phandle_with_args(p.consumer->dev.of_node, "dmas", "#dma-cells", 0, &provider)) { ret = -ENODEV; goto unlock; }
	ret = provider.np == txdev->of_node ? 0 : -ENODEV;
	of_node_put(provider.np);
	if (ret) goto unlock;
	p.dma_dev = get_device(txdev);
#ifdef ASR_BTT19_GROUP_EXEC
	ret = btt19_bind_clock(txdev->of_node);
	if (ret) goto unlock;
#endif
	p.m6_region = request_mem_region(ASR_M6_JOINT_M6_BASE, ASR_M6_JOINT_WINDOW_BYTES, "asr-m6-joint");
	if (!p.m6_region) { ret = -EBUSY; goto unlock; }
	p.gpio_region = request_mem_region(ASR_M6_JOINT_GPIO_BASE, ASR_M6_JOINT_WINDOW_BYTES, "asr-m6-joint-reset");
	if (!p.gpio_region) { ret = -EBUSY; goto unlock; }
	p.m6 = ioremap(ASR_M6_JOINT_M6_BASE, ASR_M6_JOINT_WINDOW_BYTES);
	p.gpio = ioremap(ASR_M6_JOINT_GPIO_BASE, ASR_M6_JOINT_WINDOW_BYTES);
	p.regs = ioremap(BASE, SIZE);
	if (!p.m6 || !p.gpio || !p.regs) { ret = -ENOMEM; goto unlock; }
	if (readl(p.gpio + ASR_M6_JOINT_GPIO_STATUS) != ASR_M6_JOINT_FIXTURE_ID || !m6_reset_state()) { ret = -ENODEV; goto unlock; }
	trace_info(TRACE_PREFIX " %s IDENTITY fixture=%08x ip=%08x abi=%08x build=%08x config=%08x reset_state=1\n",
		run_id, TRACE_FIXTURE, ASR_M6_IP_ID, ASR_M6_ABI_VERSION, ASR_M6_BUILD_ID, ASR_M6_CONFIG_ID);
	p.irq = platform_get_irq(p.consumer, 0);
	if (p.irq < 0) { ret = p.irq; goto unlock; }
#ifdef ASR_BTT19_GROUP_EXEC
	if (p.irq == p.tx_irq || p.irq == p.rx_irq || p.tx_irq == p.rx_irq) {
		ret = -EINVAL;
		goto unlock;
	}
#endif
	init_completion(&p.irq_done);
	init_completion(&p.activity);
	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	ret = request_irq(p.irq, joint_irq, 0, "asr-m6-joint", &p);
	if (ret) goto unlock;
	p.irq_requested = true;
#ifdef ASR_PROJECTION_EXEC
	ret = projection_exec_alloc_buffers();
	if (ret) goto unlock;
#else
	p.txbuf = dma_alloc_coherent(p.dma_dev, BUF_SIZE, &p.txdma, GFP_KERNEL);
	p.rxbuf = dma_alloc_coherent(p.dma_dev, BUF_SIZE, &p.rxdma, GFP_KERNEL);
	p.txbuf_bytes = p.rxbuf_bytes = BUF_SIZE;
	if (!p.txbuf || !p.rxbuf) { ret = -ENOMEM; goto unlock; }
	if (upper_32_bits((u64)p.txdma + BUF_SIZE - 1) || upper_32_bits((u64)p.rxdma + BUF_SIZE - 1) ||
	    !IS_ALIGNED(p.txdma + GUARD, 8) || !IS_ALIGNED(p.rxdma + GUARD, 8)) { ret = -ERANGE; goto unlock; }
#endif
	if (!ready_to_start()) { ret = -EIO; goto unlock; }
#ifdef ASR_PROJECTION_EXEC
	atomic_set(&exec_tag_sequence, 1);
	ret = misc_register(&projection_exec_misc);
	if (ret) goto unlock;
	exec_initialized = true;
	pr_info("ASR_HYBRID M5_READY device=/dev/asr-projection-exec dt=%s fixture=%08x ip=%08x abi=%08x build=%08x config=%08x tx_bytes_out=%zu tx_alloc_out=%zu tx_bytes_ffn3=%zu tx_alloc_ffn3=%zu tx_bytes_conv1=%zu tx_alloc_conv1=%zu rx_bytes=%u rx_alloc=%zu works=%u conv1_band_support=%u conv1_band_works=%u array_side=%u tile_bytes=%u guard_bytes=8+64\n",
		CONSUMER_COMPAT, TRACE_FIXTURE, ASR_M6_IP_ID, ASR_M6_ABI_VERSION, ASR_M6_BUILD_ID,
		ASR_M6_CONFIG_ID, exec_expected_tx_bytes(ASR_PROJECTION_EXEC_OUT),
		p.exec_tx[0].bytes,
		exec_expected_tx_bytes(ASR_PROJECTION_EXEC_FFN3),
		p.exec_tx[1].bytes,
		exec_expected_tx_bytes(ASR_PROJECTION_EXEC_CONV1), p.exec_tx[2].bytes,
		ASR_PROJECTION_EXEC_RX_BYTES, p.exec_rx.bytes,
		ASR_P4_EXEC_WORK_COUNT, ASR_P4_FULL_CONV1_SUPPORTED, ASR_P4_FULL_CONV1_WORK_COUNT,
		ASR_P4_FULL_ARRAY_SIDE, ASR_P4_EXEC_TILE_BYTES);
	ret = 0;
	goto unlock;
#endif
	__module_get(THIS_MODULE); p.pinned = true;
#ifdef ASR_PROJECTION_FULL_REPLAY
#ifdef ASR_P4_FULL_T5_PANEL_CACHE
#ifndef ASR_PROJECTION_EXEC
	p.job_gen = ktime_get_ns();
	if (!p.job_gen)
		p.job_gen = 1;
#endif
#endif
	ret = run_full_projection();
	if (ret) {
		if (!p.quarantine && !stop_and_prove()) p.quarantine = true;
		else if (!p.quarantine && !reset_local()) p.quarantine = true;
		goto unlock;
	}
	if (!stop_and_prove()) { p.quarantine = true; ret = -EBUSY; goto unlock; }
	if (!reset_local()) { p.quarantine = true; ret = -EIO; goto unlock; }
	p.full_success = true;
	if (!strcmp(projection, "out"))
		pr_info(RESULT_PREFIX " %s AGGREGATE projection=out works=%u bytes=%zu sha256=%*phN golden_sha256=%s golden=1 pass=1\n",
			run_id, p.completed_works, p.aggregate_bytes, 32, p.aggregate_sha,
			ASR_P4_FULL_OUT_AGGREGATE_SHA256);
	else
		pr_info(RESULT_PREFIX " %s AGGREGATE projection=ffn3 works=%u bytes=%zu sha256=%*phN golden_sha256=%s golden=1 pass=1\n",
			run_id, p.completed_works, p.aggregate_bytes, 32, p.aggregate_sha,
			ASR_P4_FULL_FFN3_AGGREGATE_SHA256);
	ret = 0;
	goto unlock;
#endif
	ret = run_work(&cases[0], false, false);
	if (ret) goto unlock;
	ret = run_work(&cases[1], false, false);
	if (ret) goto unlock;
	cases[1].tag = 3;
	ret = run_work(&cases[1], true, false);
	if (ret) goto unlock;
	if (!reset_local()) { ret = -EIO; goto unlock; }
	if (!timeout_guards(&cases[1])) { ret = -EIO; goto unlock; }
#ifdef ASR_PROJECTION_REPLAY
	pr_info(RESULT_PREFIX " %s ABORT projection=ffn3 armed=1 start=1 tx_issued=0 aborted=1 halted=1 local_reset=1 poison=1 pass=1\n", run_id);
#else
	pr_info(RESULT_PREFIX " %s TIMEOUT armed=1 start=1 tx_issued=0 aborted=1 halted=1 local_reset=1 guards=1 pass=1\n", run_id);
#endif
	dma_release_channel(p.rx); p.rx = NULL;
	dma_release_channel(p.tx); p.tx = NULL;
	p.tx = dma_request_chan(&p.consumer->dev, "mm2s");
	if (IS_ERR(p.tx)) { ret = PTR_ERR(p.tx); p.tx = NULL; goto unlock; }
	p.rx = dma_request_chan(&p.consumer->dev, "s2mm");
	if (IS_ERR(p.rx)) { ret = PTR_ERR(p.rx); p.rx = NULL; goto unlock; }
	if (dmaengine_get_dma_device(p.tx) != p.dma_dev || dmaengine_get_dma_device(p.rx) != p.dma_dev || !ready_to_start()) { ret = -EIO; goto unlock; }
	p.epoch = 2;
	cases[1].tag = 4;
	ret = run_work(&cases[1], false, true);
	if (!ret && !stop_and_prove()) { p.quarantine = true; ret = -EBUSY; }
	if (!ret && !reset_local()) ret = -EIO;
	if (!ret) {
		dma_free_coherent(p.dma_dev, BUF_SIZE, p.rxbuf, p.rxdma); p.rxbuf = NULL;
		dma_free_coherent(p.dma_dev, BUF_SIZE, p.txbuf, p.txdma); p.txbuf = NULL;
		pr_info(RESULT_PREFIX " %s FINAL_STOP halted=1 local_reset=1 callbacks_drained=1 buffers_freed=1 pass=1\n", run_id);
	}
unlock:
	device_unlock(&p.consumer->dev);
#ifdef ASR_PROJECTION_EXEC
	if (exec_initialized) {
		result = 0;
		return 0;
	}
#endif
fail:
	result = ret;
	if (p.quarantine) {
		pr_err(RESULT_PREFIX " %s QUARANTINE result=%d resources retained; stop unproven\n", run_id, ret);
		return 0;
	}
	cleanup();
	if (p.pinned) module_put(THIS_MODULE);
	memset(&p, 0, sizeof(p));
	if (ret) pr_err(RESULT_PREFIX " %s FAIL result=%d\n", run_id, ret);
	else pr_info(RESULT_PREFIX " %s PASS\n", run_id);
	return 0;
put_node:
	of_node_put(node);
	goto fail;
}
#ifdef ASR_PROJECTION_EXEC
static void __exit joint_exit(void)
{
	if (exec_initialized) {
		exec_initialized = false;
		misc_deregister(&projection_exec_misc);
	}
	if (!p.quarantine)
		cleanup();
}
#else
static void __exit joint_exit(void) { }
#endif
module_init(joint_init);
module_exit(joint_exit);
MODULE_LICENSE("GPL");
#ifdef ASR_PROJECTION_FULL_REPLAY
MODULE_DESCRIPTION("P6-002 full P1-006 projection DMA replay diagnostic");
#elif defined(ASR_PROJECTION_REPLAY)
MODULE_DESCRIPTION("P4-005 fixed P1-006 projection DMA replay probe");
#else
MODULE_DESCRIPTION("P3-004 synthetic M6 and DMAEngine joint probe");
#endif

