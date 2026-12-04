/* SPDX-License-Identifier: GPL-2.0 */
/*
 * HOST-only provider/submit integration. Every address below is synthetic and
 * exercises the admission contract; it is not a proposed board pool.
 */
#include "asr_matrix_w0_backing.h"
#include "asr_matrix_w0_submit_core.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define SYNTH_POOL_PHYS 0x20000000ULL
#define SYNTH_POOL_DMA  0x30000000ULL
#define SYNTH_POOL_SIZE 0x00100000ULL
#define SYNTH_POOL_OFF  0x00040000ULL
#define SYNTH_PAGE 4096u
#define SYNTH_LOGICAL_ARENA 167936u
#define SYNTH_ORDER_BYTES 262144u

static _Alignas(SYNTH_PAGE) unsigned char synthetic_pool[SYNTH_POOL_SIZE];

enum reject_case {
	ACCEPT,
	ACCEPT_FRESH_POOL,
	DISABLED_NODE,
	ATTACH_ZERO_NO_IDENTITY,
	ATTACH_WRONG_IDENTITY,
	ATTACH_CHANGED_AFTER_ALLOC,
	ALLOCATOR_FAILURE,
	OUT_OF_RANGE_LAST_BYTE,
	WRONG_TRANSLATED_OFFSET,
	BAD_BITMAP_GRANULARITY,
	BAD_ALLOCATION_ORDER,
	BAD_NODE_NAME,
	BAD_EXCLUSIVITY,
	BAD_PLACEMENT_ATTESTATION,
	FRESH_POOL_NONZERO_OFFSET,
};

struct fixture {
	struct asr_matrix_w0_backing_lease lease;
	struct asr_matrix_w0_core core;
	const struct asr_matrix_w0_core *authorized_core;
	enum reject_case reject;
	int node_token, pool_token, other_pool_token;
	unsigned int resolved, attached, attach_calls, identity_reads, allocate_calls;
	unsigned int quarantine_calls, starts, publications;
	unsigned int locks, acks, drains, cache_acquires, quarantines;
	__u64 generation;
};

static void check(int ok, const char *why)
{
	if (!ok) {
		fprintf(stderr, "FAIL W0 backing integration HOST: %s\n", why);
		exit(1);
	}
}

static void witness_good(struct fixture *f, struct asr_matrix_w0_backing_witness *w)
{
	memset(w, 0, sizeof(*w));
	strcpy(w->expected_name, "w0-ffn3-pool");
	strcpy(w->resolved_name, "w0-ffn3-pool");
	w->resolved_node = &f->node_token;
	w->pool_identity = &f->pool_token;
	w->permanent_owner_identity = &f->core;
	w->pool_cpu_base = synthetic_pool;
	w->resolved = 1;
	w->enabled = 1;
	w->exclusive = 1;
	w->placement_attested = 1;
	w->permanent_owner_attested = 1;
	w->no_iommu = 1;
	w->pool_phys = SYNTH_POOL_PHYS;
	w->pool_dma = SYNTH_POOL_DMA;
	w->pool_bytes = SYNTH_POOL_SIZE;
	w->ddr_start = 0x10000000ULL;
	w->ddr_bytes = 0x30000000ULL;
	w->hp0_dma_start = 0x30000000ULL;
	w->hp0_dma_bytes = 0x10000000ULL;
	w->map_phys = SYNTH_POOL_PHYS;
	w->map_dma = SYNTH_POOL_DMA;
	w->map_bytes = SYNTH_POOL_SIZE;
	w->pool_bitmap_offset = 0;
	w->page_bytes = SYNTH_PAGE;
	w->allocation_order = 6;
}

static int resolve_attested(void *ctx, struct asr_matrix_w0_backing_witness *w)
{
	struct fixture *f = ctx;
	++f->resolved;
	witness_good(f, w);
	switch (f->reject) {
	case ACCEPT_FRESH_POOL:
	case FRESH_POOL_NONZERO_OFFSET:
		w->pool_cpu_base = NULL;
		w->fresh_private_pool = 1;
		break;
	case DISABLED_NODE: w->enabled = 0; break;
	case OUT_OF_RANGE_LAST_BYTE: w->pool_bytes = 0x000ff000ULL; break;
	case BAD_BITMAP_GRANULARITY: w->pool_bitmap_offset = 1; break;
	case BAD_ALLOCATION_ORDER: w->allocation_order = 5; break;
	case BAD_NODE_NAME: strcpy(w->resolved_name, "other-pool"); break;
	case BAD_EXCLUSIVITY: w->exclusive = 0; break;
	case BAD_PLACEMENT_ATTESTATION: w->placement_attested = 0; break;
	default: break;
	}
	return 0;
}

