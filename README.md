# Surface-code readout scheduling

At the end of every surface-code round, all ancillas are measured together. Each ancilla that reads 1 must be flipped back to |0⟩ by a conditional X pulse before the next round first uses it. The controller has only a few feedback units to issue those pulses.

This project asks two questions:
- Does the order in which the controller handles the results matter?
- What does handling them in a better order cost in hardware?

It contains:
- a cycle-exact Python model of the feedback path;
- a SystemVerilog implementation of the controller, checked against that model;
- FPGA synthesis results for all its variants.

## Results in brief

Ancillas are first used at different times in the next round, so their deadlines differ:
- bulk X-type ancillas: at once (their H gate);
- Z-type ancillas: after the H layer;
- some boundary ancillas: two CX layers later.

Handling results **earliest deadline first (EDF)** instead of in measurement order has three effects.

- **Lower worst-case gap between rounds.** With one feedback unit, the gap falls by 26% at distance 3 (38 → 28 cycles), 14% at d = 5 (102 → 88) and 9% at d = 7 (198 → 180).
- **One unit where index order needs two.** For gap budgets of 28–37 cycles at d = 3 (88–101 at d = 5, 180–197 at d = 7), one unit with EDF meets every deadline, while measurement order needs two.
- **No extra logic when the order is fixed at synthesis time.** Reordering the results is only wiring. The fixed-EDF engine synthesizes to exactly the same number of logic cells as the index-order engine.
  - On an iCE40 FPGA, the one-unit engine uses 34 logic cells at d = 3, against 51 for the two units that index order needs.
  - At d = 5 it is 61 against 86, and at d = 7 it is 88 against 114.

These results are checked:
- The RTL matches the Python model cycle for cycle on 16,534 rounds in two simulators (Verilator and Icarus Verilog).
- The synthesized netlists match it too.
- Two scheduling claims are checked exhaustively at d = 3: all-ones is the worst-case result pattern, and EDF is the best fixed order.

![Worst-case gap between rounds for one unit in measurement order, one unit in EDF order and two units in measurement order, at d = 3, 5 and 7](results/fig_gap.png)

## Problem

The syndrome-extraction schedule is Stim's `surface_code:rotated_memory_z` circuit [1]. One round is

```
H (X-type ancillas) | CX layer 1 | CX layer 2 | CX layer 3 | CX layer 4 | H | MR (all ancillas)
```

An ancilla whose result is 1 needs a conditional X pulse. The pulse must end before the ancilla's **first use** in the next round:
- for an X-type ancilla, its H gate;
- for a Z-type ancilla, its first CX.

Boundary ancillas take part in only two CX layers, and some of them start in layer 3. That makes their first use late, so their deadlines are loose.

`model/schedule.py` reads these layers from Stim's circuit (`results/deadlines.txt`). Here is the table for d = 3, in cycles from the start of the next round:

| Ancilla | Type | CX layers | First use | First use, ALAP H |
|---|---|---|---|---|
| q2  | X | 1–2 | 0  | 0  |
| q9  | Z | 1–4 | 6  | 6  |
| q11 | X | 1–4 | 0  | 0  |
| q13 | Z | 3–4 | 26 | 26 |
| q14 | Z | 1–2 | 6  | 6  |
| q16 | X | 1–4 | 0  | 0  |
| q18 | Z | 1–4 | 6  | 6  |
| q25 | X | 3–4 | 0  | 20 |

The **ALAP H** column moves the H of an X ancilla that starts in layer 3 to just before its first CX. The ancilla is idle in between, so the circuit is unchanged. `model/check_alap.py` makes this change, noise included, in Stim's noisy circuit for d = 3, 5 and 7. It confirms that the detector error model stays the same: the same error mechanisms, flipping the same detectors and observable, with the same probabilities.

### Timing model

All times are in controller clock cycles. The values are illustrative, chosen for a 250 MHz controller driving a superconducting processor. The conclusions depend on their ratios, not on a particular device.

| Quantity | Cycles | At 250 MHz |
|---|---|---|
| Single-qubit gate (H, X pulse) | 6 | 24 ns |
| Two-qubit gate (CX) | 10 | 40 ns |
| Feedback unit busy time, result 1: decide, then trigger the pulse | 4 | 16 ns |
| Feedback unit busy time, result 0: decide only | 1 | 4 ns |

### Controller model (`model/fbmodel.py`, `rtl/`)

1. All results arrive together, as from simultaneous multiplexed readout, and are latched.
2. Starting the next cycle, a dispatcher takes one ancilla per cycle, in the order given by an order table. It hands each ancilla to the lowest-numbered free feedback unit.
3. A unit given an ancilla at cycle *t* with result 1 triggers its X pulse at cycle *t* + 4. It is then free again; with result 0 it is free at *t* + 1.
4. The **gap** is the number of cycles from the latch to the start of the next round. An ancilla meets its deadline if `trigger + pulse ≤ gap + first_use`.

The figures in this README give the smallest gap that meets every deadline in the worst case.

## Results

