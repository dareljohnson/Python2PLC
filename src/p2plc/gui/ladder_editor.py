"""The editable model behind the Ladder tab.

Each rung is a flat list of instructions. MicroLogix ASCII rungs are already a
token stream: a mnemonic followed by its operands, then the next mnemonic. The
parser uses that shape rather than an operand-count table, so an instruction
the pack adds later still round-trips. Branch tokens (BST/NXB/BND) are kept as
instructions and the preview draws them as real parallel branches.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

CONTACTS = frozenset({"XIC", "XIO"})
COILS = frozenset({"OTE", "OTL", "OTU"})
BRANCHES = frozenset({"BST", "NXB", "BND"})

# Templates are starting points, not valid programs: every address is a
# placeholder the user replaces before the project is verified.
PALETTE: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "Contacts",
        (
            ("XIC", "XIC B3:0/0"),
            ("XIO", "XIO B3:0/0"),
        ),
    ),
    (
        "Coils",
        (
            ("OTE", "OTE B3:0/0"),
            ("OTL", "OTL B3:0/0"),
            ("OTU", "OTU B3:0/0"),
        ),
    ),
    (
        "Compare",
        (
            ("EQU", "EQU N7:0 0"),
            ("NEQ", "NEQ N7:0 0"),
            ("LES", "LES N7:0 0"),
            ("LEQ", "LEQ N7:0 0"),
            ("GRT", "GRT N7:0 0"),
            ("GEQ", "GEQ N7:0 0"),
            ("MEQ", "MEQ N7:0 65535 0"),
        ),
    ),
    (
        "Timers / counters",
        (
            ("TON", "TON T4:0 0.01 10 0"),
            ("TOF", "TOF T4:0 0.01 10 0"),
            ("RTO", "RTO T4:0 0.01 10 0"),
            ("RES", "RES T4:0"),
            ("CTU", "CTU C5:0 10 0"),
            ("CTD", "CTD C5:0 10 0"),
        ),
    ),
    (
        "Math / move",
        (
            ("MOV", "MOV 0 N7:0"),
            ("ADD", "ADD N7:0 1 N7:0"),
            ("SUB", "SUB N7:0 1 N7:0"),
            ("MUL", "MUL N7:0 2 N7:0"),
            ("DIV", "DIV N7:0 2 N7:0"),
            ("MVM", "MVM N7:0 65535 N7:1"),
        ),
    ),
    (
        "Program control",
        (
            ("BST", "BST"),
            ("NXB", "NXB"),
            ("BND", "BND"),
            ("JSR", "JSR 3"),
            ("JMP", "JMP 0"),
            ("LBL", "LBL 0"),
            ("SBR", "SBR B3:0/0"),
            ("RET", "RET"),
            ("TND", "TND"),
            ("REF", "REF"),
            ("MCR", "MCR"),
        ),
    ),
)


@dataclass(slots=True)
class Instruction:
    """One mnemonic and its positional operands."""

    mnemonic: str
    operands: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join((self.mnemonic, *self.operands)).strip()


@dataclass(slots=True)
class Rung:
    """One ladder rung, in the ASCII editor's instruction order."""

    instructions: list[Instruction] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(instruction.text for instruction in self.instructions)

    def copy(self) -> Rung:
        return Rung(
            [
                Instruction(item.mnemonic, list(item.operands))
                for item in self.instructions
            ]
        )


@dataclass(slots=True)
class LadderFile:
    """One program file: LAD 2 (``number`` None) or a subroutine file."""

    number: int | None
    name: str
    rungs: list[Rung] = field(default_factory=list)

    @property
    def label(self) -> str:
        if self.number is None:
            return "LAD 2 (main)"
        return f"LAD {self.number} ({self.name})"


def is_mnemonic(token: str) -> bool:
    """A ladder mnemonic is an all-uppercase word; an operand never is."""
    return len(token) > 1 and token.isalpha() and token.isupper()


def parse_instruction(text: str) -> Instruction | None:
    """One instruction from ``XIC B3:0/0``; None when there is no mnemonic."""
    tokens = text.split()
    if not tokens or not is_mnemonic(tokens[0]):
        return None
    return Instruction(tokens[0], tokens[1:])


def parse_rung(text: str) -> Rung:
    """Split a bare rung into mnemonic groups."""
    rung = Rung()
    current: Instruction | None = None
    for token in text.split():
        if is_mnemonic(token):
            if current is not None:
                rung.instructions.append(current)
            current = Instruction(token)
        elif current is not None:
            current.operands.append(token)
    if current is not None:
        rung.instructions.append(current)
    return rung


def parse_rungs(rungs: Iterable[str]) -> list[Rung]:
    parsed = [parse_rung(text) for text in rungs]
    return [rung for rung in parsed if rung.instructions]


def palette_entry(text: str) -> Instruction:
    instruction = parse_instruction(text)
    if instruction is None:
        raise ValueError(f"not an instruction: {text!r}")
    return instruction


def short_rung(rung: Rung, limit: int = 46) -> str:
    text = rung.text
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def rungs_text(rungs: Sequence[Rung]) -> str:
    """The editable rungs, one per line."""
    return "\n".join(rung.text for rung in rungs)


def ladder_files_text(files: Sequence[LadderFile]) -> str:
    """The edited files in the artifact's own section layout.

    The first file is LAD 2; each later file is written under a
    ``LAD n (NAME):`` heading so the text can be re-read as an artifact.
    """
    lines = [
        "MicroLogix 1100 ladder edited in Python2PLC",
        "ASCII Edit Mode (paste one line per rung):",
        rungs_text(files[0].rungs) if files else "",
    ]
    subroutines = [file for file in files if file.number is not None]
    if subroutines:
        lines.append("")
        lines.append("Subroutine program files (enter each as its own LAD file):")
        for file in subroutines:
            lines.append(f"LAD {file.number} ({file.name}):")
            lines.append(rungs_text(file.rungs))
            lines.append("")
    return "\n".join(lines) + "\n"
