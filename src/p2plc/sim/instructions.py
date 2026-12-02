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
    pid_integral: float = 0.0
    pid_last_error: float = 0.0
    pid_output: int = 0
    pid_elapsed_ns: int = 0
    pid_ready: bool = False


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


def _rto(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Retentive on-delay: R clears, IN accumulates, a false IN holds the count."""
    in_ = _bool(inputs["IN"])
    reset = _bool(inputs["R"])
    preset = _time(inputs["PT"])
    if reset:
        state.elapsed_ns = 0
        state.latched = False
    elif in_:
        state.elapsed_ns = min(state.elapsed_ns + dt_ns, preset)
        state.latched = state.elapsed_ns >= preset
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


def _pid(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """A positional PID on the 0-16383 scaled range the SLC PID uses.

    Gains are hundredths: KC 100 is 1.00, TI 500 is 5.00 minutes per repeat and
    TD 50 is 0.50 minutes. TI or TD of zero disables that term. UPDATE is the
    loop period in hundredths of a second. The SLC instruction evaluates a
    velocity algorithm over a 23-word block; this model is the standard
    positional form and the difference is recorded in docs/simulator.md.
    """
    pv = _count(inputs["PV"])
    sp = _count(inputs["SP"])
    kc = _count(inputs["KC"])
    ti = _count(inputs["TI"])
    td = _count(inputs["TD"])
    update = max(_count(inputs["UPDATE"]), 1)
    reverse = _bool(inputs["REVERSE"])

    period_ns = update * 10_000_000
    state.pid_elapsed_ns += dt_ns
    if state.pid_ready and state.pid_elapsed_ns < period_ns:
        return {"OUT": state.pid_output}
    state.pid_elapsed_ns = 0

    error = (sp - pv) if reverse else (pv - sp)
    dt_minutes = period_ns / 60_000_000_000
    gain = kc / 100.0
    integral_term = 0.0
    if ti > 0:
        state.pid_integral += error * dt_minutes
        integral_term = state.pid_integral / (ti / 100.0)
    derivative_term = 0.0
    if td > 0:
        derivative_term = (td / 100.0) * (error - state.pid_last_error) / dt_minutes

    output = gain * (error + integral_term + derivative_term)
    clipped = max(0, min(16383, round(output)))
    if ti > 0 and clipped != output:
        # Do not keep winding the integral while the output is saturated.
        state.pid_integral -= error * dt_minutes
    state.pid_output = clipped
    state.pid_last_error = error
    state.pid_ready = True
    return {"OUT": clipped}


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
    "RTO": _rto,
    "CTU": _ctu,
    "CTD": _ctd,
    "CTUD": _ctud,
    "R_TRIG": _r_trig,
    "F_TRIG": _f_trig,
    "SR": _sr,
    "RS": _rs,
    "PID": _pid,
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