### 1. Scheduling (`model/sweep.py`)

Worst-case gap in cycles, **index order → EDF**:

| d | Ancillas | Preparation | 1 unit | 2 units | 3 units | 4+ units |
|---|---|---|---|---|---|---|
| 3 | 8 | Stim (all H first) | 38 → **28** | 23 → **16** | 19 → **14** | 17 → **13** |
| 3 | 8 | ALAP H | 30 → **24** | 19 → **14** | 16 → **12** | 15 → **12** |
| 5 | 24 | Stim (all H first) | 102 → **88** | 55 → **45** | 40 → **32** | 33 → **25** |
| 5 | 24 | ALAP H | 90 → **80** | 50 → **41** | 36 → **29** | 30 → **23** |
| 7 | 48 | Stim (all H first) | 198 → **180** | 103 → **92** | 72 → **62** | 57 → **48** |
| 7 | 48 | ALAP H | 182 → **172** | 95 → **85** | 67 → **58** | 53 → **45** |

More than four units never helps. The dispatcher hands out one ancilla per cycle, and a unit is busy for 4 cycles, so four units already accept every dispatch.

`results/units_needed.csv` gives, for every gap budget, the fewest units that meet it with each order. With Stim's preparation, EDF saves a unit in these windows:

| d | Gap budget (cycles) | Index order | EDF |
|---|---|---|---|
| 3 | 28–37 | 2 units | 1 unit |
| 3 | 19–22 | 3 units | 2 units |
| 3 | 17–18 | 4 units | 2 units |
| 5 | 88–101 | 2 units | 1 unit |
| 5 | 45–54 | 3 units | 2 units |
| 5 | 33–39 | 4 units | 3 units |
| 7 | 180–197 | 2 units | 1 unit |
| 7 | 92–102 | 3 units | 2 units |
| 7 | 62–71 | 4 units | 3 units |

For budgets of 13–16 cycles at d = 3 (25–32 at d = 5, 48–56 at d = 7), only EDF meets the deadlines, whatever the number of units.

**Why EDF is the best fixed order.**
1. Raising a result from 0 to 1 only lengthens a unit's busy time, which can only delay later dispatches, and it adds a deadline. So all-ones is the worst case for every order.
2. In that case every ancilla keeps its unit busy for the same time. The cycle at which the *k*-th dispatched ancilla triggers therefore does not depend on which ancilla it is.
3. Matching earlier deadlines to earlier slots then minimizes the largest lateness. This is Jackson's earliest-due-date rule [2], and it gives the smallest worst-case gap among all orders fixed before the results are known.

`results/checks.txt` records the checks of both steps:
- all 256 result patterns and all 40,320 orders at d = 3;
- 2000 random patterns and 5000 random orders at d = 5 and d = 7.

### 2. Hardware cost (`synth/synth.py`)

The engine (`rtl/fb_engine.sv`) implements the order in one of two ways.

- **Programmable** (`PROGRAMMABLE=1`)
  - The order table is a register file written at run time.
  - Each dispatch reads `order[ptr]` and then `result[order[ptr]]`, which takes two N-to-1 multiplexers.
- **Fixed** (`PROGRAMMABLE=0`, order given by `FIXED_ORDER`)
  - The results are stored already permuted into dispatch order, and each dispatch shifts out the next bit.
  - Ancillas are tagged by dispatch slot. Mapping a slot back to its qubit is wiring at the pulse outputs, and the deadline table is written in slot order.
  - So every fixed order, EDF or index, is the same circuit.

Every variant was synthesized:
- d = 3, 5 and 7;
- 1–4 units;
- programmable, fixed EDF and fixed index order;
- engine alone, and engine plus deadline monitor.

Targets:
- **iCE40 HX8K:** Yosys and nextpnr, placed and routed with 3 seeds.
- **AMD/Xilinx UltraScale+:** Yosys only, as a LUT estimate. There is no open place-and-route tool for this family, so there are no timing numbers for it.

The table below is for the engine alone. It compares the two ways of meeting a gap budget inside the windows above: reorder with one unit, or keep index order with two units.

| d | Design | iCE40 logic cells | iCE40 Fmax (MHz) | UltraScale+ LUTs |
|---|---|---|---|---|
| 3 | 1 unit, fixed EDF order | **34** | 222 | **21** |
| 3 | 2 units, fixed index order | 51 | 174 | 47 |
| 3 | 1 unit, programmable order | 90 | 169 | 25 |
| 5 | 1 unit, fixed EDF order | **61** | 127 | 42 |
| 5 | 2 units, fixed index order | 86 | 126 | 59 |
| 5 | 1 unit, programmable order | 308 | 89 | **38** |
| 7 | 1 unit, fixed EDF order | **88** | 129 | 68 |
| 7 | 2 units, fixed index order | 114 | 124 | 84 |
| 7 | 1 unit, programmable order | 707 | 73 | **44** |

