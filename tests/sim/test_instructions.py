from collections.abc import Mapping, Sequence

import pytest

from p2plc.dsl.stdlib import FB_MEMBERS, FB_PARAM_TYPES
from p2plc.ir.types import IEC_INT, IEC_TIME
from p2plc.sim.instructions import (
    IEC_INT_MAX,
    IEC_INT_MIN,
    IMPLEMENTATIONS,
    FbState,
    MissingInput,
    UnknownFunctionBlock,
    execute,
)

S = 1_000_000_000
MS = 1_000_000


def drive(
    fb_name: str,
    frames: Sequence[Mapping[str, object]],
    dt_ns: int = S,
) -> list[dict[str, object]]:
    """Drive one function block through a list of input mappings, one per scan."""
    state = FbState()
    return [execute(fb_name, state, frame, dt_ns) for frame in frames]


def _sample(fb_name: str, parameter: str) -> object:
    iec = FB_PARAM_TYPES[fb_name][parameter]
    if iec is IEC_TIME:
        return 1_000_000_000
    if iec is IEC_INT:
        return 10
    return True


# ── TON ──


def test_ton_does_not_fire_before_its_preset() -> None:
    results = drive("TON", [{"IN": True, "PT": 5 * S}] * 4)
    assert [r["Q"] for r in results] == [False] * 4
    assert results[-1]["ET"] == 4 * S


def test_ton_fires_when_elapsed_reaches_the_preset() -> None:
    results = drive("TON", [{"IN": True, "PT": 5 * S}] * 6)
    assert results[4]["Q"] is True
    assert results[4]["ET"] == 5 * S


def test_ton_stops_accumulating_at_the_preset() -> None:
    results = drive("TON", [{"IN": True, "PT": 5 * S}] * 8)
    assert results[-1]["ET"] == 5 * S


def test_ton_resets_when_its_input_drops() -> None:
    results = drive("TON", [{"IN": True, "PT": 5 * S}] * 3 + [{"IN": False, "PT": 5 * S}])
    assert results[-1]["Q"] is False
    assert results[-1]["ET"] == 0


def test_ton_restarts_from_zero_after_a_reset() -> None:
    frames = (
        [{"IN": True, "PT": 5 * S}] * 5
        + [{"IN": False, "PT": 5 * S}]
        + [{"IN": True, "PT": 5 * S}] * 4
    )
    results = drive("TON", frames)
    assert results[4]["Q"] is True
    assert results[-1]["Q"] is False


# ── RTO ──


def test_rto_retains_elapsed_time_between_runs() -> None:
    running = {"IN": True, "R": False, "PT": 5 * S}
    stopped = {"IN": False, "R": False, "PT": 5 * S}
    results = drive("RTO", [running] * 3 + [stopped] * 2 + [running] * 2)
    assert results[2]["ET"] == 3 * S
    assert results[3]["ET"] == 3 * S
    assert results[4]["ET"] == 3 * S
    assert results[6]["ET"] == 5 * S
    assert results[6]["Q"] is True
    done = drive("RTO", [running] * 5 + [stopped])
    assert done[-1]["ET"] == 5 * S
    assert done[-1]["Q"] is True


def test_rto_reset_clears_the_accumulator() -> None:
    running = {"IN": True, "R": False, "PT": 5 * S}
    reset = {"IN": True, "R": True, "PT": 5 * S}
    results = drive("RTO", [running] * 3 + [reset])
    assert results[-1]["ET"] == 0
    assert results[-1]["Q"] is False


# ── TOF ──


def test_tof_output_is_true_while_the_input_holds() -> None:
    results = drive("TOF", [{"IN": True, "PT": 5 * S}] * 3)
    assert all(r["Q"] is True for r in results)
    assert all(r["ET"] == 0 for r in results)


def test_tof_holds_its_output_after_the_input_drops() -> None:
    results = drive("TOF", [{"IN": True, "PT": 5 * S}] + [{"IN": False, "PT": 5 * S}] * 6)
    assert results[4]["Q"] is True
    assert results[5]["Q"] is False


# ── TP ──


def test_tp_pulses_for_the_preset_then_stops() -> None:
    results = drive("TP", [{"IN": True, "PT": 3 * S}] * 5)
    assert [r["Q"] for r in results] == [True, True, True, False, False]


def test_tp_treats_a_held_input_as_one_pulse() -> None:
    results = drive("TP", [{"IN": True, "PT": 3 * S}] * 10)
    assert sum(1 for r in results if r["Q"]) == 3


def test_tp_retriggers_on_a_new_rising_edge() -> None:
    results = drive(
        "TP",
        [{"IN": True, "PT": S}, {"IN": False, "PT": S}, {"IN": True, "PT": S}],
    )
    assert [r["Q"] for r in results] == [True, False, True]


