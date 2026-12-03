/* SPDX-License-Identifier: GPL-2.0 */
/* Independent host oracle for the allocation-only owner policy. */
#include <stdio.h>
#include <string.h>

#include "owner_policy.h"

static unsigned int cases;

static int expect(const char *name, int actual, int wanted)
{
	++cases;
	if (!!actual != !!wanted) {
		fprintf(stderr, "%s: got %d, expected %d\n", name, actual, wanted);
		return 1;
	}
	printf("PASS %s\n", name);
	return 0;
}

static struct w0_owner_witness valid_witness(void)
{
	struct w0_owner_witness w = {0};

	memcpy(w.kernel_revision, W0_POLICY_KERNEL_REVISION, 41);
	memset(w.private_config_sha256, 'a', 64);
	w.private_config_sha256[64] = '\0';
	memcpy(w.boot_config_sha256, w.private_config_sha256, 65);
	memcpy(w.effective_dtb_sha256, W0_POLICY_EFFECTIVE_DTB_SHA256, 65);
	w.private_config_reviewed = 1;
	w.boot_witness_captured = 1;
	w.static_device_registered = 1;
	w.device_never_bound = 1;
	w.device_cannot_unregister = 1;
	w.dma_configured_for_hp0 = 1;
	w.dma_ops_boot_lifetime = 1;
	w.dma_pool_reserved_before_allocation = 1;
	w.dma_pool_exclusive_to_w0 = 1;
	w.dma_pool_unavailable_to_general_allocators = 1;
	w.cma_and_fallback_cannot_escape_pool = 1;
	w.exclusive_irq_action_reserved = 1;
	w.irq_action_no_autoen = 1;
	w.irq_cookie_boot_lifetime = 1;
	w.dma_mask = UINT32_MAX;
	w.coherent_dma_mask = UINT32_MAX;
	w.bus_dma_limit = W0_POLICY_HP0_BYTES - 1;
	w.hp0_dma_aperture = (struct w0_policy_range){0, W0_POLICY_HP0_BYTES};
	w.dma_to_phys_map = (struct w0_policy_dma_map){
		.dma_start = 0,
		.physical_start = 0,
		.size = W0_POLICY_HP0_BYTES
	};
	w.authorized_ddr = (struct w0_policy_range){0, W0_POLICY_HP0_BYTES};
	w.allocator_pool = (struct w0_policy_range){0x10000000, 0x100000};
	w.reserved[0] = (struct w0_policy_range){
		W0_POLICY_RESERVED_START,
		W0_POLICY_RESERVED_END - W0_POLICY_RESERVED_START
	};
	w.reserved_count = 1;
	return w;
}

static struct w0_policy_allocation valid_allocation(void)
{
	return (struct w0_policy_allocation){
		.allocation_nonnull = 1,
		.dma_address = 0x10000000,
		.physical_address = 0x10000000,
		.requested_bytes = W0_POLICY_ARENA_BYTES,
		.allocated_bytes = W0_POLICY_ARENA_BYTES
	};
}