static int attach_named(void *ctx, const char *name, const void *node)
{
	struct fixture *f = ctx;
	++f->attach_calls;
	check(strcmp(name, "w0-ffn3-pool") == 0 && node == &f->node_token,
	      "provider attached a different name/node");
	if (f->reject == ATTACH_ZERO_NO_IDENTITY) {
		f->attached = 0;
		return 0;	/* Linux reserved-memory false-success shape */
	}
	if (f->reject == ATTACH_WRONG_IDENTITY) {
		f->attached = 1;
		return 0;
	}
	f->attached = 1;
	return 0;
}

static const void *attached_identity(void *ctx)
{
	struct fixture *f = ctx;
	++f->identity_reads;
	if (!f->attached)
		return NULL;
	if (f->reject == ATTACH_CHANGED_AFTER_ALLOC && f->identity_reads > 1)
		return (const void *)&f->other_pool_token;
	return f->reject == ATTACH_WRONG_IDENTITY ?
		(const void *)&f->other_pool_token : (const void *)&f->pool_token;
}

static int allocate_dedicated(void *ctx, const void *pool, __u64 bytes,
			      __u32 order,
			      struct asr_matrix_w0_backing_allocation *a)
{
	struct fixture *f = ctx;
	++f->allocate_calls;
	check(pool == &f->pool_token, "allocator was not given the attached pool");
	check(bytes == SYNTH_LOGICAL_ARENA && order == 6,
	      "provider changed the fixed arena or allocation order");
	if (f->reject == ALLOCATOR_FAILURE)
		return -1;
	memset(a, 0, sizeof(*a));
	a->pool_identity = pool;
	a->cpu = synthetic_pool + SYNTH_POOL_OFF;
	a->pool_offset = SYNTH_POOL_OFF;
	a->requested_bytes = SYNTH_LOGICAL_ARENA;
	a->allocated_bytes = SYNTH_ORDER_BYTES;
	a->phys = SYNTH_POOL_PHYS + SYNTH_POOL_OFF;
	a->dma = SYNTH_POOL_DMA + SYNTH_POOL_OFF;
	if (f->reject == ACCEPT_FRESH_POOL) {
		a->pool_offset = 0;
		a->cpu = synthetic_pool;
		a->phys = SYNTH_POOL_PHYS;
		a->dma = SYNTH_POOL_DMA;
	}
	if (f->reject == WRONG_TRANSLATED_OFFSET)
		a->dma += SYNTH_PAGE;
	if (f->reject == OUT_OF_RANGE_LAST_BYTE) {
		a->pool_offset = 0x000c0000ULL;
		a->cpu = synthetic_pool + a->pool_offset;
		a->phys = SYNTH_POOL_PHYS + a->pool_offset;
		a->dma = SYNTH_POOL_DMA + a->pool_offset;
	}
	a->slot[0] = a->cpu;
	a->slot[1] = (unsigned char *)a->cpu + 20480;
	a->slot[2] = (unsigned char *)a->cpu + 143360;
	return 0;
}

static void quarantine_forever(void *ctx,
			       const struct asr_matrix_w0_backing_lease *lease)
{
	struct fixture *f = ctx;
	check(lease != NULL && lease->state == ASR_MATRIX_W0_BACKING_QUARANTINED,
	      "uncertain post-attach backing was not persistently quarantined");
	++f->quarantine_calls;
}

static const struct asr_matrix_w0_backing_ops provision_ops = {
	.resolve_attested_pool = resolve_attested,
	.attach_named_pool = attach_named,
	.attached_pool_identity = attached_identity,
	.allocate_dedicated = allocate_dedicated,
	.quarantine_forever = quarantine_forever,
};

