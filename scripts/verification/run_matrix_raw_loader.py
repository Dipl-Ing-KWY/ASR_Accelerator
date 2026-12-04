"""Compile the real reader and loader; compare their emitted vectors against V06-00."""
from pathlib import Path
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/v06-raw-loader"
FIX = ROOT / "reports/P7-001/20261201-u2-t5-byte-02"
SECOND_CAPTURE = {
    "a.bin": "f87ef71421c27e3f1f4de7e50b48cfaa0729fabf3b7c0e366d7c47f5f63f425f",
    "c.bin": "b8a774e5978f907f85d847d94610453a8b094ebc63320b8a5e0f79e9f2e59412",
}


def prepare_ffn3_bridge(out, a, second):
    compiler = shutil.which("cc") or shutil.which("gcc")
    if not compiler:
        raise RuntimeError("FFN3 HOST replay requires a C11 compiler")
    includes = []
    if os.name == "nt":
        # Only the portable review headers are compiled here. No ioctl or OS
        # emulation takes place. Keep the two Linux ABI declarations local.
        linux = out / "host-include/linux"
        linux.mkdir(parents=True)
        (linux / "types.h").write_text(
            "#include <stdint.h>\ntypedef uint32_t __u32;\ntypedef uint64_t __u64;\n"
        )
        (linux / "ioctl.h").write_text(
            "#define _IOW(type,nr,arg) (0x40000000u | ((unsigned)sizeof(arg)<<16)"
            " | ((unsigned)(type)<<8) | (unsigned)(nr))\n"
        )
        includes = ["-I", str(linux.parent), "-D__USE_MINGW_ANSI_STDIO=1"]
    executable = out / ("host_bridge.exe" if os.name == "nt" else "host_bridge")
    language = "-std=gnu11" if os.name == "nt" else "-std=c11"
    subprocess.run([compiler, language, "-O2", "-Wall", "-Wextra", "-Werror",
                    *includes, ROOT/"tests/dma/board/w0_fixed_smoke/host_bridge.c",
                    "-o", executable], check=True)
    b = out/"p2.bpanel.i8"
    for bad_case in ("50mhz", "identity"):
        rejected = out/bad_case
        rejected.mkdir()
        r = subprocess.run([executable, "prepare", rejected, a, b, bad_case])
        if r.returncode != 1 or (rejected/"descriptor.hex").exists():
            raise RuntimeError(f"HOST guard failed closed incorrectly for {bad_case}")
    subprocess.run([executable, "prepare-second" if second else "prepare", out, a, b], check=True)
    return executable