int main(void)
{
	struct w0_owner_witness w;
	struct w0_policy_allocation a;
	struct w0_lease lease;
	unsigned int failures = 0;

	w = valid_witness();
	failures += expect("valid pinned witness", w0_policy_witness_valid(&w), 1);
	a = valid_allocation();
	failures += expect("valid fixed arena", w0_policy_allocation_valid(&w, &a), 1);

	/* A zero DMA address is valid when the complete physical range is mapped. */
	w = valid_witness();
	w.allocator_pool = (struct w0_policy_range){0, 0x100000};
	a = valid_allocation();
	a.dma_address = 0;
	a.physical_address = 0;
	failures += expect("zero DMA address is valid", w0_policy_allocation_valid(&w, &a), 1);

	w = valid_witness();
	failures += expect("missing witness", w0_policy_witness_valid(NULL), 0);
	w.kernel_revision[0] = '0';
	failures += expect("wrong kernel revision", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.private_config_reviewed = 0;
	failures += expect("private config not reviewed", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.boot_witness_captured = 0;
	failures += expect("boot config not witnessed", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	memcpy(w.boot_config_sha256, W0_POLICY_PRODUCTION_CONFIG_SHA256, 65);
	failures += expect("production config cannot stand in for private config",
			   w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.boot_config_sha256[5] = w.boot_config_sha256[5] == 'a' ? 'b' : 'a';
	failures += expect("boot and private config mismatch", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.effective_dtb_sha256[5] = w.effective_dtb_sha256[5] == 'a' ? 'b' : 'a';
	failures += expect("unrecognized effective DT", w0_policy_witness_valid(&w), 0);

	w = valid_witness();
	w.static_device_registered = 0;
	failures += expect("device registration missing", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.device_never_bound = 0;
	failures += expect("device can bind", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.device_cannot_unregister = 0;
	failures += expect("device teardown not excluded", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.dma_configured_for_hp0 = 0;
	failures += expect("DMA configuration not bound to HP0", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.dma_ops_boot_lifetime = 0;
	failures += expect("DMA ops lifetime not pinned", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.dma_pool_reserved_before_allocation = 0;
	failures += expect("pool not reserved before allocation", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.dma_pool_exclusive_to_w0 = 0;
	failures += expect("pool not exclusive to W0", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.dma_pool_unavailable_to_general_allocators = 0;
	failures += expect("pool remains available to general allocators",
			   w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.cma_and_fallback_cannot_escape_pool = 0;
	failures += expect("allocator fallback can escape pool", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.exclusive_irq_action_reserved = 0;
	failures += expect("exclusive IRQ action not reserved", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.irq_action_no_autoen = 0;
	failures += expect("IRQ action is not initially disabled", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.irq_cookie_boot_lifetime = 0;
	failures += expect("IRQ cookie lifetime not pinned", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.private_config_sha256[3] = 'z';
	failures += expect("malformed private config hash", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	memset(w.private_config_sha256, '0', 64);
	w.private_config_sha256[64] = '\0';
	memcpy(w.boot_config_sha256, w.private_config_sha256, 65);
	failures += expect("zero config digest rejected", w0_policy_witness_valid(&w), 0);

	w = valid_witness();
	w.dma_mask = 0x0fffffff;
	failures += expect("DMA mask truncates configured mapping", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.coherent_dma_mask = 0x0fffffff;
	failures += expect("coherent mask truncates configured mapping", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.bus_dma_limit = 0x0fffffff;
	failures += expect("bus limit truncates configured mapping", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.bus_dma_limit = UINT32_MAX;
	failures += expect("bus limit must match HP0 aperture",
			   w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.hp0_dma_aperture.size -= W0_POLICY_PAGE_BYTES;
	failures += expect("wrong HP0 aperture extent", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.dma_to_phys_map.physical_start = 0x1000;
	failures += expect("offset HP0 translation rejected", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.allocator_pool.start = W0_POLICY_RESERVED_START;
	w.allocator_pool.size = W0_POLICY_PAGE_BYTES;
	failures += expect("pool intersects pinned memreserve", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.reserved_count = 0;
	failures += expect("known boot reservation missing", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.reserved_count = W0_POLICY_MAX_RESERVED + 1;
	failures += expect("reserved range array overflow", w0_policy_witness_valid(&w), 0);
	w = valid_witness();
	w.allocator_pool.start = W0_POLICY_HP0_BYTES - 0x80000;
	w.allocator_pool.size = 0x100000;
	failures += expect("pool crosses HP0 boundary", w0_policy_witness_valid(&w), 0);

	w = valid_witness();
	a = valid_allocation();
	a.allocation_nonnull = 0;
	failures += expect("null allocation rejected", w0_policy_allocation_valid(&w, &a), 0);
	a = valid_allocation();
	a.requested_bytes--;
	failures += expect("wrong requested arena size", w0_policy_allocation_valid(&w, &a), 0);
	a = valid_allocation();
	a.allocated_bytes += W0_POLICY_PAGE_BYTES;
	failures += expect("unexpected allocation extent", w0_policy_allocation_valid(&w, &a), 0);
	a = valid_allocation();
	a.dma_address += 1;
	failures += expect("unaligned DMA handle", w0_policy_allocation_valid(&w, &a), 0);
	a = valid_allocation();
	a.physical_address += 1;
	failures += expect("unaligned CPU physical address", w0_policy_allocation_valid(&w, &a), 0);
	a = valid_allocation();
	a.dma_address = UINT64_MAX - W0_POLICY_PAGE_BYTES + 1;
	failures += expect("DMA_MAPPING_ERROR and overflow handle rejected",
			   w0_policy_allocation_valid(&w, &a), 0);
	a = valid_allocation();
	a.physical_address = w.allocator_pool.start + w.allocator_pool.size -
			    W0_POLICY_ARENA_BYTES + W0_POLICY_PAGE_BYTES;
	a.dma_address = a.physical_address;
	failures += expect("arena crossing the reserved pool end",
			   w0_policy_allocation_valid(&w, &a), 0);
	a = valid_allocation();
	a.physical_address = W0_POLICY_RESERVED_START;
	a.dma_address = W0_POLICY_RESERVED_START;
	failures += expect("arena in reserved physical memory",
			   w0_policy_allocation_valid(&w, &a), 0);
	a = valid_allocation();
	a.physical_address = 0x11000000;
	failures += expect("DMA handle does not translate to allocation",
			   w0_policy_allocation_valid(&w, &a), 0);

	w = valid_witness();
	a = valid_allocation();
	memset(&lease, 0, sizeof(lease));
	failures += expect("first owner begins allocation lease",
			   w0_lease_begin(&lease, &w), 1);
	failures += expect("second owner is rejected",
			   w0_lease_begin(&lease, &w), 0);
	failures += expect("valid allocation recorded exactly once",
			   w0_lease_record_allocation(&lease, &a), 1);
	failures += expect("duplicate allocation result rejected",
			   w0_lease_record_allocation(&lease, &a), 0);
	failures += expect("preseal cleanup refused after START",
			   w0_lease_rollback_preseal(&lease, 1, 0), 0);
	failures += expect("preseal cleanup refused after IRQ arm",
			   w0_lease_rollback_preseal(&lease, 0, 1), 0);
	failures += expect("valid pre-start allocation can be rolled back",
			   w0_lease_rollback_preseal(&lease, 0, 0), 1);
	failures += expect("rollback releases arena but keeps permanent owner refs",
			   lease.state == W0_LEASE_RELEASED &&
			   lease.retained_resources == (W0_LEASE_DEVICE | W0_LEASE_DMA_CONFIG |
							W0_LEASE_IRQ_COOKIE), 1);

	/* A NULL result is a one-shot failure; rollback preserves permanent refs. */
	memset(&lease, 0, sizeof(lease));
	a = valid_allocation();
	a.allocation_nonnull = 0;
	failures += expect("NULL allocation result recorded",
			   w0_lease_begin(&lease, &w) &&
			   !w0_lease_record_allocation(&lease, &a) &&
			   lease.state == W0_LEASE_PREPARING, 1);
	failures += expect("second allocation after NULL rejected",
			   !w0_lease_record_allocation(&lease, &a), 1);
	failures += expect("NULL allocation permits safe preseal rollback",
			   w0_lease_rollback_preseal(&lease, 0, 0) &&
			   lease.state == W0_LEASE_RELEASED &&
			   lease.retained_resources == (W0_LEASE_DEVICE | W0_LEASE_DMA_CONFIG |
							W0_LEASE_IRQ_COOKIE), 1);

	/* Begin snapshots the witness; caller mutation cannot widen the pool. */
	memset(&lease, 0, sizeof(lease));
	a = valid_allocation();
	failures += expect("lease snapshots validated pool witness",
			   w0_lease_begin(&lease, &w), 1);
	w.allocator_pool = (struct w0_policy_range){0x10000000, 0x200000};
	failures += expect("caller witness mutation does not replace lease pool",
			   w0_lease_record_allocation(&lease, &a), 1);

	/* Sealed memory cannot use the preseal rollback path before OFFLINE. */
	memset(&lease, 0, sizeof(lease));
	w = valid_witness();
	a = valid_allocation();
	failures += expect("sealed lease rejects rollback before OFFLINE",
			   w0_lease_begin(&lease, &w) &&
			   w0_lease_record_allocation(&lease, &a) &&
			   w0_lease_seal(&lease) &&
			   !w0_lease_rollback_preseal(&lease, 0, 0) &&
			   lease.state == W0_LEASE_SEALED, 1);

	memset(&lease, 0, sizeof(lease));
	failures += expect("lease begins before seal",
			   w0_lease_begin(&lease, &w), 1);
	failures += expect("allocation required before seal",
			   w0_lease_seal(&lease), 0);
	failures += expect("valid allocation can be sealed",
			   w0_lease_record_allocation(&lease, &a) &&
			   w0_lease_seal(&lease), 1);
	failures += expect("sealed lease enters OFFLINE",
			   w0_lease_quarantine(&lease), 1);
	failures += expect("OFFLINE retains all owner resources",
			   lease.state == W0_LEASE_OFFLINE &&
			   lease.retained_resources == (W0_LEASE_DEVICE | W0_LEASE_DMA_CONFIG |
							W0_LEASE_ARENA | W0_LEASE_IRQ_COOKIE), 1);
	failures += expect("OFFLINE cannot be released by preseal rollback",
			   w0_lease_rollback_preseal(&lease, 0, 0), 0);
	failures += expect("OFFLINE remains terminal",
			   lease.state == W0_LEASE_OFFLINE && lease.retained_resources != 0, 1);

	/* Target CMA can return CPU memory with DMA_MAPPING_ERROR. Never free it. */
	memset(&lease, 0, sizeof(lease));
	a = valid_allocation();
	a.dma_address = UINT64_MAX;
	failures += expect("invalid nonnull CMA result quarantined",
			   w0_lease_begin(&lease, &w) &&
			   !w0_lease_record_allocation(&lease, &a) &&
			   lease.state == W0_LEASE_OFFLINE, 1);
	failures += expect("CMA invalid handle retains arena and permanent refs",
			   lease.retained_resources == (W0_LEASE_DEVICE | W0_LEASE_DMA_CONFIG |
							W0_LEASE_ARENA | W0_LEASE_IRQ_COOKIE), 1);
	failures += expect("invalid CMA result cannot be replaced",
			   !w0_lease_record_allocation(&lease, &(struct w0_policy_allocation){0}), 1);
	failures += expect("invalid CMA result has no rollback escape",
			   !w0_lease_rollback_preseal(&lease, 0, 0), 1);

	if (failures)
		return 1;
	printf("PASS all %u independent owner policy cases\n", cases);
	return 0;
}
