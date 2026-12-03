/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_W0_FIXED_OWNER_POLICY_H
#define ASR_W0_FIXED_OWNER_POLICY_H

/*
 * Pure host policy for a possible boot-lifetime W0 DMA owner.
 *
 * This file creates no Linux device, DMA mapping or allocation, IRQ action,
 * MMIO access, or START path. A host test can check the policy inputs, but
 * only an independently reviewed replacement kernel and boot can establish
 * those inputs. The allocation-only policy has no post-seal release path.
 */
#include <stdint.h>

#define W0_POLICY_KERNEL_REVISION \
	"31626ef92ff11f9d3dee01926720572666fcc65a"
#define W0_POLICY_EFFECTIVE_DTB_SHA256 \
	"95509c013d5af06c7eb60ebec5a783a7eb55aea05c08127da1ac4acf3139dbf1"
#define W0_POLICY_PRODUCTION_CONFIG_SHA256 \
	"486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486"

#define W0_POLICY_PAGE_BYTES 4096u
#define W0_POLICY_ARENA_BYTES 167936u
#define W0_POLICY_HP0_BYTES 0x40000000ull
#define W0_POLICY_RESERVED_START 0x2f12c000ull
#define W0_POLICY_RESERVED_END 0x30000000ull
#define W0_POLICY_MAX_RESERVED 8u

enum w0_lease_state {
	W0_LEASE_EMPTY = 0,
	W0_LEASE_PREPARING,
	W0_LEASE_SEALED,
	W0_LEASE_OFFLINE,
	W0_LEASE_RELEASED
};

enum w0_lease_resource {
	W0_LEASE_DEVICE = 1u << 0,
	W0_LEASE_DMA_CONFIG = 1u << 1,
	W0_LEASE_ARENA = 1u << 2,
	W0_LEASE_IRQ_COOKIE = 1u << 3
};

struct w0_policy_range {
	uint64_t start;
	uint64_t size;
};

struct w0_policy_dma_map {
	uint64_t dma_start;
	uint64_t physical_start;
	uint64_t size;
};

struct w0_owner_witness {
	char kernel_revision[41];
	char private_config_sha256[65];
	char boot_config_sha256[65];
	char effective_dtb_sha256[65];

	/* Each flag stands for a reviewed build, source, or boot observation. */
	int private_config_reviewed;
	int boot_witness_captured;
	int static_device_registered;
	int device_never_bound;
	int device_cannot_unregister;
	int dma_configured_for_hp0;
	int dma_ops_boot_lifetime;
	int dma_pool_reserved_before_allocation;
	int dma_pool_exclusive_to_w0;
	int dma_pool_unavailable_to_general_allocators;
	int cma_and_fallback_cannot_escape_pool;
	int exclusive_irq_action_reserved;
	int irq_action_no_autoen;
	int irq_cookie_boot_lifetime;

	uint64_t dma_mask;
	uint64_t coherent_dma_mask;
	uint64_t bus_dma_limit;
	struct w0_policy_range hp0_dma_aperture;
	struct w0_policy_dma_map dma_to_phys_map;
	struct w0_policy_range authorized_ddr;
	struct w0_policy_range allocator_pool;
	struct w0_policy_range reserved[W0_POLICY_MAX_RESERVED];
	unsigned int reserved_count;
};

struct w0_policy_allocation {
	int allocation_nonnull;
	uint64_t dma_address;
	uint64_t physical_address;
	uint64_t requested_bytes;
	uint64_t allocated_bytes;
};

struct w0_lease {
	enum w0_lease_state state;
	unsigned int retained_resources;
	int allocation_valid;
	int allocation_result_seen;
	uint64_t dma_address;
	uint64_t physical_address;
	uint64_t allocation_bytes;
	struct w0_policy_range allocator_pool;
};

static inline int w0_policy_text_equal(const char *left, const char *right,
				       unsigned int length)
{
	unsigned int i;

	for (i = 0; i < length; ++i) {
		if (left[i] != right[i])
			return 0;
	}
	return left[length] == '\0' && right[length] == '\0';
}

