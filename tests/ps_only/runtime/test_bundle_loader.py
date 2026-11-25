"""Independent contract tests for the P5-002 offline startup loader.

Run directly with: python tests/ps_only/runtime/test_bundle_loader.py
The package below is synthetic; its expected inventory and v1 values are
defined here from M4_P5_002_OFFLINE_STARTUP.md rather than loader internals.
"""
import hashlib
import json
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


REPO = Path(__file__).resolve().parents[3]
LOADER_PATH = REPO / "ps" / "app" / "runtime" / "bundle_loader.py"
sys.path.insert(0, str(LOADER_PATH.parent))
import bundle_loader  # noqa: E402


FILES = (
    "models/original.onnx",
    "models/fixed.onnx",
    "models/tokens.txt",
    "reference/manifest.json",
    "reference/projection_config.json",
    "reference/out/schedule.json",
    "reference/ffn3/schedule.json",
    "reference/hal_projection_tables.inc",
    "reference/host_projection_codec.inc",
    "reference/fixed_projection_op_shapes.inc",
    "runtime/asr-sherpa-file.exe",
    "runtime/onnxruntime.dll",
    "runtime/onnxruntime_providers_shared.dll",
)
FEATURE = {
    "sample_rate_hz": 16000,
    "feature_dim": 80,
    "sample_format": "f32le",
    "fbank_owner": "sherpa",
}
RUNTIME = {
    "ort_version": "1.24.4",
    "ort_api_version": 24,
    "sherpa_version": "1.12.40",
    "sherpa_commit": "d795ccd164bd2360ffda6c3431b1316e2c898be2",
    "compiler": "clang",
    "compiler_version": "22.1.8",
    "custom_domain": "asr.test.hal",
    "custom_version": 1,
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


class BundleFixture:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.payloads = {}
        for name in FILES:
            data = ("fixture:" + name + "\n").encode("ascii")
            self.payloads[name] = data
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.manifest = {
            "schema_version": 1,
            "kind": "asr_ps_offline",
            "deployable": False,
            "target": "windows-x64",
            "feature": dict(FEATURE),
            "runtime": dict(RUNTIME),
            "files": {
                name: {"bytes": len(self.payloads[name]), "sha256": digest(self.payloads[name])}
                for name in FILES
            },
        }
        self.write_manifest()

    def write_manifest(self, raw=None):
        raw = raw if raw is not None else json.dumps(
            self.manifest, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        (self.root / "manifest.json").write_bytes(raw)
        self.anchor = digest(raw)

    def rewrite(self, name, data):
        data = data if isinstance(data, bytes) else data.encode("utf-8")
        self.payloads[name] = data
        (self.root / name).write_bytes(data)
        entry = self.manifest["files"][name]
        entry["bytes"] = len(data)
        entry["sha256"] = digest(data)
        self.write_manifest()


class BundleLoaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="asr 离线 bundle ")
        self.addCleanup(self.temp.cleanup)
        self.bundle = BundleFixture(Path(self.temp.name) / "包 with spaces")

    def load(self, mode, root=None, anchor=None):
        return bundle_loader.load_bundle(
            self.bundle.root if root is None else root,
            self.bundle.anchor if anchor is None else anchor,
            mode,
        )

    def test_cpu_only_selects_original_graph_and_absolute_paths(self):
        config = self.load("CPU_ONLY")
        self.assertEqual(config.mode, "CPU_ONLY")
        self.assertEqual(Path(config.model), (self.bundle.root / "models/original.onnx").resolve())
        self.assertEqual(Path(config.tokens), (self.bundle.root / "models/tokens.txt").resolve())
        self.assertEqual(Path(config.executable), (self.bundle.root / "runtime/asr-sherpa-file.exe").resolve())
        self.assertEqual(Path(config.runtime_dir), (self.bundle.root / "runtime").resolve())

    def test_offline_fixed_selects_derived_graph(self):
        config = self.load("OFFLINE_FIXED")
        self.assertEqual(config.mode, "OFFLINE_FIXED")
        self.assertEqual(Path(config.model), (self.bundle.root / "models/fixed.onnx").resolve())

    def test_alternate_bundle_root_is_used(self):
        alternate = Path(self.temp.name) / "alternate" / "深い path"
        other = BundleFixture(alternate)
        config = self.load("CPU_ONLY", root=other.root, anchor=other.anchor)
        self.assertEqual(Path(config.model), (alternate / "models/original.onnx").resolve())

    def test_rejects_unsupported_modes_before_touching_bundle(self):
        for mode in ("", "HYBRID", "CUSTOM_REF", "hybrid", "UNKNOWN"):
            with self.subTest(mode=mode):
                with self.assertRaises(bundle_loader.BundleError):
                    self.load(mode, root=Path(self.temp.name) / "does-not-exist")

    def test_rejects_bad_external_digest_syntax_or_value(self):
        for anchor in ("A" * 64, "0" * 63, "g" * 64, ""):
            with self.subTest(anchor=anchor):
                with self.assertRaises(bundle_loader.BundleError):
                    self.load("CPU_ONLY", anchor=anchor)

    def test_rejects_manifest_digest_mismatch(self):
        with self.assertRaises(bundle_loader.BundleError):
            self.load("CPU_ONLY", anchor="0" * 64)

    def test_rejects_duplicate_manifest_keys(self):
        raw = b'{"schema_version":1,"schema_version":1}'
        self.bundle.write_manifest(raw)
        with self.assertRaises(bundle_loader.BundleError):
            self.load("CPU_ONLY")

    def test_rejects_integer_exceeding_python_json_limit_as_bundle_error(self):
        raw = json.dumps(self.bundle.manifest, sort_keys=True, separators=(",", ":")).encode("ascii")
        raw = raw.replace(b'"schema_version":1', b'"schema_version":' + b"9" * 4301)
        self.bundle.write_manifest(raw)
        with self.assertRaises(bundle_loader.BundleError):
            self.load("CPU_ONLY")

    def test_rejects_deep_json_as_bundle_error(self):
        raw = json.dumps(self.bundle.manifest, sort_keys=True, separators=(",", ":")).encode("ascii")
        nested = b"[" * 1100 + b"0" + b"]" * 1100
        raw = raw[:-1] + b',"extra":' + nested + b"}"
        self.bundle.write_manifest(raw)
        with self.assertRaises(bundle_loader.BundleError):
            self.load("CPU_ONLY")

    def test_rejects_manifest_extra_missing_and_wrong_semantic_values(self):
        mutations = (
            lambda m: m.update(extra=1),
            lambda m: m.pop("target"),
            lambda m: m.update(schema_version=True),
            lambda m: m.update(kind="other"),
            lambda m: m.update(deployable=True),
            lambda m: m.update(target="linux-armhf"),
            lambda m: m["feature"].update(sample_rate_hz=16001),
            lambda m: m["feature"].update(feature_dim="80"),
            lambda m: m["runtime"].update(ort_api_version=23),
            lambda m: m["runtime"].update(sherpa_version="TBD"),
            lambda m: m["runtime"].update(custom_domain="wrong.domain"),
            lambda m: m["files"].pop(FILES[0]),
            lambda m: m["files"].update({"extra.dll": {"bytes": 1, "sha256": "0" * 64}}),
            lambda m: m["files"][FILES[0]].update(bytes=0),
            lambda m: m["files"][FILES[0]].update(sha256="A" * 64),
        )
        for change in mutations:
            with self.subTest(change=change):
                self.bundle = BundleFixture(Path(self.temp.name) / "fresh")
                change(self.bundle.manifest)
                self.bundle.write_manifest()
                with self.assertRaises(bundle_loader.BundleError):
                    self.load("CPU_ONLY")

    def test_rejects_same_size_corruption_of_every_inventory_file(self):
        for name in FILES:
            with self.subTest(name=name):
                self.bundle = BundleFixture(Path(self.temp.name) / ("fresh-" + str(FILES.index(name))))
                data = self.bundle.payloads[name]
                self.assertGreater(len(data), 0)
                changed = bytes([data[0] ^ 1]) + data[1:]
                (self.bundle.root / name).write_bytes(changed)
                with self.assertRaises(bundle_loader.BundleError):
                    self.load("CPU_ONLY")

    def test_rejects_wrong_size_and_noncanonical_file_records_even_with_new_anchor(self):
        self.bundle.manifest["files"]["models/original.onnx"]["bytes"] += 1
        self.bundle.write_manifest()
        with self.assertRaises(bundle_loader.BundleError):
            self.load("CPU_ONLY")

    def test_rejects_extra_dll(self):
        (self.bundle.root / "runtime/extra.dll").write_bytes(b"unexpected")
        with self.assertRaises(bundle_loader.BundleError):
            self.load("CPU_ONLY")

    def test_rejects_symlinked_inventory_file_when_host_allows_symlinks(self):
        target = self.bundle.root / "models/original.onnx"
        moved = Path(self.temp.name) / "outside-bundle-model.onnx"
        moved.write_bytes(target.read_bytes())
        target.unlink()
        try:
            target.symlink_to(moved)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("host does not permit symlink creation: " + str(exc))
        with self.assertRaisesRegex(bundle_loader.BundleError, "reparse point"):
            self.load("CPU_ONLY")

    def test_cli_success_uses_fixed_absolute_command_and_minimal_windows_environment(self):
        if sys.platform != "win32":
            self.skipTest("Windows system-directory contract requires Windows")

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        def win_directory(function):
            function.argtypes = (wintypes.LPWSTR, wintypes.UINT)
            function.restype = wintypes.UINT
            buf = ctypes.create_unicode_buffer(32768)
            length = function(buf, len(buf))
            if not 0 < length < len(buf):
                self.skipTest("Windows API cannot report its system directory")
            return buf.value

        windows_root = win_directory(kernel32.GetSystemWindowsDirectoryW)
        system32 = win_directory(kernel32.GetSystemDirectoryW)
        wave = Path(self.temp.name) / "input with spaces.f32le"
        wave.write_bytes(b"\0\0\0\0")
        with mock.patch.dict(bundle_loader.os.environ, {
            "SystemRoot": r"Z:\wrong",
            "WINDIR": r"Y:\wrong",
            "PATH": r"C:\inherited\path",
        }), mock.patch.object(
            bundle_loader.subprocess, "run", return_value=subprocess.CompletedProcess([], 7)
        ) as run:
            rc = bundle_loader.main([
                "--bundle", str(self.bundle.root),
                "--manifest-sha256", self.bundle.anchor,
                "--mode", "OFFLINE_FIXED",
                "--wave", str(wave),
            ])
        self.assertEqual(rc, 7)
        expected_exe = str((self.bundle.root / "runtime/asr-sherpa-file.exe").resolve())
        expected_model = str((self.bundle.root / "models/fixed.onnx").resolve())
        expected_tokens = str((self.bundle.root / "models/tokens.txt").resolve())
        expected_wave = str(wave.resolve())
        run.assert_called_once()
        args, kwargs = run.call_args
        self.assertEqual(args[0], [expected_exe, "OFFLINE_FIXED", expected_model, expected_tokens, expected_wave])
        self.assertEqual(kwargs["executable"], expected_exe)
        self.assertEqual(kwargs["cwd"], str((self.bundle.root / "runtime").resolve()))
        self.assertIs(kwargs["shell"], False)
        self.assertEqual(kwargs["env"]["SystemRoot"], windows_root)
        self.assertEqual(kwargs["env"]["WINDIR"], windows_root)
        self.assertEqual(kwargs["env"]["PATH"], os.pathsep.join((
            str((self.bundle.root / "runtime").resolve()), system32
        )))
        self.assertNotIn("C:\\inherited\\path", kwargs["env"]["PATH"])

    def test_cli_malformed_bundle_never_starts_child_process(self):
        # Mock only the process boundary; validation still sees malformed bytes.
        self.bundle.rewrite("models/tokens.txt", b"mutated")
        (self.bundle.root / "models/tokens.txt").write_bytes(b"corrupt")
        with mock.patch.object(bundle_loader.subprocess, "run") as run:
            rc = bundle_loader.main([
                "--bundle", str(self.bundle.root),
                "--manifest-sha256", self.bundle.anchor,
                "--mode", "CPU_ONLY",
                "--wave", str(Path(self.temp.name) / "input.f32le"),
            ])
        self.assertNotEqual(rc, 0)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