def retire_ffn3_bridge(executable, out, second):
    terminal, private_c, golden = (out/name for name in
                                    ("terminal.txt", "sim-c.i32le", "p2.c.i32le"))
    bad_ack = out/"bad-ack.txt"
    bad_ack.write_text("1 1 2\n")
    rejected = out/"rejected-c.i32le"
    command = "retire-second" if second else "retire"
    r = subprocess.run([executable, command, terminal, bad_ack, private_c, golden, rejected])
    if r.returncode != 1 or rejected.exists():
        raise RuntimeError("missing ACK/IRQ deassertion did not quarantine private C")
    published = out/"published-c.i32le"
    subprocess.run([executable, command, terminal, out/"ack.txt", private_c, golden, published],
                   check=True)
    actual = np.fromfile(published, "<i4")
    expected = np.fromfile(golden, "<i4")
    if actual.size != 6144 or expected.size != 6144:
        raise ValueError("unexpected published FFN3 length")
    np.testing.assert_array_equal(actual, expected)
    print("HOST/RTL replay: all 6144 published FFN3 INT32 words match; bad ACK published nothing",
          flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sim", choices=("iverilog","verilator","xsim"), default="iverilog")
    parser.add_argument("--private-c", action="store_true")
    parser.add_argument("--fixtures-only", action="store_true")
    parser.add_argument("--ps-boundary", action="store_true",
                        help="connect portable M5 admission and retirement using Verilator DPI")
    parser.add_argument("--mmio", action="store_true", help="drive experimental W0 over AXI-Lite")
    parser.add_argument("--ffn3-host-replay", action="store_true",
                        help="run guarded HOST descriptor/RTL MMIO/retirement replay for FFN3 only")
    parser.add_argument("--ffn3-second-capture", type=Path,
                        help="opt in to the pinned second natural FFN3 capture (generation 2)")
    parser.add_argument("--ffn3-output", type=Path, help="fresh HOST replay path under build/")
    args = parser.parse_args()
    if (args.ffn3_output or args.ffn3_second_capture) and not args.ffn3_host_replay:
        parser.error("FFN3 fixture and output arguments require --ffn3-host-replay")
    if args.ffn3_host_replay:
        if args.ps_boundary or args.fixtures_only:
            parser.error("--ffn3-host-replay requires a separate complete replay")
        args.private_c = args.mmio = True
    if args.mmio and (not args.private_c or args.ps_boundary or args.fixtures_only):
        parser.error("--mmio requires --private-c and a separate run from --ps-boundary")
    if args.ps_boundary and (args.sim != "verilator" or not args.private_c or args.fixtures_only):
        parser.error("--ps-boundary requires --sim verilator --private-c")
    simulator = args.sim
    OUT.mkdir(parents=True, exist_ok=True)
    if args.ffn3_output:
        out = args.ffn3_output.resolve()
        if ROOT/"build" not in out.parents:
            parser.error("--ffn3-output must be inside build/")
        out.mkdir(parents=True)
    else:
        out = Path(tempfile.mkdtemp(prefix="ffn3-", dir=OUT)) if args.ffn3_host_replay else OUT
    print(f"Output directory: {out}", flush=True)
    cases = [(2, 640)] if args.ffn3_host_replay else [(1, 2432), (2, 640)]
    subprocess.run([sys.executable, ROOT/"scripts/benchmark/matrix_job_baseline.py",
                    "--out", out], check=True)
    second = args.ffn3_second_capture is not None
    a_ffn3 = FIX/"p2.a.bin"
    if second:
        capture = args.ffn3_second_capture
        payloads = {name: (capture/name).read_bytes() for name in SECOND_CAPTURE}
        if ((capture/"za.bin").read_bytes() != b"\x02" or
                any(hashlib.sha256(data).hexdigest() != SECOND_CAPTURE[name]
                    for name, data in payloads.items())):
            raise ValueError("pinned second FFN3 capture mismatch")
        a_ffn3 = out/"p2.a.bin"
        a_ffn3.write_bytes(payloads["a.bin"])
        (out/"p2.c.i32le").write_bytes(payloads["c.bin"])
    for i, _ in cases:
        np.savetxt(out/f'p{i}.c.hex', np.fromfile(out/f'p{i}.c.i32le','<u4'), fmt='%08x')
        for name, source in [('a', a_ffn3 if i == 2 else FIX/f'p{i}.a.bin'),
                             ('b', out/f'p{i}.bpanel.i8')]:
            np.savetxt(out/f'p{i}.{name}.hex', np.fromfile(source, '<u8'), fmt='%016x')
    if args.fixtures_only:
        return
    flags = []
    files = ["pl/rtl/integration/matrix_w0_projection_input.sv","pl/rtl/compute/systolic_array.sv","pl/rtl/compute/compute_engine_top.sv","pl/rtl/dataflow/m7_a_panel_cache.sv", "pl/rtl/dataflow/matrix_raw_loader.sv",
             "pl/rtl/control/matrix_w0_panel_read.sv", "pl/tb/dataflow/tb_matrix_raw_loader.sv"]
    if args.private_c:
        flags = ["-DMATRIX_PRIVATE_C", "-I"+str(ROOT/"pl/tb/dataflow")]
        files.append("pl/rtl/integration/matrix_w0_projection.sv")
        files.append("pl/rtl/dataflow/matrix_private_c_writer.sv")
    if args.ps_boundary:
        flags.append("-DMATRIX_PS_BOUNDARY")
        files.append("tests/ps_only/runtime/custom_op/matrix_rtl_owner.cc")
    if args.mmio:
        flags.append("-DMATRIX_MMIO")
        files.extend(["pl/rtl/integration/matrix_w0_mmio.sv","pl/rtl/control/axil_frontend.sv"])
    if args.ffn3_host_replay:
        flags.append("-DMATRIX_FFN3_HOST_REPLAY")
        bridge = prepare_ffn3_bridge(out, a_ffn3, second)
    sources = [ROOT/f for f in files]
    if simulator == "verilator":
        subprocess.run(["verilator","--binary","--timing","-Wno-fatal","-j","4",
                        "--top-module","tb_matrix_raw_loader","--Mdir",out/"obj",
                        *flags,*sources],check=True)
        command = [out/"obj/Vtb_matrix_raw_loader"]
    elif simulator == "xsim":
        xvflags = []
        for flag in flags:
            xvflags.extend(("--define" if flag.startswith("-D") else "--include", flag[2:]))
        xvlog, xelab, xsim = (shutil.which(tool) for tool in ("xvlog", "xelab", "xsim"))
        if not (xvlog and xelab and xsim):
            raise RuntimeError("XSim requires xvlog, xelab and xsim on PATH")
        subprocess.run([xvlog, "--sv", *xvflags, *sources], cwd=out, check=True)
        subprocess.run([xelab, "--mt", "2", "--timescale", "1ns/1ps",
                        "--override_timeunit", "--override_timeprecision",
                        "tb_matrix_raw_loader", "-s", "ffn3_replay"],
                       cwd=out, check=True)
        command = [xsim, "ffn3_replay", "--runall", "--onerror", "quit"]
    else:
        subprocess.run(["iverilog","-g2012","-s","tb_matrix_raw_loader","-o",out/"sim",
                        *flags,*sources],check=True)
        command = ["vvp","sim"]
    subprocess.run(command,cwd=out,check=True,timeout=180 if args.ffn3_host_replay else None)
    with (out/'vectors.txt').open() as trace:
        for node,k in cases:
            za=2 if second else int((FIX/f'p{node}.za.txt').read_text())
            golden=np.fromfile(out/f'p{node}.c.i32le','<i4').reshape(32,192)
            generation = (2 if second else 1) if args.ffn3_host_replay else node
            for j in range(12):
                for m in range(2):
                    a=np.empty((k,16),'i8')
                    b=np.empty_like(a)
                    for q in range(k):
                        g,p,t,s,x,y=next(trace).split()
                        if tuple(map(int,(g,p,t,s)))!=(generation,j,m,q):
                            raise ValueError("vector identity/order")
                        a[q]=np.frombuffer(bytes.fromhex(x)[::-1],'u1')
                        b[q]=np.frombuffer(bytes.fromhex(y)[::-1],'i1')
                    np.testing.assert_array_equal((a-za).T @ b,golden[m*16:m*16+16,j*16:j*16+16])
            print(f"node={node} 6144 INT32 matched independent golden",flush=True)
        if trace.readline():
            raise ValueError("extra vector")
    if args.ffn3_host_replay:
        retire_ffn3_bridge(bridge, out, second)


if __name__=="__main__":
    main()
