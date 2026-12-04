"""A detachable native window for the ladder diagram.

The main Flet editor writes the rung list to a JSON file after every edit; this
process renders the whole ladder in an RSLogix-style light canvas and refreshes
when the file changes. It is a view only: edits stay in the main window.
"""

from __future__ import annotations

import contextlib
import json
import sys
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass
from pathlib import Path

from .ladder_canvas import (
    BRANCH_INDENT,
    LadderLayout,
    PlacedInstruction,
    build_layout,
)
from .ladder_editor import COILS, CONTACTS, Rung, parse_rungs

BACKGROUND = "#f4f5f6"
INK = "#111111"


@dataclass(frozen=True, slots=True)
class LadderSnapshot:
    title: str
    file_label: str
    rungs: tuple[Rung, ...]
    selected_rung: int
    selected_instruction: int
    dirty: bool


def snapshot_from_json(value: object) -> LadderSnapshot:
    data = value if isinstance(value, dict) else {}
    raw = data.get("rungs")
    texts = [str(item) for item in raw] if isinstance(raw, list) else []
    return LadderSnapshot(
        title=str(data.get("title") or "Program"),
        file_label=str(data.get("file") or "LAD 2 (main)"),
        rungs=tuple(parse_rungs(texts)),
        selected_rung=int(data.get("selected_rung", 0) or 0),
        selected_instruction=int(data.get("selected_instruction", 0) or 0),
        dirty=bool(data.get("dirty", False)),
    )


