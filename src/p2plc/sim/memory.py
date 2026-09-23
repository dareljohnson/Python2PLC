"""The tag store: the memory image a scan executes against.

The scan model is the IEC one. Inputs are latched into the image once at the
start of a scan, the program runs against the image, and outputs are copied out
at the end. The program therefore sees its own writes within a scan but never
sees the outside world change part-way through one.

That distinction is the most common source of PLC bugs, so this class keeps the
image and the hardware strictly separate: `set` and `value` touch the image and
only `latch_inputs`/`latch_outputs` cross the boundary.
"""

from __future__ import annotations

from ..dsl.stdlib import FB_MEMBERS
from ..ir.program import CounterPreset, IoKind, Project, Tag, TimerPreset
from ..ir.types import FbInstanceType, IecType, NumType, StringType, TimeType
from .instructions import FbState
from .values import convert, wrap

_INPUT_KINDS = frozenset({IoKind.DI, IoKind.AI})
_OUTPUT_KINDS = frozenset({IoKind.DO, IoKind.AO})


def zero_value(iec: IecType) -> object:
    """The value a tag of this type holds at power-up.

    A controller starts with defined values, not undefined ones, so the store
    seeds every tag rather than leaving a hole that later reads would trip over.
    Each type gets a zero of its own: the store holds nanoseconds for a TIME and
    text for a STRING, so both would otherwise power up holding ``False``.
    """
    if isinstance(iec, NumType):
        return 0.0 if iec.is_real else 0
    if isinstance(iec, TimeType):
        return 0
    if isinstance(iec, StringType):
        return ""
    return False


class TagStore:
    """The memory image, the hardware interface, and the instance state."""

    __slots__ = (
        "_hardware_inputs",
        "_hardware_outputs",
        "_image",
        "_instances",
        "_member_types",
        "_members",
        "_seeds",
        "_seeds_members",
        "_types",
        "_wired_inputs",
        "_wired_outputs",
    )

    def __init__(self, project: Project) -> None:
        self._types: dict[str, IecType] = {}
        self._wired_inputs: dict[str, IecType] = {}
        self._wired_outputs: dict[str, IecType] = {}
        self._seeds: dict[str, object] = {}
        self._member_types: dict[str, dict[str, IecType]] = {}
        self._seeds_members: dict[tuple[str, str], object] = {}
        self._hardware_inputs: dict[str, object] = {}
        self._hardware_outputs: dict[str, object] = {}
        self._seed(project)
        self._image: dict[str, object] = {}
        self._members: dict[tuple[str, str], object] = {}
        self._instances: dict[str, FbState] = {}
        self.reset()

    # ── Construction ──

    def _seed(self, project: Project) -> None:
        for path, tag in project.tag_index().items():
            self._types[path] = tag.type
            if isinstance(tag.type, FbInstanceType):
                members = FB_MEMBERS[tag.type.fb_name]
                self._member_types[path] = dict(members)
                for name, iec in members.items():
                    self._seeds_members[(path, name)] = zero_value(iec)
                continue
            self._seeds[path] = self._seed_value(tag)
            if tag.io is None:
                continue
            if tag.io.kind in _INPUT_KINDS:
                self._wired_inputs[path] = tag.type
            elif tag.io.kind in _OUTPUT_KINDS:
                self._wired_outputs[path] = tag.type

    @staticmethod
    def _seed_value(tag: Tag) -> object:
        """A tag's power-up value: its declared initial, or the type's zero."""
        match tag.initial:
            case bool() | int() | float() | str() as literal:
                return literal
            case TimerPreset(ns=ns):
                return ns
            case CounterPreset(value=value):
                return value
        return zero_value(tag.type)

    def reset(self) -> None:
        """Return the program to power-up state, keeping the hardware inputs.

        The outside world does not change just because the program restarted, so
        what an operator is holding down is preserved across a reset.
        """
        self._image = dict(self._seeds)
        self._image.update(
            {path: zero_value(iec) for path, iec in self._wired_inputs.items()}
        )
        self._members = dict(self._seeds_members)
        self._instances = {path: FbState() for path in self._member_types}
        self._hardware_outputs = {
            path: zero_value(iec) for path, iec in self._wired_outputs.items()
        }
        self.latch_inputs()

    # ── The scan boundary ──

    def latch_inputs(self) -> None:
        """Copy the hardware inputs into the image, once, at the start of a scan."""
        for path, iec in self._wired_inputs.items():
            self._image[path] = wrap(self._hardware_inputs.get(path, zero_value(iec)), iec)

    def latch_outputs(self) -> None:
        """Copy the image out to the hardware outputs at the end of a scan."""
        for path in self._wired_outputs:
            self._hardware_outputs[path] = self._image[path]

    # ── TagAccess ──

    def value(self, path: str) -> object:
        return self._image[path]

    def member(self, path: str, name: str) -> object:
        return self._members[(path, name)]

    # ── Program access ──

    def set(self, path: str, value: object) -> None:
        self._image[path] = wrap(value, self._types[path])

    def set_member(self, path: str, name: str, value: object) -> None:
        self._members[(path, name)] = value

    # ── Driving the program from outside ──

    def drive(self, path: str, value: object) -> None:
        """Write a value the way the outside world would.

        A tag wired to a field input goes to the hardware image; anything else
        goes to the program image. The distinction matters because
        ``latch_inputs`` copies the hardware over the program's copy at the top
        of every scan, so a wired input written to the program image is erased
        before the first statement reads it — silently, and only for inputs,
        which is exactly the kind of bug that survives a test suite. Making the
        store decide means no caller has to know the rule to obey it.
        """
        if path in self._wired_inputs:
            self.set_hardware_input(path, value)
        else:
            self.set(path, value)

    def instance_state(self, path: str) -> FbState:
        return self._instances[path]

    # ── Hardware access ──

    def hardware_input(self, path: str) -> object:
        return self._hardware_inputs.get(path, zero_value(self._wired_inputs[path]))

    def set_hardware_input(self, path: str, value: object) -> None:
        self._hardware_inputs[path] = wrap(value, self._wired_inputs[path])

    def hardware_output(self, path: str) -> object:
        return self._hardware_outputs[path]

    # ── Inspection ──

    def snapshot(self) -> dict[str, object]:
        """Every scalar value, flattened, in declaration order.

        Instance members are spelled `POU.instance.member` so a trace is a flat
        table a test can compare and a diff can read.
        """
        flat = dict(self._image)
        flat.update({f"{path}.{name}": value for (path, name), value in self._members.items()})
        return flat

    def convert(self, value: object, path: str) -> object:
        """Convert a value to the type of the tag at ``path``."""
        return convert(value, self._types[path])
