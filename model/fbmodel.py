"""Cycle-exact reference model of the conditional-reset feedback engine.

All ancilla results arrive together (simultaneous multiplexed readout) and are
latched at cycle -1. From cycle 0 a dispatcher walks a compile-time order table
and hands one ancilla per cycle to the lowest-numbered free feedback unit.

A unit that takes an ancilla at cycle t is busy for F cycles:
    F = f1 if the result is 1 (decide, then issue a conditional X pulse)
    F = f0 if the result is 0 (decide, nothing to issue)
It can take its next ancilla at cycle t + F. For a result of 1 the X pulse
starts at cycle t + F (the "trigger" cycle) and lasts `pulse` cycles.

An ancilla with result 1 meets its deadline when its pulse has ended by the
time the next round first uses it:
    trigger + pulse <= gap + first_use
where `gap` is the number of cycles between the results arriving and the next
round starting. The RTL in rtl/ implements exactly these rules; tb/ checks it.
"""
from __future__ import annotations

import dataclasses
from typing import Sequence


@dataclasses.dataclass(frozen=True)
class Engine:
    n_units: int
    f1: int = 4      # cycles a unit is busy for a result of 1
    f0: int = 1      # cycles a unit is busy for a result of 0
    pulse: int = 6   # X-pulse length in cycles


def run(order: Sequence[int], bits: Sequence[int], eng: Engine) -> list[tuple[int, int, int, int]]:
    """Return one (ancilla, unit, dispatch_cycle, finish_cycle) per order entry.

    `order` lists ancilla positions (0..n-1); `bits[a]` is ancilla a's result.
    finish_cycle is the trigger cycle for a result of 1.
    """
    free_at = [0] * eng.n_units
    t = 0
    out = []
    for a in order:
        t = max(t, min(free_at))
        u = next(i for i, f in enumerate(free_at) if f <= t)
        busy = eng.f1 if bits[a] else eng.f0
        free_at[u] = t + busy
        out.append((a, u, t, t + busy))
        t += 1
    return out


def min_gap(order: Sequence[int], bits: Sequence[int], first_use: Sequence[int], eng: Engine) -> int:
    """Smallest gap (cycles) for which every result-1 ancilla meets its deadline."""
    need = 0
    for a, _, _, finish in run(order, bits, eng):
        if bits[a]:
            need = max(need, finish + eng.pulse - first_use[a])
    return need


def edf_order(first_use: Sequence[int]) -> list[int]:
    """Earliest-deadline-first: sort by first use, ties keep measurement order."""
    return sorted(range(len(first_use)), key=lambda a: (first_use[a], a))


def index_order(n: int) -> list[int]:
    """Stim's measurement order (qubit index)."""
    return list(range(n))
