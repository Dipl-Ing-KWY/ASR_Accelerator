// SPDX-License-Identifier: GPL-2.0
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../../ps/driver/asr_matrix_w0_review.h"

struct mock {
	char events[8];
	unsigned used, refs;
	int handler_exited, cpu_visible;
};

static int quiesce(void *context)
{
	struct mock *m = context;
	m->events[m->used++] = 'Q';
	return m->handler_exited;
}

static int cpu_sync(void *context)
{
	struct mock *m = context;
	m->events[m->used++] = 'C';
	assert(m->handler_exited && m->refs == 3);
	return m->cpu_visible;
}

static void publish(void *context)
{
	struct mock *m = context;
	assert(m->cpu_visible && m->refs == 3);
	m->events[m->used++] = 'P';
	m->refs = 0;
}

enum scenario { NORMAL, TIMEOUT, OLD_IRQ, WRITE_PENDING, SHORT_READ, HANDLER_ACTIVE, CACHE_FAILED };
static void exercise(unsigned node, enum scenario scenario, const char *expected)
{
	const struct asr_w0_retire_ops ops = {quiesce, cpu_sync, publish};
	const struct asr_matrix_span spans[] = {
		{11, 0x100000, 77824}, {12, 0x200000, 466944}, {13, 0x300000, 24576}
	};
	struct asr_matrix_job_v1 desc = {1, node, 9, 1, 11, 12, 13, 128};
	struct asr_matrix_owner owner = {0};
	struct asr_matrix_dma_job job;
	struct mock m = {.refs=3, .handler_exited=scenario!=HANDLER_ACTIVE,
			 .cpu_visible=scenario!=CACHE_FAILED};
	unsigned k = node == 1 ? 2432 : 640;
	struct asr_w0_terminal snapshot = {.generation=(1ULL<<32)+9, .status=2,
		.node=node, .rd_bytes=(32+192)*k, .wr_bytes=32*192*4};
	assert(asr_matrix_begin(&owner, &desc, spans, &job));
	if (scenario == OLD_IRQ)
		snapshot.generation -= 1ULL << 32;
	if (scenario == WRITE_PENDING)
		snapshot.wr_pending = 1;
	if (scenario == SHORT_READ)
		snapshot.rd_bytes -= 8;
	assert(asr_w0_finish(&owner, &job, scenario==TIMEOUT ? NULL : &snapshot,
			     &ops, &m) == (scenario==NORMAL));
	assert(!asr_w0_finish(&owner, &job, &snapshot, &ops, &m));
	assert(!strcmp(m.events, expected));
	assert(m.refs == (scenario==NORMAL ? 0u : 3u));
	assert(owner.state == (scenario==NORMAL ? ASR_MATRIX_IDLE : ASR_MATRIX_OFFLINE));
	desc.generation_lo++;
	assert(asr_matrix_begin(&owner, &desc, spans, &job) == (scenario==NORMAL));
}

int main(void)
{
	assert(asr_w0_identity_ok(0x4d4a5631, 0xf6060001, 0xf6064001, 1));
	assert(!asr_w0_identity_ok(0x4d4a5631, 0xf6060001, 0xf6064000, 1));
	for (unsigned node=1; node<=2; ++node) {
		exercise(node, NORMAL, "QCP");
		exercise(node, TIMEOUT, "");
		exercise(node, OLD_IRQ, "");
		exercise(node, WRITE_PENDING, "");
		exercise(node, SHORT_READ, "");
		exercise(node, HANDLER_ACTIVE, "Q");
		exercise(node, CACHE_FAILED, "QC");
	}
	puts("W0 HOST: 2 identity checks; 14 retirement cases with duplicate/late IRQ and next START checked");
}
