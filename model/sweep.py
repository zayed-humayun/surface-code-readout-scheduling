"""Scheduling results: how much gap each controller needs, and checks.

Writes
  results/min_gap.csv       smallest gap (cycles) that meets every reset
                            deadline in the worst case (all results 1), for
                            d = 3, 5, 7, both preparations, 1-6 units, index
                            order and EDF order.
  results/units_needed.csv  for every gap budget, the fewest units that meet
                            it with each order; rows where EDF needs fewer.
  results/checks.txt        the checks below and their outcomes.

Checks
  1. All results 1 is the worst case. Raising a result from 0 to 1 only
     lengthens a unit's busy time, which can only delay later dispatches, and
     adds a deadline. Checked exhaustively for d=3 (all 256 patterns) and on
     2000 random patterns each for d=5 and d=7.
  2. EDF is the best fixed order. In the worst case every unit is busy F1
     cycles per ancilla, so the dispatch and trigger cycles of the k-th slot do
     not depend on the order; giving the earliest deadline to the earliest
     slot minimises the largest lateness (Jackson's earliest-due-date rule).
     Checked exhaustively for d=3 (all 40,320 orders) and against 5000 random
     orders each for d=5 and d=7.
"""
from __future__ import annotations

import csv
import itertools
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from fbmodel import Engine, edf_order, index_order, min_gap  # noqa: E402
from schedule import Timing, ancillas, first_use_offsets  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
DISTANCES = (3, 5, 7)
PREPS = ("standard", "alap")
UNITS = range(1, 7)
ORDERS = {"index": lambda off: index_order(len(off)), "edf": edf_order}


def worst_gap(order, off, eng):
    return min_gap(order, [1] * len(off), off, eng)


def gap_table():
    rows = []
    for d in DISTANCES:
        for prep in PREPS:
            off = first_use_offsets(d, Timing(), prep)
            for n in UNITS:
                eng = Engine(n_units=n)
                row = dict(d=d, ancillas=len(off), prep=prep, units=n)
                for name, make in ORDERS.items():
                    row[f"{name}_gap"] = worst_gap(make(off), off, eng)
                rows.append(row)
    return rows


def units_needed(gaps):
    """Fewest units that meet a gap budget, per order; budgets where it differs."""
    rows = []
    for d in DISTANCES:
        for prep in PREPS:
            g = {(r["units"], o): r[f"{o}_gap"] for r in gaps if r["d"] == d and r["prep"] == prep
                 for o in ORDERS}
            top = max(g.values())
            prev = None
            for budget in range(0, top + 1):
                need = {o: next((n for n in UNITS if g[(n, o)] <= budget), None) for o in ORDERS}
                key = (need["index"], need["edf"])
                if key != prev:
                    rows.append(dict(d=d, prep=prep, budget_from=budget, index_units=need["index"],
                                     edf_units=need["edf"]))
                    prev = key
            for i, r in enumerate(rows):
                if r["d"] == d and r["prep"] == prep:
                    nxt = next((s for s in rows[i + 1:] if s["d"] == d and s["prep"] == prep), None)
                    r["budget_to"] = nxt["budget_from"] - 1 if nxt else None
    return rows


def checks():
    out = []
    rng = random.Random(1)
    # 1. worst case
    for d in DISTANCES:
        n = len(ancillas(d))
        pats = (itertools.product((0, 1), repeat=n) if d == 3
                else ([rng.randint(0, 1) for _ in range(n)] for _ in range(2000)))
        pats = [list(p) for p in pats]
        ok = True
        for prep in PREPS:
            off = first_use_offsets(d, Timing(), prep)
            for name, make in ORDERS.items():
                order = make(off)
                for u in range(1, 5):
                    eng = Engine(n_units=u)
                    w = worst_gap(order, off, eng)
                    ok &= all(min_gap(order, p, off, eng) <= w for p in pats)
        how = "all 256 patterns" if d == 3 else "2000 random patterns"
        out.append(f"worst case is all ones, d={d} ({how}, index and EDF, 1-4 units, both preps): "
                   f"{'PASS' if ok else 'FAIL'}")
    # 2. EDF optimal among fixed orders
    for d in DISTANCES:
        n = len(ancillas(d))
        orders = (itertools.permutations(range(n)) if d == 3
                  else (rng.sample(range(n), n) for _ in range(5000)))
        orders = [list(o) for o in orders]
        ok = True
        for prep in PREPS:
            off = first_use_offsets(d, Timing(), prep)
            for u in range(1, 5):
                eng = Engine(n_units=u)
                best = worst_gap(edf_order(off), off, eng)
                ok &= min(worst_gap(o, off, eng) for o in orders) >= best
        how = "all 40,320 orders" if d == 3 else "5000 random orders"
        out.append(f"no fixed order beats EDF, d={d} ({how}, 1-4 units, both preps): "
                   f"{'PASS' if ok else 'FAIL'}")
    return out


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    RESULTS.mkdir(exist_ok=True)
    gaps = gap_table()
    write_csv(RESULTS / "min_gap.csv", gaps)
    write_csv(RESULTS / "units_needed.csv", units_needed(gaps))
    lines = checks()
    (RESULTS / "checks.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print("\nworst-case gap in cycles (index / EDF), standard preparation")
    for d in DISTANCES:
        cells = [f"{r['index_gap']:>3}/{r['edf_gap']:<3}" for r in gaps if r["d"] == d and r["prep"] == "standard"]
        print(f"  d={d}: " + "  ".join(f"{u}u {c}" for u, c in zip(UNITS, cells)))
    return 0 if all(l.endswith("PASS") for l in lines) else 1


if __name__ == "__main__":
    sys.exit(main())
