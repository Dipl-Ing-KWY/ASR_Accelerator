"""Independent oracle for optimized per-work TX/RX guard validation."""
from __future__ import annotations

SENTINEL = 0xA5
GUARD = 8
MAX_LEN = 4096
BUFFER_SIZE = GUARD + MAX_LEN + 32 + 32


def verify_guard_ranges(tx_actual: bytes, rx_actual: bytes, tx_payload: bytes,
                        rx_payload_len: int) -> bool:
    """Match the original byte loop while allowing RX payload to be arbitrary.

    The exact TX payload is checked. Every TX byte outside it and every RX byte
    outside its payload range must remain the sentinel. The RX payload is
    deliberately not inspected.
    """
    if not 0 <= rx_payload_len <= MAX_LEN or len(tx_payload) > MAX_LEN:
        return False
    if len(tx_actual) != BUFFER_SIZE or len(rx_actual) != BUFFER_SIZE:
        return False
    tx_end = GUARD + len(tx_payload)
    rx_end = GUARD + rx_payload_len
    if tx_actual[GUARD:tx_end] != tx_payload:
        return False
    if any(value != SENTINEL for value in tx_actual[:GUARD] + tx_actual[tx_end:]):
        return False
    if any(value != SENTINEL for value in rx_actual[:GUARD] + rx_actual[rx_end:]):
        return False
    return True


def reference_byte_loop(tx_actual: bytes, rx_actual: bytes, tx_payload: bytes,
                        rx_payload_len: int) -> bool:
    """Straight-line reference equivalent to the original M5 byte loop."""
    if not 0 <= rx_payload_len <= MAX_LEN or len(tx_payload) > MAX_LEN:
        return False
    if len(tx_actual) != BUFFER_SIZE or len(rx_actual) != BUFFER_SIZE:
        return False
    valid = True
    for index in range(BUFFER_SIZE):
        expected_tx = tx_payload[index - GUARD] if GUARD <= index < GUARD + len(tx_payload) else SENTINEL
        expected_rx = None if GUARD <= index < GUARD + rx_payload_len else SENTINEL
        if tx_actual[index] != expected_tx or (expected_rx is not None and rx_actual[index] != expected_rx):
            valid = False
    return valid