static inline int w0_policy_sha256_valid(const char *value)
{
	unsigned int i;
	int nonzero = 0;

	for (i = 0; i < 64; ++i) {
		if (!((value[i] >= '0' && value[i] <= '9') ||
		      (value[i] >= 'a' && value[i] <= 'f')))
			return 0;
		nonzero |= value[i] != '0';
	}
	return value[64] == '\0' && nonzero;
}

static inline int w0_policy_range_end(struct w0_policy_range range,
				      uint64_t *end)
{
	if (!range.size || range.start > UINT64_MAX - range.size)
		return 0;
	*end = range.start + range.size;
	return 1;
}

static inline int w0_policy_contains(struct w0_policy_range outer,
				     struct w0_policy_range inner)
{
	uint64_t outer_end, inner_end;

	return w0_policy_range_end(outer, &outer_end) &&
	       w0_policy_range_end(inner, &inner_end) &&
	       inner.start >= outer.start && inner_end <= outer_end;
}

static inline int w0_policy_overlaps(struct w0_policy_range left,
				     struct w0_policy_range right)
{
	uint64_t left_end, right_end;

	if (!w0_policy_range_end(left, &left_end) ||
	    !w0_policy_range_end(right, &right_end))
		return 1;
	return left.start < right_end && right.start < left_end;
}

static inline int w0_policy_witness_valid(const struct w0_owner_witness *w)
{
	struct w0_policy_range dram = {0, W0_POLICY_HP0_BYTES};
	struct w0_policy_range known_reserved = {
		W0_POLICY_RESERVED_START,
		W0_POLICY_RESERVED_END - W0_POLICY_RESERVED_START
	};
	uint64_t reserved_end;
	unsigned int i;
	int has_known_reserved = 0;

	if (!w || !w0_policy_text_equal(w->kernel_revision,
					 W0_POLICY_KERNEL_REVISION, 40) ||
	    !w0_policy_sha256_valid(w->private_config_sha256) ||
	    w0_policy_text_equal(w->private_config_sha256,
				 W0_POLICY_PRODUCTION_CONFIG_SHA256, 64) ||
	    !w0_policy_text_equal(w->boot_config_sha256,
				  w->private_config_sha256, 64) ||
	    !w0_policy_text_equal(w->effective_dtb_sha256,
				  W0_POLICY_EFFECTIVE_DTB_SHA256, 64) ||
	    !w->private_config_reviewed || !w->boot_witness_captured ||
	    !w->static_device_registered || !w->device_never_bound ||
	    !w->device_cannot_unregister || !w->dma_configured_for_hp0 ||
	    !w->dma_ops_boot_lifetime || !w->dma_pool_reserved_before_allocation ||
	    !w->dma_pool_exclusive_to_w0 ||
	    !w->dma_pool_unavailable_to_general_allocators ||
	    !w->cma_and_fallback_cannot_escape_pool ||
	    !w->exclusive_irq_action_reserved || !w->irq_action_no_autoen ||
	    !w->irq_cookie_boot_lifetime ||
	    w->dma_mask < W0_POLICY_HP0_BYTES - 1 || w->dma_mask > UINT32_MAX ||
	    w->coherent_dma_mask < W0_POLICY_HP0_BYTES - 1 ||
	    w->coherent_dma_mask > UINT32_MAX ||
	    w->bus_dma_limit != W0_POLICY_HP0_BYTES - 1 ||
	    w->hp0_dma_aperture.start != 0 ||
	    w->hp0_dma_aperture.size != W0_POLICY_HP0_BYTES ||
	    w->dma_to_phys_map.dma_start != 0 ||
	    w->dma_to_phys_map.physical_start != 0 ||
	    w->dma_to_phys_map.size != W0_POLICY_HP0_BYTES ||
	    !w0_policy_contains(w->authorized_ddr, w->allocator_pool) ||
	    !w0_policy_contains(dram, w->authorized_ddr) ||
	    w->allocator_pool.start % W0_POLICY_PAGE_BYTES ||
	    w->allocator_pool.size % W0_POLICY_PAGE_BYTES ||
	    w->allocator_pool.size < W0_POLICY_ARENA_BYTES ||
	    w->reserved_count > W0_POLICY_MAX_RESERVED)
		return 0;

	for (i = 0; i < w->reserved_count; ++i) {
		if (!w0_policy_range_end(w->reserved[i], &reserved_end) ||
		    w0_policy_overlaps(w->allocator_pool, w->reserved[i]))
			return 0;
		if (w->reserved[i].start == known_reserved.start &&
		    reserved_end == W0_POLICY_RESERVED_END)
			has_known_reserved = 1;
	}
	return has_known_reserved;
}

