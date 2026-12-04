// SPDX-License-Identifier: GPL-2.0
/*
 * Offline HOST half of the W0 FFN3 mixed replay. This program never maps
 * MMIO, starts DMA, or treats its synthetic clock fixture as board evidence.
 */
#include <errno.h>
#include <ctype.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#if defined(_WIN32)
#include <fcntl.h>
#include <io.h>
#include <sys/stat.h>
#endif

#include "lease.h"
#include "../../../../ps/driver/asr_w0_clock.h"

#define FFN3_A_DMA 0x00100ff8u
#define FFN3_B_DMA 0x00200fe8u
#define FFN3_C_DMA 0x00401ff8u
#define FFN3_GENERATION 1u
#define FFN3_ZA 1u

_Static_assert(sizeof(struct asr_matrix_job_v1) == 32,
	       "W0 UAPI job layout changed; regenerate ABI evidence");

struct output_context {
	FILE *c_file;
	FILE *gold_file;
	const char *published_path;
	int irq_before;
	int irq_after;
	int status_after;
	int acquired;
	int published;
};

static int file_has_size(const char *path, size_t expected)
{
	FILE *f = fopen(path, "rb");
	long size;
	if (!f)
		return 0;
	if (fseek(f, 0, SEEK_END) || (size = ftell(f)) < 0 || fclose(f))
		return 0;
	return (size_t)size == expected;
}

static int read_exact(FILE *f, void *data, size_t size)
{
	return f && fread(data, 1, size, f) == size && fgetc(f) == EOF;
}

static int output_absent(const char *path)
{
	FILE *f = fopen(path, "rb");
	if (!f)
		return errno == ENOENT;
	fclose(f);
	return 0;
}

static FILE *open_exclusive(const char *path, const char *mode)
{
#if defined(_WIN32)
	int fd = _open(path, _O_WRONLY | _O_CREAT | _O_EXCL | _O_BINARY,
		       _S_IREAD | _S_IWRITE);
	FILE *f;
	if (fd < 0)
		return NULL;
	f = fdopen(fd, mode);
	if (!f) {
		_close(fd);
		remove(path);
	}
	return f;
#else
	return fopen(path, mode);
#endif
}

static struct asr_w0_clock_snapshot expected_clock(void)
{
	struct asr_w0_clock_snapshot s = {0};
	s.fclk0_ctrl = 0x00300600u;
	s.fclk0_gate = 0;
	s.iopll_ctrl = 0x00036000u;
	s.boot_mode = 0;
	s.pll_status = 0x3fu;
	s.ps_hz = 33333333u;
	s.ccf_hz = 99999999u;
	s.ccf_enabled = 1;
	return s;
}

static int parse_u64_fields(const char *path, unsigned long long *values,
			    size_t count)
{
	char line[256];
	char *cursor, *end;
	FILE *f = fopen(path, "r");
	size_t i;
	if (!f)
		return 0;
	if (!fgets(line, sizeof(line), f) || (!feof(f) && !strchr(line, '\n'))) {
		fclose(f);
		return 0;
	}
	if (fgetc(f) != EOF || fclose(f))
		return 0;
	cursor = line;
	for (i = 0; i < count; ++i) {
		while (isspace((unsigned char)*cursor))
			++cursor;
		if (!*cursor || *cursor == '-' || *cursor == '+')
			return 0;
		errno = 0;
		values[i] = strtoull(cursor, &end, 10);
		if (errno || end == cursor || (*end && !isspace((unsigned char)*end)))
			return 0;
		cursor = end;
	}
	while (isspace((unsigned char)*cursor))
		++cursor;
	return *cursor == '\0';
}