static void lock_owner(void *ctx) { ++((struct fixture *)ctx)->locks; }
static void unlock_owner(void *ctx) { --((struct fixture *)ctx)->locks; }

static int qualify_owner_pool(void *ctx, const struct asr_matrix_w0_core *core)
{
	struct fixture *f = ctx;
	return core == f->authorized_core &&
		asr_matrix_w0_backing_qualifies(&f->lease, core);
}

static int resolve_and_pin(void *ctx, const struct asr_matrix_job_v1 *req,
			   struct asr_matrix_span spans[3],
			   struct asr_matrix_w0_refs *refs)
{
	struct fixture *f = ctx;
	unsigned int i;
	if (req->a_handle != 0x31 || req->b_handle != 0x32 || req->c_handle != 0x33)
		return 0;
	for (i = 0; i < 3; ++i) {
		spans[i].handle = 0x31 + i;
		spans[i].dma = f->lease.spans[i].dma;
		spans[i].capacity = f->lease.spans[i].bytes;
		refs->opaque[i] = f->lease.allocation.slot[i];
	}
	return 1;
}

static int pool_contains(void *ctx, const struct asr_matrix_span *span)
{
	struct fixture *f = ctx;
	unsigned int i;
	for (i = 0; i < 3; ++i)
		if (span->dma == f->lease.spans[i].dma &&
		    span->capacity == f->lease.spans[i].bytes)
			return asr_matrix_w0_backing_contains(&f->lease, &f->core, i,
							      span->dma, span->capacity);
	return 0;
}

static int prepare_device(void *ctx, struct asr_matrix_w0_refs *refs)
{
	struct fixture *f = ctx;
	return refs->opaque[0] == f->lease.allocation.slot[0] &&
		refs->opaque[1] == f->lease.allocation.slot[1] &&
		refs->opaque[2] == f->lease.allocation.slot[2];
}

static int live_identity(void *ctx, __u32 *id, __u32 *build, __u32 *config,
			 __u32 *abi, struct asr_w0_clock_snapshot *clock)
{
	(void)ctx;
	*id = 0x4d4a5631; *build = ASR_W0_BUILD_IRQ_SOURCE_V1; *config = 0xf6064001; *abi = 1;
	*clock = (struct asr_w0_clock_snapshot){
		.fclk0_ctrl = 0x00300600, .iopll_ctrl = 0x00036000,
		.pll_status = 0x3f, .ps_hz = 33333333, .ccf_hz = 99999999,
		.ccf_enabled = 1
	};
	return 0;
}

static int start_if_live(void *ctx, const struct asr_matrix_job_v1 *req,
			 const struct asr_matrix_dma_job *job)
{
	struct fixture *f = ctx;
	check(f->lease.state == ASR_MATRIX_W0_BACKING_SEALED &&
	      req->a_handle == 0x31 && job->a == f->lease.spans[0].dma &&
	      job->b == f->lease.spans[1].dma && job->c == f->lease.spans[2].dma &&
	      asr_matrix_w0_backing_contains(&f->lease, &f->core, 0, job->a, 20480) &&
	      asr_matrix_w0_backing_contains(&f->lease, &f->core, 1, job->b, 122880) &&
	      asr_matrix_w0_backing_contains(&f->lease, &f->core, 2, job->c, 24576),
	      "START was not tied to the qualified provider spans");
	++f->starts;
	f->generation = job->generation;
	return 0;
}

static int wait_terminal(void *ctx, const struct asr_matrix_dma_job *job,
			 struct asr_w0_terminal *terminal)
{
	struct fixture *f = ctx;
	*terminal = (struct asr_w0_terminal){job->generation, 2, 0, 2, 143360, 24576, 0, 0};
	return f->generation == job->generation ? 0 : -1;
}

static int dma_drained(void *ctx, const struct asr_matrix_dma_job *job,
		       const struct asr_w0_terminal *terminal)
{
	struct fixture *f = ctx;
	++f->drains;
	return job->generation == terminal->generation && job->generation == f->generation;
}

static int ack_quiesce(void *ctx) { ++((struct fixture *)ctx)->acks; return 1; }
static int acquire_c(void *ctx) { ++((struct fixture *)ctx)->cache_acquires; return 1; }

