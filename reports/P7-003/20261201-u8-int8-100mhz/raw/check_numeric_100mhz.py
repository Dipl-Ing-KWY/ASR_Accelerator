"""Use the existing T5 parity oracle for the 100 MHz numeric repeats."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile

repo = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(repo / "tests" / "dma" / "board"))
from check_t5_navigator_board_pair import load_reference, verify_run
from check_t5_streaming_pair import require

root, bundle = map(Path, sys.argv[1:3])
images = {
    "t5": "64e28eedb0e558ae66a6d48c5a9778e83fdabec1742011e46df351415519988e",
    "u6": "74126319fba7258f8141349eb5c42ac1769b2ad73eb9e81d0be4f42fde83de08",
}
manifest = sha256((bundle / "manifest.json").read_bytes()).hexdigest()
require(manifest == "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde",
        "golden bundle identity")
require((root / "restore.result").read_text().strip() == "RESTORED_T5_50MHZ_IDLE",
        "board restoration")
for phase, expected in (("t5", 100000000), ("u6", 100000000), ("restored", 50000000)):
    clock = (root / f"fclk-{phase}.txt").read_text()
    rate = int(re.search(r"actual_hz=(\d+)", clock)[1])
    require(abs(rate - expected) <= 10 and "gate=0x00000000" in clock, f"{phase}: clock")
reports = {}
pattern = re.compile(r"^((?:ASR_P6_002_FULL_REPLAY(?:_TRACE)?) )([^ ]+)( )", re.MULTILINE)
for profile, image in images.items():
    require((root / f"{profile}.image.sha256").read_text().split()[0] == image,
            f"{profile}: board FPGA image file SHA mismatch")
    reports[profile] = {}
    for point in ("out", "ffn3"):
        expected_tag = f"u6clock_{profile}_{point}"
        actual = root / f"{profile}.{point}"
        with tempfile.TemporaryDirectory() as work:
            scratch = Path(work)
            for name in ("full.log", "terminal.log"):
                def change_tag(match):
                    require(match[2] == expected_tag, f"{actual.name}: mixed run ID")
                    return match[1] + f"T5_panel_{point}" + match[3]
                source = (actual / name).read_text(encoding="utf-8")
                (scratch / name).write_text(pattern.sub(change_tag, source),
                                            encoding="utf-8")
            reports[profile][point] = verify_run(scratch, f"panel-{point}",
                                                 load_reference(bundle, point),
                                                 actual_package_mode=True)
print(json.dumps({"reference_manifest_sha256": manifest, "full_replay": reports}, indent=2))
