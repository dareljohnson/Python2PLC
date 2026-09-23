"""IR invariant checks.

These verify *our* invariants, not the user's mistakes. The frontend is
responsible for turning user errors into diagnostics; anything that reaches
here malformed is a bug in our code, so it raises.
"""

from __future__ import annotations

from .program import IoKind, Pou, Project, Tag, TagKind

_IO_KINDS = frozenset({TagKind.INPUT, TagKind.OUTPUT})


class IrInvariantError(Exception):
    """The IR is malformed. This is a bug in Python2PLC, not user error."""


def _check_pou_names_unique(project: Project) -> None:
    seen: set[str] = set()
    for pou in project.pous:
        if pou.name in seen:
            raise IrInvariantError(f"duplicate POU name: {pou.name!r}")
        seen.add(pou.name)


def _check_tag_paths_unique(project: Project) -> None:
    index = project.tag_index()
    total = len(project.all_tags())
    if len(index) != total:
        raise IrInvariantError(
            f"duplicate tag path: {total} tags collapsed into {len(index)} paths"
        )


def _check_io_bindings(tag: Tag) -> None:
    needs_io = tag.kind in _IO_KINDS
    if needs_io and tag.io is None:
        raise IrInvariantError(
            f"tag {tag.name!r} is {tag.kind} and must have an IoBinding"
        )
    if not needs_io and tag.io is not None:
        raise IrInvariantError(
            f"tag {tag.name!r} is {tag.kind} and must not have an IoBinding"
        )


def _check_channels_unique(project: Project) -> None:
    used: set[tuple[IoKind, int]] = set()
    for tag in project.all_tags():
        if tag.io is None:
            continue
        key = (tag.io.kind, tag.io.channel)
        if key in used:
            raise IrInvariantError(
                f"duplicate I/O channel: {tag.io.kind} channel {tag.io.channel} "
                f"used by more than one tag (last: {tag.name!r})"
            )
        used.add(key)


def _check_routines(pou: Pou) -> None:
    seen: set[str] = set()
    for routine in pou.routines:
        if routine.name in seen:
            raise IrInvariantError(
                f"duplicate routine {routine.name!r} in POU {pou.name!r}"
            )
        seen.add(routine.name)
        if not routine.body:
            raise IrInvariantError(
                f"routine {pou.name}.{routine.name} has an empty body"
            )


def validate_project(project: Project) -> None:
    """Raise IrInvariantError if the project violates an IR invariant."""
    _check_pou_names_unique(project)
    _check_tag_paths_unique(project)
    for tag in project.all_tags():
        _check_io_bindings(tag)
    _check_channels_unique(project)
    for pou in project.pous:
        _check_routines(pou)
