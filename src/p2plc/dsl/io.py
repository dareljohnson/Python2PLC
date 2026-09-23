"""DSL tag-declaration vocabulary.

Channels are logical, never vendor addresses. The target decides what channel 1
means: ``Local:1:I.Data.1`` on Logix, ``_IO_EM_DI_01`` on Micro800, or
``I:0.0/1`` on MicroLogix.
"""

from __future__ import annotations

from ..ir.program import IoKind, TagKind


class TagSpec:
    __slots__ = ("channel", "doc", "initial", "io_kind", "kind")

    def __init__(
        self,
        *,
        kind: TagKind,
        io_kind: IoKind | None = None,
        channel: int | None = None,
        initial: object | None = None,
        doc: str | None = None,
    ) -> None:
        self.kind = kind
        self.io_kind = io_kind
        self.channel = channel
        self.initial = initial
        self.doc = doc


def INPUT(
    *,
    di: int | None = None,
    ai: int | None = None,
    doc: str | None = None,
) -> TagSpec:
    io_kind = IoKind.DI if di is not None else IoKind.AI
    channel = di if di is not None else ai
    return TagSpec(kind=TagKind.INPUT, io_kind=io_kind, channel=channel, doc=doc)


def OUTPUT(
    *,
    do: int | None = None,
    ao: int | None = None,
    doc: str | None = None,
) -> TagSpec:
    io_kind = IoKind.DO if do is not None else IoKind.AO
    channel = do if do is not None else ao
    return TagSpec(kind=TagKind.OUTPUT, io_kind=io_kind, channel=channel, doc=doc)


def INTERNAL(
    *,
    initial: object | None = None,
    doc: str | None = None,
) -> TagSpec:
    return TagSpec(kind=TagKind.INTERNAL, initial=initial, doc=doc)


def RETAIN(
    *,
    initial: object | None = None,
    doc: str | None = None,
) -> TagSpec:
    return TagSpec(kind=TagKind.RETAIN, initial=initial, doc=doc)