static void publish_c(void *ctx, struct asr_matrix_w0_refs *refs, __u64 generation)
{
	struct fixture *f = ctx;
	check(generation == f->generation &&
	      refs->opaque[2] == f->lease.allocation.slot[2],
	      "published C lost the provider allocation generation");
	++f->publications;
}

static void quarantine_refs(void *ctx, struct asr_matrix_w0_refs *refs)
{
	struct fixture *f = ctx;
	(void)refs;
	++f->quarantines;
}

static int consume_c(void *ctx, struct asr_matrix_w0_refs *refs, __u64 generation)
{
	struct fixture *f = ctx;
	return refs->opaque[2] == f->lease.allocation.slot[2] &&
		generation == f->generation ? 0 : -1;
}

static const struct asr_matrix_w0_submit_ops submit_ops = {
	.lock = lock_owner, .unlock = unlock_owner,
	.qualify_owner_pool = qualify_owner_pool,
	.resolve_and_pin = resolve_and_pin, .pool_contains = pool_contains,
	.prepare_for_device = prepare_device, .live_clock_identity = live_identity,
	.start_if_live = start_if_live, .wait_terminal = wait_terminal,
	.dma_drained = dma_drained, .ack_and_quiesce_irq = ack_quiesce,
	.acquire_private_c_for_cpu = acquire_c, .publish_c_generation = publish_c,
	.quarantine_forever = quarantine_refs, .consume_published_c = consume_c,
};

static struct asr_matrix_job_v1 request(void)
{
	return (struct asr_matrix_job_v1){1, 2, 1, 0, 0x31, 0x32, 0x33, 7};
}

static void setup(struct fixture *f, enum reject_case reject)
{
	memset(f, 0, sizeof(*f));
	f->reject = reject;
	f->core.bound_ops = &submit_ops;
	f->core.bound_ctx = f;
	f->authorized_core = &f->core;
}

static int provision(struct fixture *f)
{
	return asr_matrix_w0_backing_provision(&provision_ops, f, &f->lease, &f->core);
}

static void positive_integration(enum reject_case profile)
{
	struct fixture f;
	struct asr_matrix_job_v1 req = request();
	struct asr_matrix_w0_result result;
	setup(&f, profile);
	check(provision(&f) == 1, "valid named dedicated pool rejected");
	check(f.lease.state == ASR_MATRIX_W0_BACKING_SEALED &&
	      f.lease.witness.pool_cpu_base == synthetic_pool &&
	      f.lease.allocation.allocated_bytes == SYNTH_ORDER_BYTES &&
	      f.lease.spans[0].bytes == 20480 && f.lease.spans[1].bytes == 122880 &&
	      f.lease.spans[2].bytes == 24576,
	      "provider did not seal the page-order-rounded fixed FFN3 layout");
	check(f.attach_calls == 1 && f.allocate_calls == 1,
	      "backing did not use only its exact dedicated pool");
	check(f.lease.allocation.slot[0] == f.lease.allocation.cpu &&
	      (unsigned char *)f.lease.allocation.slot[1] ==
		(unsigned char *)f.lease.allocation.cpu + 20480 &&
	      (unsigned char *)f.lease.allocation.slot[2] ==
		(unsigned char *)f.lease.allocation.cpu + 143360,
	      "fixed A/B/C slot offsets changed");
	check(asr_matrix_w0_dispatch(&f.core, &submit_ops, &f, ASR_MATRIX_SUBMIT_V1,
				     sizeof(req), &req, &result) == 0,
	      "actual submit core rejected the sealed provider allocation");
	check(f.starts == 1 && f.publications == 1 && f.drains == 1 && f.acks == 1 &&
	      f.cache_acquires == 1 && !f.quarantines,
	      "provider-backed submit did not retire before single C publication");
}

