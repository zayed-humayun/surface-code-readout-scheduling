"""Per-ancilla reset deadlines for the rotated surface code.

The syndrome-extraction schedule is taken from Stim's generated circuit
"surface_code:rotated_memory_z". One round of that circuit is

    H (X-type ancillas) | CX layer 1 | CX layer 2 | CX layer 3 | CX layer 4 | H | MR

All ancillas are measured together at the end of the round. Each ancilla whose
result is 1 must be flipped back to |0> (a conditional X pulse) before it is
first used in the next round. That first use is

  * X-type ancilla: its H gate. In Stim's schedule every X-type H sits in the
    first layer of the round ("standard"). The H can be moved to just before
    the ancilla's first CX without changing the circuit ("ALAP" preparation).
  * Z-type ancilla: its first CX, which comes after the H layer.

Boundary ancillas take part in only two CX layers, and some of them start in
layer 3, so their deadlines are later than those of bulk ancillas.

Times are in controller clock cycles. The defaults below are illustrative
values for a 250 MHz controller (4 ns per cycle) driving a superconducting
processor: 24 ns single-qubit gates and 40 ns two-qubit gates.
"""
from __future__ import annotations

import dataclasses
import functools

import stim


@dataclasses.dataclass(frozen=True)
class Timing:
    t_1q: int = 6    # single-qubit gate (H, X), cycles
    t_2q: int = 10   # two-qubit gate (CX), cycles


@dataclasses.dataclass(frozen=True)
class Ancilla:
    qubit: int            # Stim qubit index
    kind: str             # "X" or "Z"
    coords: tuple[float, float]
    weight: int           # number of data qubits in the stabilizer
    first_layer: int      # first CX layer (1-4) in a round
    last_layer: int       # last CX layer (1-4) in a round


@functools.lru_cache(maxsize=None)
def ancillas(distance: int) -> tuple[Ancilla, ...]:
    """Ancillas in Stim's measurement order, with their CX layers."""
    circ = stim.Circuit.generated(
        "surface_code:rotated_memory_z", distance=distance, rounds=3
    ).flattened()
    coords = circ.get_final_qubit_coordinates()

    # Split the instructions into TICK-separated layers.
    layers: list[list[stim.CircuitInstruction]] = [[]]
    for inst in circ:
        if inst.name == "TICK":
            layers.append([])
        else:
            layers[-1].append(inst)

    # Find the first complete round: H | CX x4 | H | MR.
    names = [tuple(sorted({i.name for i in layer} - {"DETECTOR", "QUBIT_COORDS", "SHIFT_COORDS", "OBSERVABLE_INCLUDE"})) for layer in layers]
    start = None
    for k in range(len(names) - 6):
        if names[k:k + 7] == [("H",), ("CX",), ("CX",), ("CX",), ("CX",), ("H",), ("MR",)]:
            start = k
            break
    if start is None:
        raise RuntimeError("could not find a full syndrome round in Stim's circuit")

    x_type = {t.value for i in layers[start] for t in i.targets_copy()}
    meas_order = [t.value for i in layers[start + 6] for t in i.targets_copy() if i.name == "MR"]

    first: dict[int, int] = {}
    last: dict[int, int] = {}
    weight: dict[int, int] = {q: 0 for q in meas_order}
    for layer_no in range(1, 5):
        for inst in layers[start + layer_no]:
            ts = [t.value for t in inst.targets_copy()]
            for a, b in zip(ts[0::2], ts[1::2]):
                for q in (a, b):
                    if q in weight:
                        first.setdefault(q, layer_no)
                        last[q] = layer_no
                        weight[q] += 1

    return tuple(
        Ancilla(
            qubit=q,
            kind="X" if q in x_type else "Z",
            coords=tuple(coords[q]),
            weight=weight[q],
            first_layer=first[q],
            last_layer=last[q],
        )
        for q in meas_order
    )


def first_use(anc: Ancilla, timing: Timing, prep: str = "standard") -> int:
    """Cycles from the start of the next round to the ancilla's first gate."""
    cx_start = timing.t_1q + (anc.first_layer - 1) * timing.t_2q
    if anc.kind == "Z":
        return cx_start
    if prep == "standard":
        return 0
    if prep == "alap":
        return cx_start - timing.t_1q
    raise ValueError(prep)


def first_use_offsets(distance: int, timing: Timing = Timing(), prep: str = "standard") -> list[int]:
    return [first_use(a, timing, prep) for a in ancillas(distance)]


if __name__ == "__main__":
    for d in (3, 5, 7):
        anc = ancillas(d)
        print(f"d={d}: {len(anc)} ancillas")
        if d == 3:
            for a in anc:
                print(f"  q{a.qubit:<3} {a.kind} w{a.weight} layers {a.first_layer}-{a.last_layer} "
                      f"first use: standard {first_use(a, Timing()):>2}  alap {first_use(a, Timing(), 'alap'):>2} cycles")
        from collections import Counter
        print("  first-use offsets (standard):", sorted(Counter(first_use_offsets(d)).items()))
        print("  first-use offsets (alap):    ", sorted(Counter(first_use_offsets(d, prep='alap')).items()))
