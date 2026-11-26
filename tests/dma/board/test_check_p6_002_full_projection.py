"""Local fixtures for the P6-002 full-projection log oracle."""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

CHECKER_PATH = Path(__file__).with_name("check_p6_002_full_projection.py")
SPEC = importlib.util.spec_from_file_location("p6_002_checker", CHECKER_PATH)
checker = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(checker)


def fixture_log(projection: str, *, mutate=None) -> str:
    config = checker.PROJECTIONS[projection]
    expected = checker.load_reference(checker.BUNDLE, projection)
    run = f"fixture_{projection}_0001"
    prefix = checker.PREFIX
    lines = []
    for index in range(96):
        lines.append(
            f"{prefix} {run} WORK projection={projection} index={index} block={config['block']} "
            f"shape=1 work_id={index} in={config['input_bytes']} out=256 tx=1 rx=1 m6=1 "
            "golden=1 guards=1 aggregate=1 pass=1"
        )
    digest = expected["aggregate_sha256"]
    if mutate == "wrong_hash":
        digest = "0" * 64
    lines.append(
        f"{prefix} {run} AGGREGATE projection={projection} works=96 bytes=24576 "
        f"sha256={digest} golden_sha256={expected['aggregate_sha256']} golden=1 pass=1"
    )
    if mutate != "missing_stop":
        lines.append(
            f"{prefix} {run} FINAL_STOP projection={projection} works=96 mm2s_halted=1 "
            "s2mm_halted=1 callbacks_drained=1 irq_drained=1 m6_reset=1 buffers_freed=1 "
            "channels_released=1 firmware_released=1 pass=1"
        )
    lines.append(f"{prefix} {run} PASS")
    if mutate == "missing_work":
        del lines[5]
    elif mutate == "duplicate_work":
        lines.insert(6, lines[5])
    elif mutate == "wrong_order":
        lines[0], lines[1] = lines[1], lines[0]
    elif mutate == "wrong_aggregate_golden":
        lines[-3] = lines[-3].replace(f"golden_sha256={expected['aggregate_sha256']}", f"golden_sha256={'0' * 64}")
    return "\n".join(lines) + "\n"


class FullProjectionCheckerTests(unittest.TestCase):
    def check(self, projection: str, text: str) -> None:
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / f"{projection}.log"
            log.write_text(text, encoding="utf-8")
            checker.verify_log(log, projection, checker.BUNDLE)

    def test_accepts_both_canonical_projection_logs(self) -> None:
        for projection in checker.PROJECTIONS:
            with self.subTest(projection=projection):
                self.check(projection, fixture_log(projection))

    def test_rejects_missing_duplicate_and_reordered_work(self) -> None:
        for mutation in ("missing_work", "duplicate_work", "wrong_order"):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.check("out", fixture_log("out", mutate=mutation))

    def test_rejects_wrong_hash_and_missing_safe_stop(self) -> None:
        for mutation in ("wrong_hash", "wrong_aggregate_golden", "missing_stop"):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.check("ffn3", fixture_log("ffn3", mutate=mutation))


if __name__ == "__main__":
    unittest.main()
