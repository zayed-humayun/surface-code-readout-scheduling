"""Check the RTL against the reference model, cycle for cycle.

For each configuration (number of ancillas, number of units, programmable or
fixed order) this script writes test vectors, runs tb/tb_fb.sv on Verilator
and on Icarus Verilog, and compares every dispatch, every pulse trigger and
the deadline monitor's verdict with fbmodel.run().

Rounds per configuration, each run at the smallest gap that meets every
deadline and at one cycle less (which must miss), some also at a random gap:
  programmable order table
    d=3 (8 ancillas): all 256 result patterns x 5 orders (Stim index, EDF for
        standard and for ALAP preparation, 2 random).
    d=5, d=7: all-ones and all-zeros in index and EDF order, plus 400 rounds
        with a random order and random results.
  fixed order (one build per order; ancillas are tagged by dispatch slot)
    d=3: all 256 result patterns.  d=5, d=7: all-ones, all-zeros and 300
    random result patterns.
"""
from __future__ import annotations

import itertools
import pathlib
import random
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from fbmodel import Engine, edf_order, index_order, min_gap, run  # noqa: E402
from schedule import first_use_offsets  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUILD = ROOT / "build" / "verify"
RTL = sorted((ROOT / "rtl").glob("*.sv"))
TB = ROOT / "tb" / "tb_fb.sv"
F1, F0, PULSE, T_W = 4, 1, 6, 10
DIST = {8: 3, 24: 5, 48: 7}
# (ancillas, units, order): "prog" is the programmable table; otherwise the
# order is fixed at synthesis time.
CONFIGS = [(8, 1, "prog"), (8, 2, "prog"), (8, 3, "prog"), (24, 1, "prog"), (24, 2, "prog"),
           (24, 4, "prog"), (48, 1, "prog"), (48, 3, "prog"),
           (8, 1, "edf"), (8, 2, "index"), (8, 4, "edf"), (24, 1, "edf"), (24, 3, "index"),
           (48, 2, "edf")]


def fixed_order(n: int, name: str) -> list[int]:
    return edf_order(first_use_offsets(DIST[n])) if name == "edf" else index_order(n)


def id_width(n: int) -> int:
    return max(1, (n - 1).bit_length())


def pack(order: list[int]) -> str:
    """FIXED_ORDER as a sized Verilog literal: entry k in bits k*ID_W +: ID_W."""
    w = id_width(len(order))
    return f"{len(order) * w}'h{sum(a << (k * w) for k, a in enumerate(order)):x}"


def tests_for(n: int, mode: str, rng: random.Random):
    d = DIST[n]
    std, alap = first_use_offsets(d), first_use_offsets(d, prep="alap")
    out = []
    if mode != "prog":
        order = fixed_order(n, mode)
        if n == 8:
            patterns = [list(b) for b in itertools.product((0, 1), repeat=n)]
        else:
            patterns = [[1] * n, [0] * n] + [[rng.randint(0, 1) for _ in range(n)] for _ in range(300)]
        return [(order, bits, std, None) for bits in patterns]
    if n == 8:
        orders = [(index_order(n), std), (edf_order(std), std), (edf_order(alap), alap)]
        orders += [(rng.sample(range(n), n), std) for _ in range(2)]
        for order, off in orders:
            for bits in itertools.product((0, 1), repeat=n):
                out.append((order, list(bits), off, None))
    else:
        for order in (index_order(n), edf_order(std)):
            for bits in ([1] * n, [0] * n):
                out.append((order, bits, std, None))
        for _ in range(400):
            out.append((rng.sample(range(n), n), [rng.randint(0, 1) for _ in range(n)], std, None))
    return out


def expand(tests, eng: Engine, rng: random.Random):
    """Attach gaps: the exact boundary for every test, plus one cycle less."""
    rows = []
    for order, bits, off, _ in tests:
        g = max(min_gap(order, bits, off, eng), PULSE)
        for gap in (g, g - 1) if any(bits) else (g,):
            limits = [gap + off[a] - PULSE for a in range(len(bits))]
            if min(limits) < 0:
                continue
            rows.append((order, bits, limits))
        if rng.random() < 0.2:  # a few loose and tight random gaps as well
            gap = rng.randint(PULSE, g + 20)
            rows.append((order, bits, [gap + off[a] - PULSE for a in range(len(bits))]))
    return rows