static int admit_ffn3(struct asr_matrix_owner *owner,
		      struct asr_matrix_dma_job *job, uint32_t generation, uint32_t za)
{
	const struct asr_matrix_job_v1 descriptor = {
		1u, 2u, generation, 0u, 1u, 2u, 3u, za
	};
	const struct asr_matrix_span spans[3] = {
		{1u, FFN3_A_DMA, A_BYTES},
		{2u, FFN3_B_DMA, B_BYTES},
		{3u, FFN3_C_DMA, C_BYTES}
	};
	const unsigned long long hp0_bytes = 0x40000000ULL;
	unsigned i;
	if (!asr_matrix_begin(owner, &descriptor, spans, job))
		return 0;
	for (i = 0; i < 3; ++i)
		if (spans[i].dma >= hp0_bytes ||
		    spans[i].capacity > hp0_bytes - spans[i].dma)
			return 0;
	return 1;
}

static int prepare(const char *dir, const char *a_path, const char *b_path,
		   const char *bad_case, uint32_t generation, uint32_t za)
{
	char descriptor_path[1024], guard_path[1024];
	struct asr_w0_clock_snapshot clock = expected_clock();
	struct asr_matrix_owner owner = {ASR_MATRIX_IDLE, 0};
	struct asr_matrix_dma_job job;
	uint32_t words[7];
	uint32_t id = 0x4d4a5631u, build = ASR_W0_BUILD_IRQ_SOURCE_V1;
	uint32_t config = 0xf6064001u, abi = 1u;
	FILE *descriptor, *guard;
	unsigned int i;
	int n;

	if (bad_case && !strcmp(bad_case, "50mhz")) {
		clock.fclk0_ctrl = 0x00600600u;
		clock.ccf_hz = 49999999u;
	}
	else if (bad_case && !strcmp(bad_case, "identity"))
		config ^= 1u;
	else if (bad_case) {
		fprintf(stderr, "unknown synthetic rejection case\n");
		return 2;
	}
	if (asr_w0_clock_nominal_hz(&clock) != 99999999u) {
		fprintf(stderr, "HOST clock guard rejected (%s)\n",
			bad_case ? bad_case : "unexpected");
		return 1;
	}
	if (!asr_w0_irq_source_identity_ok(id, build, config, abi)) {
		fprintf(stderr, "HOST ABI identity rejected (%s)\n",
			bad_case ? bad_case : "unexpected");
		return 1;
	}
	if (!admit_ffn3(&owner, &job, generation, za)) {
		fprintf(stderr, "PS ownership/aperture admission rejected\n");
		return 1;
	}
	words[0] = job.node;
	words[1] = (uint32_t)job.generation;
	words[2] = (uint32_t)(job.generation >> 32);
	words[3] = job.a;
	words[4] = job.b;
	words[5] = job.c;
	words[6] = job.za;
	if (!file_has_size(a_path, A_BYTES) || !file_has_size(b_path, B_BYTES)) {
		fprintf(stderr, "FFN3 input size mismatch (A=%u B=%u bytes)\n",
			A_BYTES, B_BYTES);
		return 1;
	}
	n = snprintf(descriptor_path, sizeof(descriptor_path), "%s/descriptor.hex", dir);
	if (n < 0 || (size_t)n >= sizeof(descriptor_path))
		return 1;
	n = snprintf(guard_path, sizeof(guard_path), "%s/guard-fixture.txt", dir);
	if (n < 0 || (size_t)n >= sizeof(guard_path))
		return 1;
	descriptor = open_exclusive(descriptor_path, "w");
	if (!descriptor) {
		fprintf(stderr, "cannot create %s: %s\n", descriptor_path, strerror(errno));
		return 1;
	}
	for (i = 0; i < sizeof(words) / sizeof(words[0]); ++i)
		if (fprintf(descriptor, "%08x\n", words[i]) < 0) {
			fclose(descriptor);
			return 1;
		}
	if (fclose(descriptor))
		return 1;
	guard = open_exclusive(guard_path, "w");
	if (!guard) {
		fprintf(stderr, "cannot create %s: %s\n", guard_path, strerror(errno));
		return 1;
	}
	if (fprintf(guard,
		    "SYNTHETIC_HOST_FIXTURE_ONLY\n"
		    "identity=%08x build=%08x config=%08x abi=%08x\n"
		    "ctrl=00300600 pll=00036000 lock=0000003f gate=00000000 "
		    "boot_mode=00000000 ps_hz=33333333 nominal_hz=99999999 "
		    "ccf_hz=99999999 enabled=1\n", id, build, config, abi) < 0 || fclose(guard))
		return 1;
	printf("HOST descriptor prepared: FFN3 shadow order node/gen_lo/gen_hi/A/B/C/Za; "
	       "synthetic clock+ABI guard PASS (not board evidence)\n");
	return 0;
}

