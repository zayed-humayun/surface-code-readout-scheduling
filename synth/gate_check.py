"""Simulate post-synthesis iCE40 netlists against the reference model.

Runs tb/tb_fb.sv (with GATE defined) on the netlist that synth/synth.py wrote
for a set of fb_top variants, using Yosys's iCE40 cell models in Icarus
Verilog, and compares every pulse trigger and the deadline monitor's verdict
with model/fbmodel.py. Run synth/synth.py first.
"""
from __future__ import annotations

import pathlib
import random
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model"))
import verify  # noqa: E402
from fbmodel import Engine  # noqa: E402

BUILD = ROOT / "build" / "synth"
# Yosys's data directory sits next to its binary: <prefix>/bin/yosys, <prefix>/share/yosys
YOSYS = pathlib.Path(shutil.which("yosys")).resolve()
CELLS = YOSYS.parent.parent / "share" / "yosys" / "ice40" / "cells_sim.v"
CONFIGS = [(8, 1, "prog"), (8, 2, "index"), (8, 1, "edf"), (8, 3, "edf"),
           (24, 2, "prog"), (24, 1, "edf"), (48, 1, "prog"), (48, 2, "edf")]


def main() -> int:
    rng = random.Random(7)
    for n, u, mode in CONFIGS:
        eng = Engine(n_units=u, f1=verify.F1, f0=verify.F0, pulse=verify.PULSE)
        rows = verify.expand(verify.tests_for(n, mode, rng), eng, rng)
        if n > 8:
            rows = rows[:300]
        tag = f"fb_top_n{n}_u{u}_{mode}"
        out = BUILD / tag
        vec, log, exe = out / "gate_vec.txt", out / "gate_log.txt", out / "gate.vvp"
        with vec.open("w") as f:
            f.write(f"{len(rows)}\n")
            for order, bits, limits in rows:
                if mode != "prog":
                    limits = [limits[a] for a in order]
                f.write(" ".join(map(str, order + bits + limits)) + "\n")
        # the netlist was built with T_W = 8 (fb_top's default)
        params = dict(N_ANC=n, N_UNITS=u, T_W=8)
        subprocess.run(["iverilog", "-g2012", "-DGATE", "-s", "tb_fb", "-o", str(exe),
                        *[f"-Ptb_fb.{k}={v}" for k, v in params.items()],
                        str(out / "ice40_netlist.v"), CELLS, str(ROOT / "tb" / "tb_fb.sv")],
                       check=True, capture_output=True, text=True)
        subprocess.run(["vvp", "-n", str(exe), f"+vec={vec}", f"+log={log}"],
                       check=True, capture_output=True, text=True)
        want = [l for l in verify.normalise(verify.expected(rows, eng, slot_tags=(mode != "prog")))
                if not l.startswith("D")]
        got = verify.normalise(log.read_text().splitlines())
        if got != want:
            print(f"MISMATCH netlist {tag}")
            return 1
        print(f"netlist {tag}: {len(rows)} rounds match")
    return 0


if __name__ == "__main__":
    sys.exit(main())
