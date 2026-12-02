import json
import unittest
from pathlib import Path

from i2s_tx_oracle import (
    LogicalFrame,
    OracleFailure,
    PinSample,
    SLOT_BITS,
    encode_frames,
    sample_word_bits,
    signed16,
    validate_accepted_frames,
    validate_axi_stability,
    validate_drain_trace,
    validate_serial_frames,
)


FIXTURE = Path(__file__).parent / "fixtures/i2s_tx_frames.json"


def make_trace(frames, terminal):
    serial = encode_frames(frames)
    count = len(serial)
    rows = []
    for index in range(count + 1):
        if index < count:
            sample = serial[index]
            lrck, sd = sample.lrck, sample.sd
        else:
            lrck, sd = 0, 0
        rows.append({
            "edge_type": "rising", "capture_active": 1, "lrck": lrck, "sd": sd,
            "sent": min(index // (2 * SLOT_BITS), len(frames)),
            "done": int(terminal == "done" and index == count),
            "stopped": int(terminal == "stopped" and index == count),
            "fault": int(terminal == "fault" and index == count),
        })
    return rows


class I2sTxOracleTests(unittest.TestCase):
    def test_fixture_is_explicit_frozen_leaf_contract(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        contract = fixture["contract"]
        self.assertEqual(contract["id"], "i2s_tx_serializer_v1")
        self.assertEqual(contract["slot_bits"], 32)
        self.assertEqual(contract["valid_bits"], 16)
        self.assertEqual(contract["lrck_left"], 0)
        self.assertEqual(contract["lrck_right"], 1)
        self.assertEqual(contract["i2s_delay_rising_samples"], 1)
        frames = [
            LogicalFrame(row["seq"], row["left"], row["right"], row["last"])
            for row in fixture["frames"]
        ]
        self.assertEqual([row.frame_data for row in frames], [int(row["frame_data_hex"], 16) for row in fixture["frames"]])
        self.assertTrue(frames[-1].last)

    def test_known_signed_extremes_and_serial_slot_encoding(self):
        self.assertEqual(signed16(0x8000), -32768)
        self.assertEqual(signed16(0x7FFF), 32767)
        bits = sample_word_bits(-32768)
        self.assertEqual(len(bits), 32)
        self.assertEqual(bits[:18], [0] + [1] + [0] * 15 + [0])
        self.assertEqual(bits[-15:], [0] * 15)

    def test_reference_encoder_and_independent_decoder_round_trip(self):
        frames = [
            LogicalFrame(0, -32768, 32767),
            LogicalFrame(1, 0x1234, -0x2345),
            LogicalFrame(2, -1, 0),
            LogicalFrame(3, 0x55AA, -0x55AA, True),
        ]
        observed = encode_frames(frames)
        validate_serial_frames(observed, frames)
        self.assertEqual(len(observed), 4 * 2 * 32)

    def test_drain_ack_is_after_final_right_pad_at_next_left_tick(self):
        frame = [LogicalFrame(0, -32768, 32767, True)]
        result = validate_drain_trace(make_trace(frame, "done"), frame, terminal="done")
        self.assertEqual(result["terminal_rising_index"], 64)

    def test_early_ack_is_rejected(self):
        frame = [LogicalFrame(0, -32768, 32767, True)]
        rows = make_trace(frame, "done")
        rows[-1]["done"] = 0
        rows[-2]["done"] = 1
        with self.assertRaisesRegex(OracleFailure, "done must assert exactly"):
            validate_drain_trace(rows, frame, terminal="done")

    def test_slot_polarity_or_padding_corruption_is_rejected(self):
        frame = [LogicalFrame(0, 0x1234, -0x2345, True)]
        observed = encode_frames(frame)
        wrong_lrck = list(observed)
        wrong_lrck[32] = PinSample(32, 0, wrong_lrck[32].sd)
        with self.assertRaisesRegex(OracleFailure, "LRCK slot polarity/order"):
            validate_serial_frames(wrong_lrck, frame)
        wrong_pad = list(observed)
        wrong_pad[31] = PinSample(31, 0, 1)
        with self.assertRaisesRegex(OracleFailure, "slot pad leaked"):
            validate_serial_frames(wrong_pad, frame)

    def test_stop_finishes_frame_without_natural_done(self):
        frame = [LogicalFrame(0, 1, -1, True)]
        validate_drain_trace(make_trace(frame, "stopped"), frame, terminal="stopped")
        rows = make_trace(frame, "stopped")
        rows[-1]["done"] = 1
        with self.assertRaisesRegex(OracleFailure, "done must not assert"):
            validate_drain_trace(rows, frame, terminal="stopped")

    def test_underrun_after_nonlast_frame_is_fault_not_done(self):
        frame = [LogicalFrame(0, 0x1234, -0x2345, False)]
        validate_drain_trace(make_trace(frame, "fault"), frame, terminal="fault")

    def test_axi_stall_holds_frame_payload_and_last(self):
        transactions = [
            {"valid": 1, "ready": 0, "frame_data": 0x7FFF8000, "frame_last": 0},
            {"valid": 1, "ready": 0, "frame_data": 0x7FFF8000, "frame_last": 0},
            {"valid": 1, "ready": 1, "frame_data": 0x7FFF8000, "frame_last": 0},
            {"valid": 1, "ready": 1, "frame_data": 0xFFFFFFFF, "frame_last": 1},
            {"valid": 1, "ready": 0, "frame_data": 0x24681357, "frame_last": 0},
            {"valid": 1, "ready": 0, "frame_data": 0x24681357, "frame_last": 0},
        ]
        self.assertEqual(validate_axi_stability(transactions), 3)
        expected = [LogicalFrame(0, -32768, 32767, False), LogicalFrame(1, -1, -1, True)]
        validate_accepted_frames(transactions, expected)
        transactions[-1]["frame_data"] ^= 1
        with self.assertRaisesRegex(OracleFailure, "changed frame_data"):
            validate_axi_stability(transactions)


if __name__ == "__main__":
    unittest.main()