static int read_terminal(const char *path, struct asr_w0_terminal *terminal)
{
	unsigned long long v[8];
	if (!parse_u64_fields(path, v, 8) || v[1] > UINT32_MAX ||
	    v[2] > UINT32_MAX || v[3] > UINT32_MAX || v[4] > UINT32_MAX ||
	    v[5] > UINT32_MAX || v[6] > UINT32_MAX || v[7] > UINT32_MAX)
		return 0;
	terminal->generation = v[0];
	terminal->status = (uint32_t)v[1];
	terminal->error = (uint32_t)v[2];
	terminal->node = (uint32_t)v[3];
	terminal->rd_bytes = (uint32_t)v[4];
	terminal->wr_bytes = (uint32_t)v[5];
	terminal->rd_pending = (uint32_t)v[6];
	terminal->wr_pending = (uint32_t)v[7];
	return 1;
}

static int read_ack(const char *path, int *before, int *after, int *status_after)
{
	unsigned long long v[3];
	if (!parse_u64_fields(path, v, 3) || v[0] > INT32_MAX ||
	    v[1] > INT32_MAX || v[2] > INT32_MAX)
		return 0;
	*before = (int)v[0];
	*after = (int)v[1];
	*status_after = (int)v[2];
	return 1;
}

static int quiesce_irq(void *opaque)
{
	struct output_context *ctx = opaque;
	return ctx->irq_before == 1 && ctx->irq_after == 0 && ctx->status_after == 0;
}

static int acquire_c(void *opaque)
{
	struct output_context *ctx = opaque;
	unsigned char observed[C_BYTES], golden[C_BYTES];
	if (!read_exact(ctx->c_file, observed, sizeof(observed)) ||
	    !read_exact(ctx->gold_file, golden, sizeof(golden)))
		return 0;
	ctx->acquired = 1;
	return memcmp(observed, golden, sizeof(observed)) == 0;
}

static void publish_and_drop_refs(void *opaque)
{
	struct output_context *ctx = opaque;
	FILE *out;
	char pending_path[1024];
	unsigned char observed[C_BYTES], golden[C_BYTES];
	int n;
	if (!ctx->acquired || !output_absent(ctx->published_path) ||
	    fseek(ctx->c_file, 0, SEEK_SET) ||
	    !read_exact(ctx->c_file, observed, sizeof(observed)) ||
	    fseek(ctx->gold_file, 0, SEEK_SET) ||
	    !read_exact(ctx->gold_file, golden, sizeof(golden)) ||
	    memcmp(observed, golden, sizeof(observed)))
		return;
	n = snprintf(pending_path, sizeof(pending_path), "%s.pending",
		     ctx->published_path);
	if (n < 0 || (size_t)n >= sizeof(pending_path) ||
	    !output_absent(pending_path))
		return;
	out = open_exclusive(pending_path, "wb");
	if (!out)
		return;
	{
		size_t written = fwrite(observed, 1, sizeof(observed), out);
		int close_error = fclose(out);
		if (written != sizeof(observed) || close_error) {
			remove(pending_path);
			return;
		}
	}
	if (rename(pending_path, ctx->published_path) == 0)
		ctx->published = 1;
	else
		remove(pending_path);
}

