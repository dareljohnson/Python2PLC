"""The native 3D chassis window's data and geometry, tested without Tk."""

from __future__ import annotations

from p2plc.gui.chassis_window import pads_for, scene_faces, state_from_json


def test_a_state_payload_becomes_the_window_state() -> None:
    state = state_from_json(
        {
            "ready": True,
            "running": True,
            "scan": 12,
            "status": "Running.",
            "fault": None,
            "inputs": [
                {
                    "path": "P.start",
                    "name": "start",
                    "kind": "DI",
                    "channel": 0,
                    "is_bool": True,
                    "value": True,
                    "doc": "Start",
                }
            ],
            "outputs": [
                {
                    "path": "P.motor",
                    "name": "motor",
                    "kind": "DO",
                    "channel": 0,
                    "is_bool": True,
                    "value": False,
                    "doc": None,
                }
            ],
        }
    )
    assert state.ready and state.running and state.scan == 12
    assert state.inputs[0].name == "start"
    assert state.inputs[0].channel == 0
    assert state.outputs[0].path == "P.motor"


def test_pads_are_ordered_by_channel_and_lit_from_the_image() -> None:
    state = state_from_json(
        {
            "ready": True,
            "inputs": [
                {
                    "path": "P.b",
                    "name": "b",
                    "kind": "DI",
                    "channel": 2,
                    "is_bool": True,
                    "value": False,
                },
                {
                    "path": "P.a",
                    "name": "a",
                    "kind": "DI",
                    "channel": 0,
                    "is_bool": True,
                    "value": True,
                },
            ],
            "outputs": [
                {
                    "path": "P.q",
                    "name": "q",
                    "kind": "DO",
                    "channel": 0,
                    "is_bool": True,
                    "value": True,
                }
            ],
        }
    )
    pads = pads_for(state)
    assert [pad.tag.channel for pad in pads] == [0, 2, 0]
    assert pads[0].on is True
    assert pads[1].on is False
    assert pads[0].y < 0  # inputs on the near strip
    assert pads[2].y > 0  # outputs on the far strip


def test_the_scene_keeps_base_strips_and_pads_in_separate_layers() -> None:
    state = state_from_json(
        {
            "ready": True,
            "inputs": [
                {
                    "path": "P.a",
                    "name": "a",
                    "kind": "DI",
                    "channel": 0,
                    "is_bool": True,
                    "value": True,
                }
            ],
            "outputs": [],
        }
    )
    faces = scene_faces(pads_for(state))
    assert [face.layer for face in faces].count(0) == 5
    assert [face.layer for face in faces].count(1) == 10
    assert [face.layer for face in faces].count(2) == 5
