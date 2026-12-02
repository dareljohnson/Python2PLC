"""The window's soft-PLC panel, with no widget in sight.

Compile the editor's source into a project, run the same `ScanRuntime` the
``p2plc sim`` command runs, and expose the input tags to drive and every tag to
watch. `app.py` only turns these values into controls.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..diagnostics import CompileResult, Err, Ok
from ..dsl.stdlib import FB_MEMBERS
from ..frontend.compiler import compile_source
from ..ir.program import IoKind, Project, Tag
from ..ir.types import BoolType, FbInstanceType
from ..sim import Fault, ScanRuntime


@dataclass(frozen=True, slots=True)
class SimTag:
    """One tag the window shows or drives."""

    path: str
    name: str
    type_name: str
    doc: str | None
    is_input: bool
    is_output: bool
    is_bool: bool


@dataclass(slots=True)
class Simulation:
    """A compiled project, its runtime, and the tags the panel needs."""

    project: Project
    runtime: ScanRuntime
    inputs: tuple[SimTag, ...]
    outputs: tuple[SimTag, ...]
    watches: tuple[SimTag, ...]

    def drive(self, path: str, value: object) -> None:
        self.runtime.store.drive(path, value)

    def step(self) -> Fault | None:
        return self.runtime.step()

    def reset(self) -> None:
        self.runtime.reset()

    def snapshot(self) -> dict[str, object]:
        return self.runtime.store.snapshot()

    @property
    def faulted(self) -> Fault | None:
        return self.runtime.faulted


def _sim_tag(path: str, tag: Tag) -> SimTag:
    kind = tag.io.kind if tag.io is not None else None
    return SimTag(
        path=path,
        name=tag.name,
        type_name=tag.type.name,
        doc=tag.doc,
        is_input=kind in (IoKind.DI, IoKind.AI),
        is_output=kind in (IoKind.DO, IoKind.AO),
        is_bool=isinstance(tag.type, BoolType),
    )


def _tags_of(project: Project) -> tuple[SimTag, ...]:
    """Every scalar in the snapshot, including an instance's ``Q`` and ``CV``.

    The store flattens instance state as ``POU.instance.member``, so the panel
    watches the same paths: a timer's elapsed time and a counter's count are
    usually what the user opened the panel to see.
    """
    tags: list[SimTag] = []
    for path, tag in project.tag_index().items():
        if isinstance(tag.type, FbInstanceType):
            for member, iec in FB_MEMBERS[tag.type.fb_name].items():
                tags.append(
                    SimTag(
                        path=f"{path}.{member}",
                        name=f"{tag.name}.{member}",
                        type_name=iec.name,
                        doc=None,
                        is_input=False,
                        is_output=False,
                        is_bool=isinstance(iec, BoolType),
                    )
                )
        else:
            tags.append(_sim_tag(path, tag))
    return tuple(tags)


def start(
    source: str, *, project_name: str = "Program", scan_ms: int = 10
) -> CompileResult[Simulation]:
    """Compile ``source`` and build a runtime ready to step."""
    if scan_ms <= 0:
        raise ValueError(f"a scan takes positive time, got {scan_ms!r}")
    compiled = compile_source(source, path="editor.py", project_name=project_name)
    if isinstance(compiled, Err):
        return compiled
    project = compiled.value.project
    tags = _tags_of(project)
    runtime = ScanRuntime(project, scan_ns=scan_ms * 1_000_000)
    return Ok(
        Simulation(
            project=project,
            runtime=runtime,
            inputs=tuple(tag for tag in tags if tag.is_input),
            outputs=tuple(tag for tag in tags if tag.is_output),
            watches=tags,
        )
    )
