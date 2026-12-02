"""Offline inventory and connectivity checks for the isolated Navigator W0 route entry."""
import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
BD = ROOT / "reports/P9-T04/20261128-navigator-playback/hardware/validated_audio_mic_bd.tcl"
XCI_SHA = "6737f63d335455875062b01c5d5f47ebb4e955fb55204311dad88ae7120589ce"


def require(value, reason):
    if not value:
        raise ValueError(reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xci", type=Path)
    xci = parser.parse_args().xci
    if xci:
        require(hashlib.sha256(xci.read_bytes()).hexdigest() == XCI_SHA, "unrecognized XCI")
    # The Vivado-exported archive has CRLF; Git checkouts can normalize it.
    raw = BD.read_text().replace("\n", "\r\n").encode()
    require(hashlib.sha256(raw).hexdigest() ==
            "7e339e7a5192fae20746e5738a2ebc4780c336a6b605d9635fd9e678be6d5c88", "archived BD changed")
    bd = re.sub(r"\\\n\s*", " ", BD.read_text())
    for a, b in [("joint_irq", "accel_irq/In2"), ("accel_irq/dout", "ps7/IRQ_F2P"),
                 ("audio_dma/s2mm_introut", "accel_irq/In3"), ("tx_dma/mm2s_introut", "accel_irq/In4"),
                 ("ps7/M_AXI_GP0", "control_axi/S00_AXI"), ("data_axi/M00_AXI", "ps7/S_AXI_HP0"),
                 ("audio_data_axi/M00_AXI", "ps7/S_AXI_HP1"), ("ps7/FCLK_CLK0", "joint_clk"),
                 ("accel_reset/peripheral_reset", "joint_rst")]:
        require(any("connect_bd_" in line and f" {a}]" in line and f" {b}]" in line
                    for line in bd.splitlines()), f"archive lacks {a} -> {b}")
    contract = json.loads((ROOT / "configs/model_preparation/matrix_job_v1_candidate.json").read_text())
    require(contract["deployable"] is False and contract["bd"] ==
            {"base":"0x43c40000","size":"0x00010000","gic_spi":31,"exclusive_profile":True},
            "W0 platform contract changed")
    dt = (ROOT / "ps/driver/dts/navigator-u3-btt17-test.dtso.in").read_text()
    require("interrupts = <0 31 4>;" in dt.split("u3_m6@43c00000")[1], "legacy IRQ mapping")
    script = (ROOT / "scripts/build/build_navigator_w0.tcl").read_text()
    files = script.split("foreach src {")[1].split("}")[0].split()
    for name in files:
        require((ROOT / "pl/rtl" / name).is_file(), f"missing RTL {name}")
    print(f"HOST: pinned BD, GP0, IRQ[2]/SPI31, HP0, HP1 audio, FCLK0, reset, {len(files)} RTL sources")
    print("XCI SHA-256 verified" if xci else "XCI is checked when supplied to route")


if __name__ == "__main__":
    main()
