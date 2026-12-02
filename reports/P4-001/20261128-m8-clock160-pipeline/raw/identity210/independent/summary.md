# W4 identity210 verification

Task: `20261128-m8-clock210-identity-verify`  
Status: **PASS**  
Frozen RTL input: `reports/P4-001/20261128-m8-clock160-pipeline/raw/identity210/inputs.json`; copied hashes match the manifest and are listed in [snapshot_hashes.json](snapshot_hashes.json). Source HEAD and Icarus version are recorded beside it.

| Check | Result | Complete simulator output |
|---|---|---|
| Independent mode2 / D=3 changing-weight Golden | PASS | `run-mode2_d3.log` |
| W4 descriptor prefetch fixture | PASS | `run-tile-prefetch.log` |
| Bad tag, all slice/q bits matching | PASS: fault and flush on the ready handshake edge; reset recovery computes `-18` | `run-identity-fields.log` |
| Bad slice, all tag/q bits matching | PASS: fault and flush on the ready handshake edge; reset recovery computes `-18` | `run-identity-fields.log` |
| Bad q upper bits (`16'h0100`), low count bits matching and all tag/slice bits matching | PASS: fault and flush on the ready handshake edge; reset recovery computes `-18` | `run-identity-fields.log` |

The negative cases explicitly checked `mac_ready=1` before each bad transfer, then after the same edge required sticky fault, quiescence, zero accepted/committed counts, and masked request/MAC/result/response handshakes. The valid recovery result uses independent scalar arithmetic `(10-1)×(-2)=-18` and is checked at D=3.

All three compile and three simulation commands exited 0. Exact compile commands and exit records are under `evidence/compile/`; complete simulator output is in `run-*.log`. No production files were changed. No Vivado or synthesis run was started.