Notes on the table:
- **iCE40 logic cells** are packed LUT4 + flip-flop pairs.
- **iCE40 Fmax** is the median over the three place-and-route seeds.
- **UltraScale+ LUTs** count each LUT-RAM primitive as the LUTs it occupies.

![iCE40 logic cells of the feedback engine for the same three designs](results/fig_cost.png)

- **Fixed order.** Fixed EDF and fixed index synthesize to identical logic-cell counts for every distance and unit count (`results/synth_ice40.csv`). Reordering is free, and the one-unit EDF engine is smaller than the two-unit index-order engine at every distance, on both FPGAs.
- **Programmable order.** Its cost depends on the FPGA.
  - iCE40 has no LUT RAM, so the order table becomes flip-flops plus wide multiplexers. At d = 7 that is 707 logic cells against 88.
  - UltraScale+ puts the table in LUT RAM, so the programmable engine costs about the same as the fixed one, or less (d = 5 and 7). There, the fixed engine's shift register needs a LUT per bit to choose between loading and shifting.
- **Deadline monitor.** Adding it (`fb_top`) brings the iCE40 totals to:
  - 172 vs 242 logic cells at d = 3;
  - 438 vs 603 at d = 5;
  - 887 vs 1249 at d = 7.

  Its table lookup, followed by a compare, sets the critical path: 112, 85 and 72 MHz for the one-unit fixed-order design. All numbers are in `results/synth_ice40.csv` and `results/synth_xcup.csv`.

### 3. Verification

| Check | Scope | Result |
|---|---|---|
| RTL against the model (`model/verify.py`) | 14 configurations (d = 3, 5, 7; 1–4 units; programmable, fixed EDF and fixed index). At d = 3: all 256 result patterns, with 5 orders (programmable) or the built-in order (fixed); at d = 5 and 7: random rounds. Each round with a result of 1 runs at its exact smallest gap and at one cycle less, which must miss. Compared: every dispatch (cycle and unit), every trigger, the monitor's verdict and the first late ancilla. | 16,534 rounds match on Verilator 5.020 and Icarus Verilog 12 (`results/verify.txt`) |
| Synthesized netlists (`synth/gate_check.py`) | 8 `fb_top` variants as synthesized for iCE40, simulated with Yosys's cell models | All match the model (`results/gate_check.txt`) |
| Lint | `verilator --lint-only -Wall`, 24 configurations | No warnings |
| Scheduling claims | Worst-case pattern and EDF optimality (above) | `results/checks.txt` |
| ALAP preparation | Stim detector error models, d = 3, 5, 7 | Identical (`results/alap_check.txt`) |

During development, three faults were planted in copies of the RTL to make sure the comparison catches real bugs, and all three were caught:
- a deadline compare off by one;
- a unit that frees one cycle late;
- a dispatcher that picks the wrong unit.

## Limitations

- **Timing.** The parameters are illustrative, not measured on a device.
- **Readout.** All results are assumed to arrive at once. Real multiplexed readout may deliver them in groups.
- **Decision logic.** Each decision is a fixed-latency lookup on one result, with no decoder in the loop, and all units are identical.
- **Reset.** Only reset by conditional X is modelled. Leakage and unconditional reset pulses are not.
- **FPGA targets.** iCE40 is a small, slow FPGA used here because its toolchain is fully open. Quantum controllers usually run on larger AMD/Xilinx parts, for which only Yosys LUT estimates are given.

## Repository layout

```
model/schedule.py     per-ancilla first-use times from Stim's circuit
model/fbmodel.py      cycle-exact reference model of the feedback engine
model/sweep.py        worst-case gaps, units needed, scheduling checks
model/check_alap.py   Stim check that ALAP preparation leaves the circuit unchanged
model/verify.py       RTL vs model on Verilator and Icarus Verilog
model/figures.py      README figures
rtl/fb_unit.sv        one feedback unit
rtl/fb_engine.sv      dispatcher, order table or fixed permutation, units
rtl/deadline_monitor.sv  flags any pulse that triggers after its deadline
rtl/fb_top.sv         engine + monitor
tb/tb_fb.sv           vector-driven testbench (RTL and netlist)
synth/synth.py        iCE40 and UltraScale+ synthesis of every variant
synth/gate_check.py   netlist simulation against the model
results/              CSVs, logs and figures produced by the scripts
```

## Reproducing

Tools used:
- Python 3.13 with the packages in `requirements.txt` (Stim 1.16);
- Verilator 5.020;
- Icarus Verilog 12;
- Yosys 0.33;
- nextpnr-ice40 0.6 with the IceStorm chip database.

On Debian or Ubuntu, `apt install verilator iverilog yosys nextpnr-ice40 fpga-icestorm` installs the hardware tools. Then:

```bash
pip install -r requirements.txt
make all        # about 10 minutes on 4 cores; the separate steps are listed at the top of the Makefile
```

## References

1. C. Gidney, "Stim: a fast stabilizer circuit simulator," *Quantum* 5, 497 (2021).
2. J. R. Jackson, "Scheduling a production line to minimize maximum tardiness," Research Report 43, Management Science Research Project, UCLA (1955).