def expected(rows, eng: Engine, slot_tags: bool = False):
    """Log lines the RTL must produce. With slot_tags (fixed-order builds) the
    RTL names each ancilla by its dispatch slot instead of its index."""
    lines = []
    for t, (order, bits, limits) in enumerate(rows):
        tag = {a: (order.index(a) if slot_tags else a) for a in order}
        sched = run(order, bits, eng)
        lines += [f"D {t} {disp} {u} {tag[a]}" for a, u, disp, _ in sched]
        trig = sorted((fin, u, a) for a, u, _, fin in sched if bits[a])
        lines += [f"T {t} {fin} {u} {tag[a]}" for fin, u, a in trig]
        late = [(fin, u, a) for fin, u, a in trig if fin > limits[a]]
        lines.append(f"M {t} {1 if late else 0} {tag[min(late)[2]] if late else 0}")
    return lines


def normalise(lines):
    """Order log lines the same way: by test, then dispatches, triggers, verdict."""
    key = {"D": 0, "T": 1, "M": 2}
    parsed = [l.split() for l in lines if l.strip()]
    parsed.sort(key=lambda p: (int(p[1]), key[p[0]], [int(x) for x in p[2:]]))
    return [" ".join(p) for p in parsed]


def build(sim: str, n: int, u: int, mode: str) -> list[str]:
    out = BUILD / f"{sim}_n{n}_u{u}_{mode}"
    out.mkdir(parents=True, exist_ok=True)
    params = dict(N_ANC=n, N_UNITS=u, F1=F1, F0=F0, T_W=T_W, PROGRAMMABLE=int(mode == "prog"))
    if mode != "prog":
        params["FIXED_ORDER"] = pack(fixed_order(n, mode))
    if sim == "verilator":
        cmd = ["verilator", "--binary", "--timing", "-Wall", "-Wno-DECLFILENAME", "-Wno-UNUSEDSIGNAL",
               "-Wno-WIDTHTRUNC", "-Wno-WIDTHEXPAND", "-Wno-INITIALDLY", "-Wno-BLKSEQ",
               "--top-module", "tb_fb", "--Mdir", str(out / "obj"), "-o", "sim",
               *[f"-G{k}={v}" for k, v in params.items()], *map(str, RTL), str(TB)]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        return [str(out / "obj" / "sim")]
    cmd = ["iverilog", "-g2012", "-s", "tb_fb", "-o", str(out / "sim.vvp"),
           *[f"-Ptb_fb.{k}={v}" for k, v in params.items()], *map(str, RTL), str(TB)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return ["vvp", "-n", str(out / "sim.vvp")]


def main() -> int:
    rng = random.Random(2026)
    total = 0
    for n, u, mode in CONFIGS:
        eng = Engine(n_units=u, f1=F1, f0=F0, pulse=PULSE)
        rows = expand(tests_for(n, mode, rng), eng, rng)
        vec = BUILD / f"vec_n{n}_u{u}_{mode}.txt"
        vec.parent.mkdir(parents=True, exist_ok=True)
        with vec.open("w") as f:
            f.write(f"{len(rows)}\n")
            for order, bits, limits in rows:
                if mode != "prog":  # the limit table is indexed by slot
                    limits = [limits[a] for a in order]
                f.write(" ".join(map(str, order + bits + limits)) + "\n")
        want = normalise(expected(rows, eng, slot_tags=(mode != "prog")))
        misses = sum(1 for l in want if l.startswith("M") and l.split()[2] == "1")
        for sim in ("verilator", "icarus"):
            exe = build(sim, n, u, mode)
            log = BUILD / f"log_{sim}_n{n}_u{u}_{mode}.txt"
            subprocess.run([*exe, f"+vec={vec}", f"+log={log}"], check=True, capture_output=True, text=True)
            got = normalise(log.read_text().splitlines())
            if got != want:
                bad = next(i for i, (a, b) in enumerate(zip(got, want)) if a != b) if len(got) == len(want) else min(len(got), len(want))
                print(f"MISMATCH {sim} n={n} units={u} order={mode} at line {bad}: "
                      f"rtl={got[bad:bad+1]} model={want[bad:bad+1]}")
                return 1
        total += len(rows)
        print(f"n={n:>2} units={u} order={mode:<5}: {len(rows):>5} rounds ({misses} expected misses) "
              "match on Verilator and Icarus")
    print(f"all {total} rounds match the reference model")
    return 0


if __name__ == "__main__":
    sys.exit(main())