# ── CTU ──


def test_ctu_counts_rising_edges() -> None:
    frames = [{"CU": True, "R": False, "PV": 3}, {"CU": False, "R": False, "PV": 3}] * 3
    results = drive("CTU", frames)
    assert results[-1]["CV"] == 3
    assert results[-1]["Q"] is True


def test_ctu_does_not_count_a_held_input() -> None:
    results = drive("CTU", [{"CU": True, "R": False, "PV": 3}] * 5)
    assert results[-1]["CV"] == 1


def test_ctu_resets_on_r() -> None:
    frames = [{"CU": True, "R": False, "PV": 3}] * 2 + [{"CU": False, "R": True, "PV": 3}]
    results = drive("CTU", frames)
    assert results[-1]["CV"] == 0
    assert results[-1]["Q"] is False


def test_ctu_keeps_counting_past_the_preset() -> None:
    """Rockwell's CTU.ACC and CODESYS' CTU.CV both keep counting; Q stays latched."""
    frames = [{"CU": True, "R": False, "PV": 2}, {"CU": False, "R": False, "PV": 2}] * 3
    results = drive("CTU", frames)
    assert results[-1]["CV"] == 3
    assert results[-1]["Q"] is True


def test_ctu_saturates_at_the_integer_maximum() -> None:
    """IEC INT has a fixed range, so the count stops rather than overflowing."""
    state = FbState(count=IEC_INT_MAX)
    execute("CTU", state, {"CU": False, "R": False, "PV": 10}, MS)
    out = execute("CTU", state, {"CU": True, "R": False, "PV": 10}, MS)
    assert out["CV"] == IEC_INT_MAX


def test_the_integer_bounds_match_the_declared_type_width() -> None:
    assert 2 ** (IEC_INT.bits - 1) - 1 == IEC_INT_MAX
    assert -(2 ** (IEC_INT.bits - 1)) == IEC_INT_MIN


# ── CTD ──


def test_ctd_loads_the_preset_then_counts_down() -> None:
    hold = {"CD": False, "LD": False, "PV": 3}
    frames = [{"CD": False, "LD": True, "PV": 3}]
    for _ in range(3):
        frames += [{"CD": True, "LD": False, "PV": 3}, hold]
    results = drive("CTD", frames)
    assert results[0]["CV"] == 3
    assert results[-1]["CV"] == 0
    assert results[-1]["Q"] is True


# ── CTUD ──


def test_ctud_counts_up_and_down() -> None:
    hold = {"CU": False, "CD": False, "R": False, "LD": False, "PV": 3}
    up = [{"CU": True, "CD": False, "R": False, "LD": False, "PV": 3}, hold] * 3
    down = [{"CU": False, "CD": True, "R": False, "LD": False, "PV": 3}, hold] * 4
    results = drive("CTUD", up + down)
    assert results[-1]["CV"] == -1
    assert results[-1]["QD"] is True
    assert results[-1]["QU"] is False


def test_ctud_signals_when_it_reaches_the_preset() -> None:
    hold = {"CU": False, "CD": False, "R": False, "LD": False, "PV": 3}
    frames = [{"CU": True, "CD": False, "R": False, "LD": False, "PV": 3}, hold] * 3
    results = drive("CTUD", frames)
    assert results[-1]["QU"] is True


def test_ctud_resets_and_loads() -> None:
    reset = {"CU": False, "CD": False, "R": True, "LD": False, "PV": 5}
    assert drive("CTUD", [reset])[-1]["CV"] == 0
    load = {"CU": False, "CD": False, "R": False, "LD": True, "PV": 5}
    assert drive("CTUD", [load])[-1]["CV"] == 5


def test_ctud_remembers_an_edge_that_arrives_during_a_reset() -> None:
    """R wins the scan, but the edge is seen, so it does not fire again later.

    The generator samples both edges every scan for the same reason: an ONS
    rung gated by R would forget the edge instead of consuming it.
    """
    frames = [
        {"CU": False, "CD": False, "R": True, "LD": False, "PV": 5},
        {"CU": True, "CD": False, "R": True, "LD": False, "PV": 5},
        {"CU": True, "CD": False, "R": False, "LD": False, "PV": 5},
    ]
    results = drive("CTUD", frames)
    assert [r["CV"] for r in results] == [0, 0, 0]


# ── PID ──

PID_HOLD = {
    "PV": 0,
    "SP": 1000,
    "KC": 100,
    "TI": 0,
    "TD": 0,
    "UPDATE": 100,
    "REVERSE": True,
}


