"""Instruction semantics for the soft-PLC simulator.

Each function block is a pure function of (previous state, inputs, elapsed scan
time). Nothing here reads the clock: the scan runtime supplies ``dt_ns``, so a
run is deterministic and replayable, and a test can walk a five-second timer to
its preset in five one-second steps.

The simulator is the oracle the generators are checked against, so every
semantic choice is written down in ``docs/simulator.md``. A divergence nobody
recorded becomes a generator that is wrong in a way nothing detects.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ..dsl.stdlib import FB_PARAM_TYPES

IEC_INT_MAX = 2**15 - 1
IEC_INT_MIN = -(2**15)


class UnknownFunctionBlock(RuntimeError):
    """A function block with no implementation.

    The frontend builds ``FbInstanceType`` only from ``FB_PARAM_TYPES`` keys, so
    reaching here means an implementation was dropped, not that a user wrote
    something odd.
    """


class MissingInput(RuntimeError):
    """A function block was invoked without one of its inputs.

    The runtime fills an omitted ``PT``/``PV`` from the declaring tag's preset
    before calling, so a gap here means the runtime did not, which is our bug.
    """


@dataclass(slots=True)
class FbState:
    """The retained state of one function-block instance, across scans.

    Deliberately a single shared bag rather than one class per instruction: the
    runtime stores one of these per instance without knowing which instruction
    will use it, and each implementation touches only the fields it owns.
    """

    edges: dict[str, bool] = field(default_factory=dict)
    elapsed_ns: int = 0
    count: int = 0
    running: bool = False
    latched: bool = False


def _bool(value: object) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"a BOOL input is True or False, got {value!r}")
    return value


def _time(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"a TIME input is nanoseconds as an int, got {value!r}")
    return value


def _count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"an INT input is an int, got {value!r}")
    return value


def _rising(state: FbState, name: str, value: bool) -> bool:
    """True on the scan where ``value`` goes from false to true."""
    previous = state.edges.get(name, False)
    state.edges[name] = value
    return value and not previous


def _falling(state: FbState, name: str, value: bool) -> bool:
    """True on the scan where ``value`` goes from true to false.

    The initial previous value is True rather than False, so a CLK that is
    already false at the first scan counts as an edge. That is the IEC
    behaviour: with no history to compare against, the first scan establishes
    one, and each edge block fires when its input is already in the state it
    detects.
    """
    previous = state.edges.get(name, True)
    state.edges[name] = value
    return previous and not value


# ── Timers ──


def _ton(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Delay on: Q follows IN, delayed by PT. PT is the elapsed-time preset."""
    in_ = _bool(inputs["IN"])
    preset = _time(inputs["PT"])
    if in_:
        state.elapsed_ns = min(state.elapsed_ns + dt_ns, preset)
        state.latched = state.elapsed_ns >= preset
    else:
        state.elapsed_ns = 0
        state.latched = False
    return {"Q": state.latched, "ET": state.elapsed_ns}


def _tof(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Delay off: Q follows IN, and holds true for PT after IN drops."""
    in_ = _bool(inputs["IN"])
    preset = _time(inputs["PT"])
    if in_:
        state.elapsed_ns = 0
        state.latched = True
    else:
        state.elapsed_ns = min(state.elapsed_ns + dt_ns, preset)
        state.latched = state.elapsed_ns < preset
    return {"Q": state.latched, "ET": state.elapsed_ns}


def _tp(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Pulse: one PT-long output per rising edge, however long IN is held."""
    in_ = _bool(inputs["IN"])
    preset = _time(inputs["PT"])
    if _rising(state, "IN", in_):
        state.running = True
        state.elapsed_ns = 0
    elif state.running:
        state.elapsed_ns += dt_ns
    if state.running and state.elapsed_ns >= preset:
        state.running = False
    return {"Q": state.running, "ET": state.elapsed_ns}


# ── Counters ──


def _ctu(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Count up: CU's rising edges increment CV; R clears it; Q is CV >= PV."""
    reset = _bool(inputs["R"])
    preset = _count(inputs["PV"])
    if reset:
        state.count = 0
    elif _rising(state, "CU", _bool(inputs["CU"])):
        state.count = min(state.count + 1, IEC_INT_MAX)
    return {"Q": state.count >= preset, "CV": state.count}


def _ctd(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Count down: LD loads PV into CV; CD's rising edges decrement; Q is CV <= 0."""
    preset = _count(inputs["PV"])
    if _bool(inputs["LD"]):
        state.count = preset
    elif _rising(state, "CD", _bool(inputs["CD"])):
        state.count = max(state.count - 1, IEC_INT_MIN)
    return {"Q": state.count <= 0, "CV": state.count}


def _ctud(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Count up and down, with an independent reset and load.

    R is checked before LD, so a reset wins if both are asserted in the same
    scan. Both edges are sampled before that check, so an edge that arrives
    while R or LD is asserted is remembered and does not count again when the
    override drops. Both orderings are recorded in docs/simulator.md.
    """
    preset = _count(inputs["PV"])
    up = _rising(state, "CU", _bool(inputs["CU"]))
    down = _rising(state, "CD", _bool(inputs["CD"]))
    if _bool(inputs["R"]):
        state.count = 0
    elif _bool(inputs["LD"]):
        state.count = preset
    elif up and not down:
        state.count = min(state.count + 1, IEC_INT_MAX)
    elif down and not up:
        state.count = max(state.count - 1, IEC_INT_MIN)
    return {
        "QU": state.count >= preset,
        "QD": state.count <= 0,
        "CV": state.count,
    }


# ── Edge detection ──


def _r_trig(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    return {"Q": _rising(state, "CLK", _bool(inputs["CLK"]))}


def _f_trig(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    return {"Q": _falling(state, "CLK", _bool(inputs["CLK"]))}


# ── Bistables ──


def _sr(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Set dominant: Q = S1 OR (NOT R AND Q). Both at once sets."""
    set_ = _bool(inputs["S1"])
    reset = _bool(inputs["R"])
    state.latched = set_ or (not reset and state.latched)
    return {"Q1": state.latched}


def _rs(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Reset dominant: Q = NOT R1 AND (S OR Q). Both at once resets."""
    set_ = _bool(inputs["S"])
    reset = _bool(inputs["R1"])
    state.latched = not reset and (set_ or state.latched)
    return {"Q1": state.latched}


IMPLEMENTATIONS: dict[
    str, Callable[[FbState, Mapping[str, object], int], dict[str, object]]
] = {
    "TON": _ton,
    "TOF": _tof,
    "TP": _tp,
    "CTU": _ctu,
    "CTD": _ctd,
    "CTUD": _ctud,
    "R_TRIG": _r_trig,
    "F_TRIG": _f_trig,
    "SR": _sr,
    "RS": _rs,
}


def execute(
    fb_name: str,
    state: FbState,
    inputs: Mapping[str, object],
    dt_ns: int,
) -> dict[str, object]:
    """Run one instruction for one scan, mutating ``state`` in place.

    ``inputs`` must carry every parameter in ``FB_PARAM_TYPES[fb_name]``; the
    caller supplies a declaration preset for any the program omitted. TIME
    values are nanoseconds and INT values are Python ints, because the IR keeps
    them as plain numbers so a trace stays diffable.
    """
    try:
        implementation = IMPLEMENTATIONS[fb_name]
    except KeyError:
        raise UnknownFunctionBlock(fb_name) from None
    missing = [name for name in FB_PARAM_TYPES[fb_name] if name not in inputs]
    if missing:
        raise MissingInput(f"{fb_name} needs {', '.join(missing)}")
    return implementation(state, inputs, dt_ns)
