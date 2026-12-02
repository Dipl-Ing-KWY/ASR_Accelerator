#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define GUARD_BYTES 8u
#define TX_BYTES 77904u
#define RX_BYTES 49224u
#define INPUT_BYTES 77832u
#define OUTPUT_BYTES 49152u

static bool span_matches(const uint8_t *src, const uint8_t *expected,
			 size_t len, uint8_t fill)
{
	size_t i;

	if (expected)
		return !memcmp(src, expected, len);
	for (i = 0; i < len; ++i)
		if (src[i] != fill)
			return false;
	return true;
}

static bool verify_buffers(const uint8_t *tx, size_t tx_bytes,
			   const uint8_t *rx, size_t rx_bytes,
			   const uint8_t *expected_tx,
			   size_t input_bytes, size_t output_bytes)
{
	size_t tx_end = GUARD_BYTES + input_bytes;
	size_t rx_end = GUARD_BYTES + output_bytes;

	if (tx_end > tx_bytes || rx_end > rx_bytes)
		return false;
	return span_matches(tx, NULL, GUARD_BYTES, 0xa5) &&
		span_matches(tx + GUARD_BYTES, expected_tx, input_bytes, 0) &&
		span_matches(tx + tx_end, NULL, tx_bytes - tx_end, 0xa5) &&
		span_matches(rx, NULL, GUARD_BYTES, 0xa5) &&
		span_matches(rx + rx_end, NULL, rx_bytes - rx_end, 0xa5);
}

static void check_guard_mutations(uint8_t *buf, size_t begin,
				  size_t end, const uint8_t *tx,
				  const uint8_t *rx, const uint8_t *expected_tx)
{
	size_t probes[] = {begin, begin + 1u, end - 2u, end - 1u};
	size_t i;

	for (i = 0; i < sizeof(probes) / sizeof(probes[0]); ++i) {
		buf[probes[i]] = 0;
		assert(!verify_buffers(tx, TX_BYTES, rx, RX_BYTES,
				       expected_tx, INPUT_BYTES, OUTPUT_BYTES));
		buf[probes[i]] = 0xa5;
	}
	assert(verify_buffers(tx, TX_BYTES, rx, RX_BYTES,
			      expected_tx, INPUT_BYTES, OUTPUT_BYTES));
}

int main(void)
{
	uint8_t *tx = malloc(TX_BYTES);
	uint8_t *rx = malloc(RX_BYTES);
	uint8_t *expected_tx = malloc(INPUT_BYTES);
	size_t i;

	assert(tx && rx && expected_tx);
	memset(tx, 0xa5, TX_BYTES);
	memset(rx, 0xa5, RX_BYTES);
	for (i = 0; i < INPUT_BYTES; ++i)
		expected_tx[i] = (uint8_t)(i * 37u + 11u);
	memcpy(tx + GUARD_BYTES, expected_tx, INPUT_BYTES);
	memset(rx + GUARD_BYTES, 0x3c, OUTPUT_BYTES);
	assert(verify_buffers(tx, TX_BYTES, rx, RX_BYTES,
			      expected_tx, INPUT_BYTES, OUTPUT_BYTES));

	/* Probe both guards at every edge while retaining exact whole-span checks. */
	check_guard_mutations(tx, 0, GUARD_BYTES,
			      tx, rx, expected_tx);
	check_guard_mutations(tx, GUARD_BYTES + INPUT_BYTES,
			      TX_BYTES, tx, rx, expected_tx);
	check_guard_mutations(rx, 0, GUARD_BYTES,
			      tx, rx, expected_tx);
	check_guard_mutations(rx, GUARD_BYTES + OUTPUT_BYTES,
			      RX_BYTES, tx, rx, expected_tx);

	/* Detect TX data corruption at both ends and around the old 512-byte chunk. */
	{
		size_t probes[] = {0, 511, 512, 513, INPUT_BYTES - 1u};
		for (i = 0; i < sizeof(probes) / sizeof(probes[0]); ++i) {
			tx[GUARD_BYTES + probes[i]] ^= 0x80;
			assert(!verify_buffers(tx, TX_BYTES, rx, RX_BYTES,
					       expected_tx, INPUT_BYTES, OUTPUT_BYTES));
			tx[GUARD_BYTES + probes[i]] ^= 0x80;
		}
	}

	assert(!verify_buffers(tx, GUARD_BYTES + INPUT_BYTES - 1u,
				rx, RX_BYTES, expected_tx,
				INPUT_BYTES, OUTPUT_BYTES));
	assert(!verify_buffers(tx, TX_BYTES, rx,
				GUARD_BYTES + OUTPUT_BYTES - 1u,
				expected_tx, INPUT_BYTES, OUTPUT_BYTES));
	puts("U1 direct span comparison: PASS (TX/RX data and every guard edge)");
	free(expected_tx);
	free(rx);
	free(tx);
	return 0;
}
