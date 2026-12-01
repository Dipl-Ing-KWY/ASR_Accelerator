"""Build the AXI-Lite driver from the existing T5 fixtures and U3 scenario."""
import sys
from pathlib import Path

src, scenario, out = map(Path, sys.argv[1:])
driver = src.read_text(encoding="utf-8").split("    task automatic start_work(")[0]
driver = driver.replace("module tb_t5_projection_m6;", "module tb_u3_group;")
driver = driver.replace(
    ".T5_PANEL_CACHE(1'b1)", ".T5_PANEL_CACHE(1'b1), .FIXED_GROUP(1'b1)"
)
out.write_text(driver + scenario.read_text(encoding="utf-8"), encoding="utf-8")
