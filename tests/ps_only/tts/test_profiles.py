import json
import tempfile
import unittest
from pathlib import Path

from verify_profiles import ProfileFailure, verify_profile
from run_cli_acceptance import altered_profile_cases, make_cases


REPO = Path(__file__).resolve().parents[3]
SOURCE_LOCK = REPO / "model/metadata/tts/candidate_sources.json"
PROFILE_ROOT = REPO / "build/host/tts_profiles"


class IndependentProfileTests(unittest.TestCase):
    def test_cli_suite_contains_required_positive_and_late_oov_inputs(self):
        cases = {row["id"]: row for row in make_cases()}
        self.assertEqual(cases["negative-symbol-oov"]["raw"], "你好#$|世界".encode("utf-8"))
        self.assertEqual(
            cases["negative-late-unsupported-marker"]["raw"], "你好。#$|世界".encode("utf-8")
        )
        late_text = cases["negative-late-oov-after-valid-segment"]["raw"].decode("utf-8")
        self.assertEqual(len(late_text), 43)
        self.assertEqual(late_text[-1], "\U0010ffff")
        for candidate in ("aishell3-low", "huayan-x-low"):
            lexicon = (PROFILE_ROOT / candidate / "lexicon.txt").read_text(encoding="utf-8")
            self.assertNotIn("\U0010ffff", lexicon)
        self.assertTrue(cases["positive-numeric-date"]["success"])
        self.assertTrue(cases["positive-typical"]["success"])

    def test_cli_mutated_profiles_cover_asset_threads_and_speaker(self):
        profile = PROFILE_ROOT / "aishell3-low/profile.json"
        cases = altered_profile_cases(profile)
        self.assertEqual(
            [case["id"] for case in cases],
            ["negative-wrong-asset-hash", "negative-fractional-threads", "negative-fractional-speaker"],
        )

    def test_both_candidate_profiles_bind_required_assets(self):
        for candidate in ("aishell3-low", "huayan-x-low"):
            with self.subTest(candidate=candidate):
                result = verify_profile(
                    PROFILE_ROOT / candidate / "profile.json", SOURCE_LOCK, candidate
                )
                self.assertEqual(result["status"], "PASS")
                self.assertFalse(result["deployable"])
                self.assertEqual(len(result["assets"]), 6)

    def test_modified_profile_hash_is_rejected(self):
        original = PROFILE_ROOT / "aishell3-low/profile.json"
        data = json.loads(original.read_text(encoding="utf-8"))
        data["files"]["model"]["sha256"] = "0" * 64
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".json", dir=original.parent, delete=False
        ) as temporary:
            temporary.write(json.dumps(data))
            path = Path(temporary.name)
        try:
            with self.assertRaisesRegex(ProfileFailure, "profile/source manifest hash mismatch"):
                verify_profile(path, SOURCE_LOCK, "aishell3-low")
        finally:
            path.unlink()

    def test_deployable_guess_is_rejected(self):
        original = PROFILE_ROOT / "huayan-x-low/profile.json"
        data = json.loads(original.read_text(encoding="utf-8"))
        data["deployable"] = True
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".json", dir=original.parent, delete=False
        ) as temporary:
            temporary.write(json.dumps(data))
            path = Path(temporary.name)
        try:
            with self.assertRaisesRegex(ProfileFailure, "must remain deployable=false"):
                verify_profile(path, SOURCE_LOCK, "huayan-x-low")
        finally:
            path.unlink()

    def test_wrong_runtime_version_is_rejected(self):
        original = PROFILE_ROOT / "aishell3-low/profile.json"
        data = json.loads(original.read_text(encoding="utf-8"))
        data["ort_version"] = "0.0.0"
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".json", dir=original.parent, delete=False
        ) as temporary:
            temporary.write(json.dumps(data))
            path = Path(temporary.name)
        try:
            with self.assertRaisesRegex(ProfileFailure, "runtime version"):
                verify_profile(path, SOURCE_LOCK, "aishell3-low")
        finally:
            path.unlink()

    def test_missing_required_asset_is_rejected(self):
        original = PROFILE_ROOT / "huayan-x-low/profile.json"
        data = json.loads(original.read_text(encoding="utf-8"))
        data["files"]["model"]["path"] = "missing-model.onnx"
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".json", dir=original.parent, delete=False
        ) as temporary:
            temporary.write(json.dumps(data))
            path = Path(temporary.name)
        try:
            with self.assertRaisesRegex(ProfileFailure, "required asset missing"):
                verify_profile(path, SOURCE_LOCK, "huayan-x-low")
        finally:
            path.unlink()


if __name__ == "__main__":
    unittest.main()