def test_pid_proportional_output_is_gain_times_error() -> None:
    assert drive("PID", [PID_HOLD])[-1]["OUT"] == 1000


def test_pid_reverse_and_direct_error_signs_differ() -> None:
    direct = dict(PID_HOLD, REVERSE=False)
    assert drive("PID", [direct])[-1]["OUT"] == 0
    assert drive("PID", [PID_HOLD])[-1]["OUT"] == 1000


def test_pid_integral_accumulates_at_the_update_rate() -> None:
    integral = dict(PID_HOLD, SP=600, TI=100)
    results = drive("PID", [integral, integral, integral])
    assert results[0]["OUT"] == 610
    assert results[1]["OUT"] == 620


def test_pid_output_is_clamped_to_the_scaled_range() -> None:
    big = dict(PID_HOLD, SP=32767, KC=200)
    assert drive("PID", [big])[-1]["OUT"] == 16383


def test_pid_holds_between_loop_updates() -> None:
    slow = dict(PID_HOLD, UPDATE=200)
    later = dict(slow, SP=2000)
    results = drive("PID", [slow, later, later], dt_ns=1_000_000_000)
    assert results[0]["OUT"] == 1000
    assert results[1]["OUT"] == 1000
    assert results[2]["OUT"] == 2000


# ── Edge detection ──


def test_r_trig_fires_for_exactly_one_scan() -> None:
    results = drive("R_TRIG", [{"CLK": False}, {"CLK": True}, {"CLK": True}, {"CLK": False}])
    assert [r["Q"] for r in results] == [False, True, False, False]


def test_f_trig_fires_on_the_falling_edge() -> None:
    results = drive("F_TRIG", [{"CLK": True}, {"CLK": False}, {"CLK": False}, {"CLK": True}])
    assert [r["Q"] for r in results] == [False, True, False, False]


def test_an_edge_block_establishes_its_first_scan() -> None:
    """With no previous value, a CLK already active at the first scan is an edge."""
    assert drive("R_TRIG", [{"CLK": True}])[0]["Q"] is True
    assert drive("R_TRIG", [{"CLK": False}])[0]["Q"] is False
    assert drive("F_TRIG", [{"CLK": False}])[0]["Q"] is True
    assert drive("F_TRIG", [{"CLK": True}])[0]["Q"] is False


# ── Bistables ──


def test_sr_is_set_dominant() -> None:
    """Both inputs at once sets: setting wins over resetting."""
    assert drive("SR", [{"S1": True, "R": True}])[0]["Q1"] is True


def test_sr_holds_its_value_with_neither_input() -> None:
    results = drive("SR", [{"S1": True, "R": False}, {"S1": False, "R": False}])
    assert [r["Q1"] for r in results] == [True, True]


def test_sr_resets_when_only_r_is_true() -> None:
    results = drive("SR", [{"S1": True, "R": False}, {"S1": False, "R": True}])
    assert [r["Q1"] for r in results] == [True, False]


def test_rs_is_reset_dominant() -> None:
    assert drive("RS", [{"S": True, "R1": True}])[0]["Q1"] is False


def test_rs_sets_holds_and_resets() -> None:
    results = drive(
        "RS",
        [{"S": True, "R1": False}, {"S": False, "R1": False}, {"S": False, "R1": True}],
    )
    assert [r["Q1"] for r in results] == [True, True, False]


# ── Contract ──


def test_every_declared_function_block_is_implemented() -> None:
    assert set(IMPLEMENTATIONS) == set(FB_PARAM_TYPES)


def test_every_function_block_returns_exactly_its_declared_members() -> None:
    for fb_name, members in FB_MEMBERS.items():
        inputs = {name: _sample(fb_name, name) for name in FB_PARAM_TYPES[fb_name]}
        assert set(execute(fb_name, FbState(), inputs, MS)) == set(members)


def test_a_missing_input_is_our_bug_not_a_user_error() -> None:
    """The runtime fills an omitted PT/PV from the declaration's preset, so a gap
    here can only mean the runtime failed to."""
    with pytest.raises(MissingInput):
        execute("TON", FbState(), {"IN": True}, MS)


def test_an_unknown_function_block_is_our_bug_not_a_user_error() -> None:
    """The frontend only builds FbInstanceType from FB_PARAM_TYPES keys."""
    with pytest.raises(UnknownFunctionBlock):
        execute("TONN", FbState(), {"IN": True}, MS)


def test_the_same_input_sequence_always_gives_the_same_result() -> None:
    frames = [{"IN": True, "PT": 3 * S}, {"IN": False, "PT": 3 * S}] * 5
    assert drive("TON", frames) == drive("TON", frames)
