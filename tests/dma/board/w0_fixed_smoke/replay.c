// SPDX-License-Identifier: GPL-2.0
/* Host behavioral transport; byte oracle comes from the independent fixture. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "lease.h"

struct trial {
	struct smoke_lease s;
	unsigned char arena[ARENA_BYTES], cpu[C_BYTES];
	const unsigned char *gold;
	int b_seen, irq_exited, syncs, published, backing, device, module;
};

static int quiesce(void *p)
{
	struct trial *t = p;
	return t->b_seen && t->irq_exited;
}

static int acquire(void *p)
{
	struct trial *t = p;
	assert(t->b_seen && t->irq_exited);
	memcpy(t->cpu, t->arena + A_BYTES + B_BYTES, C_BYTES);
	t->syncs++;
	return !memcmp(t->cpu, t->gold, C_BYTES);
}

static void release(void *p)
{
	struct trial *t = p;
	assert(t->syncs == 1 && !t->published);
	t->published++;
	t->backing = t->device = t->module = 0;
}

static void load(const char *path, void *buf, size_t n)
{
	FILE *f = fopen(path, "rb");
	assert(f && fread(buf, 1, n, f) == n && fgetc(f) == EOF);
	assert(!fclose(f));
}

int main(int argc, char **argv)
{
	unsigned char a[A_BYTES], panel[B_BYTES], gold[C_BYTES];
	const struct asr_w0_retire_ops ops = {quiesce, acquire, release};
	assert(argc == 4);
	/* Check the last legal byte and first aligned crossing without touching hardware. */
	struct trial edge = {0};

	load(argv[1], a, A_BYTES); load(argv[2], panel, B_BYTES); load(argv[3], gold, C_BYTES);
	assert(!smoke_reserve(&edge.s, edge.arena, 0x40000000ULL-ARENA_BYTES+8, a, panel));
	assert(smoke_reserve(&edge.s, edge.arena, 0x40000000ULL-ARENA_BYTES, a, panel));
	for (unsigned scenario = 0; scenario < 4; ++scenario) {
		struct trial t = {.gold=gold, .backing=1, .device=1, .module=1};
		struct asr_w0_terminal irq = {1,2,0,2,A_BYTES+B_BYTES,C_BYTES,0,0};
		assert(smoke_reserve(&t.s, t.arena, 0x100000, a, panel));
		for (unsigned r=0; r<32; ++r) for (unsigned n=0; n<192; ++n) {
			int32_t sum = 0;
			for (unsigned k=0; k<640; ++k)
				sum += ((int)t.arena[r*640+k]-1) *
					(int8_t)t.arena[A_BYTES+((n/16)*640+k)*16+n%16];
			for (unsigned byte=0; byte<4; ++byte)
				t.arena[A_BYTES+B_BYTES+4*(r*192+n)+byte]=(uint32_t)sum>>(8*byte);
		}
		assert(!t.published && !t.syncs); /* all W payload, final B still withheld */
		t.b_seen = scenario != 1;
		t.irq_exited = scenario != 2;
		if (scenario == 3) t.arena[ARENA_BYTES-1] ^= 1;
		assert(asr_w0_finish(&t.s.owner,&t.s.job,t.b_seen ? &irq : NULL,&ops,&t) == (scenario==0));
		t.b_seen = t.irq_exited = 1;
		assert(!asr_w0_finish(&t.s.owner,&t.s.job,&irq,&ops,&t));
		assert(!smoke_reserve(&t.s,t.arena,0x100000,a,panel));
		assert(t.published == (scenario==0) && t.syncs == (scenario==0 || scenario==3));
		assert(t.backing == (scenario!=0) && t.device == t.backing && t.module == t.backing);
		assert(scenario==0 || t.s.owner.state==ASR_MATRIX_OFFLINE);
	}
	puts("FFN3 HOST: 6144 Golden words; normal publish once; withheld B, missing IRQ exit and corrupt C quarantined; all retries denied");
}
