"""Build the AXI-Lite driver from the existing T5 fixtures and U3 scenario."""
import sys
from pathlib import Path

src, scenario, out = map(Path, sys.argv[1:])
driver = src.read_text(encoding="utf-8").split("    task automatic start_work(")[0]
driver = driver.replace("module tb_t5_projection_m6;", "module tb_u3_group;")
driver = driver.replace(
    "navigator_projection_core #(.T5_PANEL_CACHE(1'b1))", "navigator_u3_group_trial"
)
common_begin = driver.index("    always @(posedge clk_compute) begin")
common_end = driver.index("    task automatic write_reg")
driver = driver[:common_begin] + "    always @(posedge clk_compute) active_cycle <= active_cycle + 1;\n\n" + driver[common_end:]
out.write_text(driver + scenario.read_text(encoding="utf-8"), encoding="utf-8")