static inline int
w0_policy_allocation_in_pool(struct w0_policy_range pool,
			     const struct w0_policy_allocation *a)
{
	/* The complete fixed arena occupies exactly 41 target pages. */
	return a && a->allocation_nonnull &&
	       a->requested_bytes == W0_POLICY_ARENA_BYTES &&
	       a->allocated_bytes == W0_POLICY_ARENA_BYTES &&
	       a->dma_address == a->physical_address &&
	       a->dma_address % W0_POLICY_PAGE_BYTES == 0 &&
	       w0_policy_contains(pool, (struct w0_policy_range){
			a->physical_address, a->allocated_bytes});
}

static inline int
w0_policy_allocation_valid(const struct w0_owner_witness *w,
			   const struct w0_policy_allocation *a)
{
	return w0_policy_witness_valid(w) &&
	       w0_policy_allocation_in_pool(w->allocator_pool, a);
}

/*
 * Caller serializes this policy. Preflight pins the device, DMA setup and
 * initially disabled IRQ for the boot. This is not a kernel-ready signal.
 */
static inline int w0_lease_begin(struct w0_lease *lease,
				 const struct w0_owner_witness *w)
{
	if (!lease || lease->state != W0_LEASE_EMPTY ||
	    !w0_policy_witness_valid(w))
		return 0;
	lease->state = W0_LEASE_PREPARING;
	lease->retained_resources = W0_LEASE_DEVICE | W0_LEASE_DMA_CONFIG |
				    W0_LEASE_IRQ_COOKIE;
	lease->allocation_valid = 0;
	lease->allocation_result_seen = 0;
	lease->allocator_pool = w->allocator_pool;
	return 1;
}

/*
 * A failed NULL allocation leaves PREPARING for explicit safe rollback.
 * Any non-NULL allocation with an invalid DMA handle is quarantined because
 * target arm_dma_free reconstructs a page from the returned DMA address.
 */
static inline int
w0_lease_record_allocation(struct w0_lease *lease,
			   const struct w0_policy_allocation *a)
{
	if (!lease || lease->state != W0_LEASE_PREPARING ||
	    lease->allocation_result_seen || !a)
		return 0;
	lease->allocation_result_seen = 1;
	if (!a->allocation_nonnull)
		return 0;
	lease->retained_resources |= W0_LEASE_ARENA;
	lease->dma_address = a->dma_address;
	lease->physical_address = a->physical_address;
	lease->allocation_bytes = a->allocated_bytes;
	lease->allocation_valid =
		w0_policy_allocation_in_pool(lease->allocator_pool, a);
	if (!lease->allocation_valid)
		lease->state = W0_LEASE_OFFLINE;
	return lease->allocation_valid;
}

static inline int w0_lease_seal(struct w0_lease *lease)
{
	if (!lease || lease->state != W0_LEASE_PREPARING ||
	    !lease->allocation_valid)
		return 0;
	lease->state = W0_LEASE_SEALED;
	return 1;
}

static inline int w0_lease_rollback_preseal(struct w0_lease *lease,
					    int start_issued, int irq_armed)
{
	if (!lease || lease->state != W0_LEASE_PREPARING ||
	    start_issued || irq_armed)
		return 0;
	lease->state = W0_LEASE_RELEASED;
	/* A valid coherent handle can be freed before any device access. */
	lease->retained_resources &= ~W0_LEASE_ARENA;
	lease->allocation_valid = 0;
	return 1;
}

static inline int w0_lease_quarantine(struct w0_lease *lease)
{
	if (!lease || (lease->state != W0_LEASE_PREPARING &&
		       lease->state != W0_LEASE_SEALED))
		return 0;
	lease->state = W0_LEASE_OFFLINE;
	return 1;
}

#endif