static int retire(const char *terminal_path, const char *ack_path,
		  const char *c_path, const char *gold_path,
		  const char *published_path, uint32_t generation, uint32_t za)
{
	const struct asr_w0_retire_ops ops = {
		quiesce_irq, acquire_c, publish_and_drop_refs
	};
	struct asr_matrix_owner owner = {ASR_MATRIX_IDLE, 0};
	struct asr_matrix_dma_job job;
	struct asr_w0_terminal terminal;
	struct output_context ctx = {0};
	int ack_valid;
	int ack_quiesced;
	int result;

	if (!read_terminal(terminal_path, &terminal) ||
	    !output_absent(published_path)) {
		fprintf(stderr, "invalid terminal or publication path already exists\n");
		return 1;
	}
	if (!admit_ffn3(&owner, &job, generation, za)) {
		fprintf(stderr, "PS ownership admission rejected FFN3 descriptor\n");
		return 1;
	}
	ctx.c_file = fopen(c_path, "rb");
	ctx.gold_file = fopen(gold_path, "rb");
	if (!ctx.c_file || !ctx.gold_file ||
	    !file_has_size(c_path, C_BYTES) || !file_has_size(gold_path, C_BYTES)) {
		if (ctx.c_file) fclose(ctx.c_file);
		if (ctx.gold_file) fclose(ctx.gold_file);
		fprintf(stderr, "private C or independent golden has wrong size\n");
		return 1;
	}
	ctx.published_path = published_path;
	ack_valid = read_ack(ack_path, &ctx.irq_before, &ctx.irq_after,
			     &ctx.status_after);
	ack_quiesced = quiesce_irq(&ctx);
	result = asr_w0_finish(&owner, &job, &terminal, &ops, &ctx);
	if (result && !ctx.published)
		owner.state = ASR_MATRIX_OFFLINE;
	if (!result) {
		/* A terminal replay after OFFLINE must not call acquire or publish. */
		ctx.irq_before = 1;
		ctx.irq_after = 0;
		ctx.status_after = 0;
		if (asr_w0_finish(&owner, &job, &terminal, &ops, &ctx) ||
		    owner.state != ASR_MATRIX_OFFLINE || ctx.published) {
			fclose(ctx.c_file);
			fclose(ctx.gold_file);
			fprintf(stderr, "late terminal escaped OFFLINE quarantine\n");
			return 1;
		}
	}
	fclose(ctx.c_file);
	fclose(ctx.gold_file);
	if (!result || !ctx.published) {
		fprintf(stderr, "RETIRE REJECTED: owner=%d acquired=%d published=%d "
			"ACK_parse=%s IRQ_quiescence=%s; C remains private\n",
			(int)owner.state, ctx.acquired, ctx.published,
			ack_valid ? "PASS" : "FAIL",
			ack_quiesced ? "PASS" : "FAIL");
		return 1;
	}
	printf("RETIRE PASS: generation=%u IRQ/status quiesced; 6144 exact INT32 "
	       "words match independent golden; C published once\n",
	       (unsigned int)terminal.generation);
	return 0;
}

int main(int argc, char **argv)
{
	if ((argc == 5 || argc == 6) && !strcmp(argv[1], "prepare"))
		return prepare(argv[2], argv[3], argv[4], argc == 6 ? argv[5] : NULL,
			       FFN3_GENERATION, FFN3_ZA);
	if (argc == 5 && !strcmp(argv[1], "prepare-second"))
		return prepare(argv[2], argv[3], argv[4], NULL, 2u, 2u);
	if (argc == 7 && !strcmp(argv[1], "retire"))
		return retire(argv[2], argv[3], argv[4], argv[5], argv[6],
			      FFN3_GENERATION, FFN3_ZA);
	if (argc == 7 && !strcmp(argv[1], "retire-second"))
		return retire(argv[2], argv[3], argv[4], argv[5], argv[6], 2u, 2u);
	fprintf(stderr, "usage: %s prepare|prepare-second OUTDIR A.bin Bpanel.i8 | "
		"retire|retire-second TERMINAL ACK SIM-C GOLD-C PUBLISHED-C\n", argv[0]);
	return 2;
}