static void rejected_provider_cases(void)
{
	static const enum reject_case cases[] = {
		DISABLED_NODE, ATTACH_ZERO_NO_IDENTITY, ATTACH_WRONG_IDENTITY,
		ATTACH_CHANGED_AFTER_ALLOC,
		ALLOCATOR_FAILURE, OUT_OF_RANGE_LAST_BYTE, WRONG_TRANSLATED_OFFSET,
		BAD_BITMAP_GRANULARITY, BAD_ALLOCATION_ORDER, BAD_NODE_NAME,
		BAD_EXCLUSIVITY, BAD_PLACEMENT_ATTESTATION, FRESH_POOL_NONZERO_OFFSET,
	};
	unsigned int i;
	for (i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
		struct fixture f;
		struct asr_matrix_job_v1 req = request();
		struct asr_matrix_w0_result result;
		int ret;
		setup(&f, cases[i]);
		ret = provision(&f);
		if (cases[i] == DISABLED_NODE || cases[i] == BAD_NODE_NAME ||
		    cases[i] == BAD_EXCLUSIVITY || cases[i] == BAD_PLACEMENT_ATTESTATION ||
		    cases[i] == BAD_ALLOCATION_ORDER || cases[i] == BAD_BITMAP_GRANULARITY)
			check(ret == 0 && f.lease.state == ASR_MATRIX_W0_BACKING_EMPTY,
			      "pre-side-effect admission reject was not clean");
		else
			check(ret == -1 && f.lease.state == ASR_MATRIX_W0_BACKING_QUARANTINED,
			      "post-attach uncertainty did not quarantine permanently");
		check(f.quarantine_calls == (ret == -1 ? 1u : 0u),
		      "provider omitted or duplicated its quarantine callback");
		check(!f.lease.spans[0].bytes && !f.lease.spans[1].bytes &&
		      !f.lease.spans[2].bytes,
		      "rejected provision published a partial layout");
		if (cases[i] != ATTACH_ZERO_NO_IDENTITY && cases[i] != ATTACH_WRONG_IDENTITY &&
		    cases[i] != ATTACH_CHANGED_AFTER_ALLOC &&
		    cases[i] != ALLOCATOR_FAILURE && cases[i] != OUT_OF_RANGE_LAST_BYTE &&
		    cases[i] != WRONG_TRANSLATED_OFFSET && cases[i] != BAD_BITMAP_GRANULARITY &&
		    cases[i] != FRESH_POOL_NONZERO_OFFSET)
			check(!f.lease.allocation.cpu,
			      "pre-allocation rejection unexpectedly allocated backing");
		if (cases[i] == DISABLED_NODE || cases[i] == BAD_NODE_NAME ||
		    cases[i] == BAD_EXCLUSIVITY || cases[i] == BAD_PLACEMENT_ATTESTATION ||
		    cases[i] == BAD_ALLOCATION_ORDER || cases[i] == BAD_BITMAP_GRANULARITY)
			check(!f.attach_calls && !f.allocate_calls,
			      "invalid node reached attach/allocation");
		if (cases[i] == ATTACH_ZERO_NO_IDENTITY || cases[i] == ATTACH_WRONG_IDENTITY)
			check(f.attach_calls == 1 && !f.allocate_calls,
			      "false-success or foreign pool reached allocation");
		if (cases[i] == ATTACH_CHANGED_AFTER_ALLOC)
			check(f.attach_calls == 1 && f.allocate_calls == 1 &&
			      f.identity_reads == 2 && f.quarantine_calls == 1,
			      "pool identity changed after allocation without quarantine");
		if (cases[i] == ALLOCATOR_FAILURE || cases[i] == OUT_OF_RANGE_LAST_BYTE ||
		    cases[i] == WRONG_TRANSLATED_OFFSET)
			check(f.allocate_calls == 1 && f.quarantine_calls == 1,
			      "post-allocation rejection retried or missed quarantine");
		ret = asr_matrix_w0_dispatch(&f.core, &submit_ops, &f, ASR_MATRIX_SUBMIT_V1,
				     sizeof(req), &req, &result);
		check(ret != 0 && !f.starts && !f.publications && !f.quarantines,
		      "rejected backing reached START or C publication");
		check(!result.generation && f.core.owner.state == ASR_MATRIX_IDLE,
		      "clean provider rejection changed owner or completion");
	}
}

int main(void)
{
	positive_integration(ACCEPT);
	positive_integration(ACCEPT_FRESH_POOL);
	rejected_provider_cases();
	puts("PASS W0 fixed backing HOST: synthetic dedicated pool provision and real submit-core transaction; "
	     "13 fail-closed provider cases including fresh-pool offset; no fallback operation exists, no START or C publication on reject");
	return 0;
}
