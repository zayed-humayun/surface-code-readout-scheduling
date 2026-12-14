"""Synthesize every variant and record its FPGA cost.

Variants: code distance d = 3, 5, 7 (8, 24, 48 ancillas) x 1-4 feedback units
x order implementation (programmable table, fixed EDF order, fixed index
order) x top (fb_engine alone, fb_top = engine + deadline monitor).

  iCE40 HX8K (ct256 package): Yosys synth_ice40, then nextpnr-ice40 place and
      route with three seeds. Logic cells (ICESTORM_LC, one 4-input LUT plus
      one flip-flop) come from the packer; Fmax is the median over the seeds.
  Xilinx UltraScale+: Yosys synth_xilinx -family xcup, LUT and flip-flop
      counts only (no open-source place and route exists for this family).
      lut_equiv counts each distributed-RAM primitive as the LUTs it occupies;
      I/O buffers and the reset inverters Yosys inserts are not counted.

Writes results/synth_ice40.csv and results/synth_xcup.csv.
"""
from __future__ import annotations

import csv
import json
import multiprocessing
import pathlib
import re
import statistics
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model"))
from fbmodel import edf_order, index_order  # noqa: E402
from schedule import first_use_offsets  # noqa: E402

BUILD = ROOT / "build" / "synth"
RESULTS = ROOT / "results"
RTL = ["fb_unit.sv", "fb_engine.sv", "deadline_monitor.sv", "fb_top.sv"]
DIST = {8: 3, 24: 5, 48: 7}
SEEDS = (1, 2, 3)
# LUTs occupied by each Xilinx distributed-RAM primitive
LUTRAM_SIZE = {"RAM32X1S": 1, "RAM64X1S": 1, "RAM32X1D": 2, "RAM64X1D": 2, "RAM32M": 4, "RAM64M": 4,
               "RAM128X1S": 2, "RAM128X1D": 4, "RAM256X1S": 4, "RAM32M16": 8, "RAM64M8": 8}
TARGET_MHZ = 150


def id_width(n: int) -> int:
    return max(1, (n - 1).bit_length())


def fixed_order(n: int, mode: str) -> list[int]:
    return edf_order(first_use_offsets(DIST[n])) if mode == "edf" else index_order(n)


def pack(order: list[int]) -> str:
    w = id_width(len(order))
    return f"{len(order) * w}'h{sum(a << (k * w) for k, a in enumerate(order)):x}"


def chparam(top: str, n: int, u: int, mode: str) -> str:
    sets = f"-set N_ANC {n} -set N_UNITS {u} -set PROGRAMMABLE {int(mode == 'prog')}"
    if mode != "prog":
        sets += f" -set FIXED_ORDER {pack(fixed_order(n, mode))}"
    return f"chparam {sets} {top}"


def yosys(script: str, log: pathlib.Path) -> str:
    log.parent.mkdir(parents=True, exist_ok=True)
    (log.with_suffix(".ys")).write_text(script)
    subprocess.run(["yosys", "-q", "-l", str(log), "-s", str(log.with_suffix(".ys"))],
                   check=True, capture_output=True, text=True, cwd=ROOT / "rtl")
    return log.read_text()


def last_stat(text: str) -> dict[str, int]:
    block = text[text.rindex("Number of cells:"):]
    cells = {}
    for line in block.splitlines()[1:]:
        m = re.match(r"\s+(\S+)\s+(\d+)$", line)
        if not m:
            break
        cells[m.group(1)] = int(m.group(2))
    return cells


def run_one(cfg):
    top, n, u, mode = cfg
    tag = f"{top}_n{n}_u{u}_{mode}"
    out = BUILD / tag
    read = "read_verilog -sv " + " ".join(RTL)

    # iCE40
    text = yosys(f"{read}\n{chparam(top, n, u, mode)}\nsynth_ice40 -top {top} -json {out}/ice40.json\nstat\n"
                 f"write_verilog -noattr {out}/ice40_netlist.v\n",
                 out / "ice40.log")
    cells = last_stat(text)
    lut4 = cells.get("SB_LUT4", 0)
    carry = cells.get("SB_CARRY", 0)
    dff = sum(v for k, v in cells.items() if k.startswith("SB_DFF"))
    fmax, lcs = [], set()
    for seed in SEEDS:
        rep = out / f"pnr_{seed}.json"
        subprocess.run(["nextpnr-ice40", "--hx8k", "--package", "ct256", "--json", str(out / "ice40.json"),
                        "--freq", str(TARGET_MHZ), "--seed", str(seed), "--timing-allow-fail",
                        "--report", str(rep), "-l", str(out / f"pnr_{seed}.log"), "-q"],
                       check=True, capture_output=True, text=True)
        r = json.loads(rep.read_text())
        lcs.add(r["utilization"]["ICESTORM_LC"]["used"])
        fmax += [v["achieved"] for v in r["fmax"].values()]
    assert len(lcs) == 1, (tag, lcs)
    ice = dict(top=top, d=DIST[n], ancillas=n, units=u, order=mode, logic_cells=lcs.pop(), lut4=lut4,
               carry=carry, dff=dff, fmax_mhz=round(statistics.median(fmax), 1),
               fmax_min=round(min(fmax), 1), fmax_max=round(max(fmax), 1))

    # Xilinx UltraScale+
    text = yosys(f"{read}\n{chparam(top, n, u, mode)}\nsynth_xilinx -family xcup -flatten -top {top}\nstat\n",
                 out / "xcup.log")
    cells = last_stat(text)
    lut = sum(v for k, v in cells.items() if re.fullmatch(r"LUT\d", k))
    ram_luts = sum(v * LUTRAM_SIZE[k] for k, v in cells.items() if k.startswith("RAM"))
    xc = dict(top=top, d=DIST[n], ancillas=n, units=u, order=mode, lut_equiv=lut + ram_luts,
              lut=lut, lutram_luts=ram_luts,
              ff=sum(v for k, v in cells.items() if k.startswith("FD")),
              carry=sum(v for k, v in cells.items() if k.startswith("CARRY")),
              muxf=sum(v for k, v in cells.items() if k.startswith("MUXF")))
    return ice, xc


def main() -> None:
    cfgs = [(top, n, u, mode) for top in ("fb_engine", "fb_top") for n in (8, 24, 48)
            for u in (1, 2, 3, 4) for mode in ("prog", "edf", "index")]
    with multiprocessing.Pool() as pool:
        rows = pool.map(run_one, cfgs)
    RESULTS.mkdir(exist_ok=True)
    for i, name in enumerate(("synth_ice40.csv", "synth_xcup.csv")):
        with (RESULTS / name).open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0][i]))
            w.writeheader()
            w.writerows(r[i] for r in rows)
    print(f"{len(rows)} variants -> results/synth_ice40.csv, results/synth_xcup.csv")


if __name__ == "__main__":
    main()