class LadderWindow:
    """One native window showing the current ladder."""

    def __init__(self, root: tk.Tk, state_path: Path) -> None:
        self.root = root
        self.state_path = state_path
        self.snapshot = LadderSnapshot("Program", "LAD 2 (main)", (), 0, 0, False)
        self.last_mtime = 0.0
        self.zoom = 1.0
        self.fonts: dict[str, tkfont.Font] = {}

        root.title("Python2PLC · Ladder Diagram")
        screen_width = root.winfo_screenwidth()
        screen_height = root.winfo_screenheight()
        width = max(900, int(screen_width * 0.88))
        height = max(600, int(screen_height * 0.88))
        left = max(0, (screen_width - width) // 2)
        top = max(0, (screen_height - height) // 2 - 20)
        root.geometry(f"{width}x{height}+{left}+{top}")
        root.minsize(720, 480)
        root.configure(bg=BACKGROUND)
        header = tk.Frame(root, bg=BACKGROUND, padx=14, pady=8)
        header.pack(fill="x")
        self.title = tk.Label(
            header,
            text="Python2PLC  ·  Ladder Diagram",
            bg=BACKGROUND,
            fg=INK,
            font=("Segoe UI", 15, "bold"),
        )
        self.title.pack(side="left")
        self.status = tk.Label(
            header,
            text="Waiting for Python2PLC…",
            bg=BACKGROUND,
            fg="#5b6672",
            font=("Segoe UI", 10),
            anchor="e",
        )
        self.status.pack(side="right", fill="x", expand=True, padx=(20, 0))

        footer = tk.Frame(root, bg=BACKGROUND, padx=14, pady=8)
        footer.pack(side="bottom", fill="x")
        tk.Button(
            footer,
            text="-",
            command=lambda: self.set_zoom(self.zoom / 1.15),
            bg="#e4e7ea",
            fg=INK,
            relief="flat",
            padx=12,
        ).pack(side="left")
        tk.Button(
            footer,
            text="+",
            command=lambda: self.set_zoom(self.zoom * 1.15),
            bg="#e4e7ea",
            fg=INK,
            relief="flat",
            padx=12,
        ).pack(side="left", padx=(6, 0))
        self.zoom_label = tk.Label(
            footer,
            text="100%",
            bg=BACKGROUND,
            fg="#5b6672",
            font=("Consolas", 10),
        )
        self.zoom_label.pack(side="left", padx=(10, 0))
        tk.Label(
            footer,
            text="Updates as the ladder editor changes · view only",
            bg=BACKGROUND,
            fg="#7a8590",
            font=("Segoe UI", 9),
        ).pack(side="right")

        frame = tk.Frame(root, bg=BACKGROUND)
        frame.pack(fill="both", expand=True, padx=14, pady=(0, 4))
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(
            frame,
            bg=BACKGROUND,
            highlightthickness=0,
            xscrollincrement=20,
            yscrollincrement=20,
        )
        self.canvas.grid(row=0, column=0, sticky="nsew")
        # The right power rail stays at the pane edge; it is not part of the
        # horizontally scrolling ladder.
        self.rail = tk.Frame(frame, bg=INK, width=3)
        self.rail.grid(row=0, column=1, sticky="ns")
        vertical = tk.Scrollbar(frame, orient="vertical", command=self.canvas.yview)
        vertical.grid(row=0, column=2, sticky="ns")
        horizontal = tk.Scrollbar(
            frame, orient="horizontal", command=self.canvas.xview
        )
        horizontal.grid(row=1, column=0, columnspan=3, sticky="ew")
        self.canvas.configure(
            yscrollcommand=vertical.set, xscrollcommand=horizontal.set
        )
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Shift-MouseWheel>", self._shift_wheel)
        self.canvas.bind("<Configure>", self._resize)
        self.root.after(80, self._poll)
        self._poll()

    def _poll(self) -> None:
        try:
            mtime = self.state_path.stat().st_mtime
        except OSError:
            mtime = 0.0
        if mtime != self.last_mtime:
            self.last_mtime = mtime
            with contextlib.suppress(OSError, json.JSONDecodeError):
                self.snapshot = snapshot_from_json(
                    json.loads(self.state_path.read_text(encoding="utf-8"))
                )
                self.draw()
        self.root.after(120, self._poll)

    def set_zoom(self, zoom: float) -> None:
        self.zoom = max(0.55, min(1.8, zoom))
        self.zoom_label.configure(text=f"{self.zoom * 100:.0f}%")
        self.draw()

    def _wheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _shift_wheel(self, event: tk.Event) -> None:
        self.canvas.xview_scroll(-1 if event.delta > 0 else 1, "units")

    def _resize(self, _event: tk.Event) -> None:
        self.draw()

    def _font(self, size: float, bold: bool = False) -> tkfont.Font:
        key = f"{int(max(7, size * self.zoom))}-{bold}"
        font = self.fonts.get(key)
        if font is None:
            font = tkfont.Font(
                family="Consolas",
                size=int(max(7, size * self.zoom)),
                weight="bold" if bold else "normal",
            )
            self.fonts[key] = font
        return font

    def draw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        zoom = self.zoom
        gutter = 54
        y = 18.0
        view_width = float(canvas.winfo_width() or 0)
        if view_width <= 1:
            view_width = 720.0
        # Build each rung to the visible pane so the trailing coil or
        # instruction box sits at its right end.
        target_width = max(420.0, (view_width - gutter) / zoom)
        layouts: list[tuple[int, Rung, LadderLayout, float]] = []
        for index, rung in enumerate(self.snapshot.rungs):
            layout = build_layout(rung, width=target_width)
            layouts.append((index, rung, layout, y))
            y += layout.height * zoom + 18
        content_right = max(
            (
                gutter + layout.width * zoom
                for _index, _rung, layout, _origin in layouts
            ),
            default=view_width,
        )
        left_rail = gutter + 10 * zoom
        width = max(view_width, content_right)
        height = max(200.0, y + 10)
        canvas.configure(scrollregion=(0, 0, width, height))
        canvas.create_rectangle(0, 0, width, height, fill=BACKGROUND, outline="")

        if layouts:
            canvas.create_line(left_rail, 12, left_rail, height - 12, fill=INK, width=2)
        for index, _rung, layout, origin in layouts:
            self._draw_rung(index, layout, origin, gutter, zoom, view_width)
        self.status.configure(
            text=(
                f"{self.snapshot.file_label} · {len(self.snapshot.rungs)} rungs"
                + (" · edited in the main window" if self.snapshot.dirty else "")
            ),
            fg="#5b6672",
        )

    def _draw_rung(
        self,
        index: int,
        layout: LadderLayout,
        origin: float,
        gutter: float,
        zoom: float,
        view_width: float,
    ) -> None:
        canvas = self.canvas
        main_y = origin + layout.center * zoom
        left = gutter + 10 * zoom
        right = max(view_width, gutter + layout.width * zoom)
        canvas.create_text(
            10,
            main_y,
            text=str(index + 1),
            anchor="w",
            fill=INK,
            font=self._font(10, True),
        )
        canvas.create_line(left, main_y, right, main_y, fill=INK, width=1)
        for branch in layout.branches:
            branch_left = gutter + branch.left * zoom
            branch_right = gutter + branch.right * zoom
            canvas.create_line(
                branch_left,
                origin + branch.top * zoom,
                branch_left,
                origin + branch.bottom * zoom,
                fill=INK,
                width=1.4,
            )
            canvas.create_line(
                branch_right,
                origin + branch.top * zoom,
                branch_right,
                origin + branch.bottom * zoom,
                fill=INK,
                width=1.4,
            )
            for center, branch_width in zip(
                branch.centers, branch.widths, strict=False
            ):
                y = origin + center * zoom
                canvas.create_line(
                    branch_left,
                    y,
                    gutter + (branch.left + BRANCH_INDENT) * zoom,
                    y,
                    fill=INK,
                    width=1,
                )
                canvas.create_line(
                    gutter + (branch.left + BRANCH_INDENT + branch_width) * zoom,
                    y,
                    branch_right,
                    y,
                    fill=INK,
                    width=1,
                )
        for placed in layout.placed:
            self._draw_instruction(placed, origin, gutter, zoom)

    def _draw_instruction(
        self,
        placed: PlacedInstruction,
        origin: float,
        gutter: float,
        zoom: float,
    ) -> None:
        canvas = self.canvas
        x = gutter + placed.x * zoom
        y = origin + placed.y * zoom
        width = placed.width * zoom
        height = placed.height * zoom
        center = origin + placed.center * zoom
        mnemonic = placed.instruction.mnemonic
        if mnemonic in CONTACTS:
            gap_left = x + width * 0.28
            gap_right = x + width * 0.52
            canvas.create_rectangle(
                gap_left,
                center - 2 * zoom,
                gap_right,
                center + 2 * zoom,
                fill=BACKGROUND,
                outline="",
            )
            for bar in (gap_left, gap_right):
                canvas.create_line(
                    bar, center - 12 * zoom, bar, center + 12 * zoom,
                    fill=INK, width=2,
                )
            if mnemonic == "XIO":
                canvas.create_line(
                    gap_left + 2,
                    center + 12 * zoom,
                    gap_right - 2,
                    center - 12 * zoom,
                    fill=INK,
                    width=1.5,
                )
            address = (
                placed.instruction.operands[0]
                if placed.instruction.operands
                else ""
            )
            canvas.create_text(
                x + width * 0.40,
                center - 40 * zoom,
                text=address,
                anchor="center",
                fill=INK,
                font=self._font(9),
            )
        elif mnemonic in COILS:
            left = x + width * 0.40
            right = left + 24.0 * zoom
            radius_x = 7.5 * zoom
            radius_y = 13.0 * zoom
            # Erase only the wire between the arcs; the wire stays joined to
            # the outside of each arc.
            canvas.create_rectangle(
                left + radius_x - 1.5 * zoom,
                center - 2 * zoom,
                right - radius_x + 1.5 * zoom,
                center + 2 * zoom,
                fill=BACKGROUND,
                outline="",
            )
            canvas.create_arc(
                left - radius_x,
                center - radius_y,
                left + radius_x,
                center + radius_y,
                start=90,
                extent=180,
                style="arc",
                outline=INK,
                width=2,
            )
            canvas.create_arc(
                right - radius_x,
                center - radius_y,
                right + radius_x,
                center + radius_y,
                start=270,
                extent=180,
                style="arc",
                outline=INK,
                width=2,
            )
            label = {"OTL": "L", "OTU": "U"}.get(mnemonic, "")
            if label:
                canvas.create_text(
                    (left + right) / 2,
                    center,
                    text=label,
                    fill=INK,
                    font=self._font(9),
                )
            address = (
                placed.instruction.operands[0]
                if placed.instruction.operands
                else ""
            )
            canvas.create_text(
                (left + right) / 2,
                center - 40 * zoom,
                text=address,
                anchor="center",
                fill=INK,
                font=self._font(9),
            )
        else:
            canvas.create_rectangle(
                x, y, x + width, y + height, fill="#ffffff", outline=INK, width=1
            )
            canvas.create_text(
                x + 5 * zoom,
                y + 4 * zoom,
                text=mnemonic,
                anchor="nw",
                fill=INK,
                font=self._font(10, True),
            )
            for offset, operand in enumerate(placed.instruction.operands[:4]):
                canvas.create_text(
                    x + 5 * zoom,
                    y + (18 + offset * 12) * zoom,
                    text=operand,
                    anchor="nw",
                    fill="#333333",
                    font=self._font(9),
                )


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: ladder_window STATE_JSON")
    if sys.platform == "win32":
        import ctypes

        with contextlib.suppress(Exception):
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
    state_path = Path(sys.argv[1])
    root = tk.Tk()
    LadderWindow(root, state_path)
    root.mainloop()


if __name__ == "__main__":
    main()
