"""Check that ALAP preparation leaves the surface-code circuit unchanged.

ALAP preparation moves the H gate of each X-type ancilla whose first CX is
in layer 3 from the start of the round to the CX layer just before it (the
ancilla is idle in between). This script makes that change, together with
the H's depolarizing noise, in Stim's noisy rotated_memory_z circuit and
checks that the detector error model is unchanged: the same error
mechanisms, flipping the same detectors and observable, with the same
probabilities (compared independently of instruction order).
"""
from __future__ import annotations

import pathlib
import sys

import stim

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from schedule import ancillas  # noqa: E402

NOISE = dict(after_clifford_depolarization=1e-3, before_round_data_depolarization=1e-3,
             before_measure_flip_probability=1e-3, after_reset_flip_probability=1e-3)


def moments(circ: stim.Circuit) -> list[list[stim.CircuitInstruction]]:
    out: list[list[stim.CircuitInstruction]] = [[]]
    for inst in circ.flattened():
        if inst.name == "TICK":
            out.append([])
        else:
            out[-1].append(inst)
    return out


def alap(circ: stim.Circuit, distance: int) -> tuple[stim.Circuit, int]:
    late = {a.qubit: a.first_layer for a in ancillas(distance) if a.kind == "X" and a.first_layer > 1}
    ms = moments(circ)
    moved = 0
    # the opening H layer of each round (found before anything moves)
    opening = [k for k in range(len(ms) - 1)
               if any(i.name == "H" for i in ms[k]) and any(i.name == "CX" for i in ms[k + 1])]
    for k in opening:
        keep = []
        for inst in ms[k]:
            qs = [t.value for t in inst.targets_copy()]
            if inst.name in ("H", "DEPOLARIZE1") and set(qs) & late.keys() and set(qs) <= {
                    t.value for i in ms[k] if i.name == "H" for t in i.targets_copy()}:
                # the H and its noise: move the late ancillas' share
                stay = [q for q in qs if q not in late]
                if stay:
                    keep.append(stim.CircuitInstruction(inst.name, stay, inst.gate_args_copy()))
                for q in qs:
                    if q in late:
                        ms[k + late[q] - 1].append(stim.CircuitInstruction(inst.name, [q], inst.gate_args_copy()))
                        moved += inst.name == "H"
            else:
                keep.append(inst)
        ms[k] = keep
    out = stim.Circuit()
    for j, m in enumerate(ms):
        if j:
            out.append("TICK")
        for inst in m:
            out.append(inst)
    return out, moved


def canonical(dem: stim.DetectorErrorModel) -> dict[str, float]:
    """Error mechanisms keyed by the detectors and observables they flip,
    with equal keys merged, so that instruction order does not matter."""
    out: dict[str, float] = {}
    for inst in dem.flattened():
        if inst.type != "error":
            continue
        key = " ".join(sorted(str(t) for t in inst.targets_copy()))
        p, q = inst.args_copy()[0], out.get(key, 0.0)
        out[key] = p * (1 - q) + q * (1 - p)
    return {k: round(v, 12) for k, v in out.items()}


def main() -> int:
    ok = True
    for d in (3, 5, 7):
        circ = stim.Circuit.generated("surface_code:rotated_memory_z", distance=d, rounds=d, **NOISE)
        changed, moved = alap(circ, d)
        same = canonical(changed.detector_error_model()) == canonical(circ.detector_error_model())
        dist = len(changed.shortest_graphlike_error())
        ok &= same and moved > 0 and dist == d
        print(f"d={d}: moved {moved} H gates; detector error model identical: {same}; "
              f"graphlike distance {dist}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
