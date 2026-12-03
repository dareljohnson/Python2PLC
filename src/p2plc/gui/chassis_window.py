"""A native, movable 3D I/O chassis window driven by the Flet simulator.

The window is a separate Tk process, so it is a real OS window that can be moved
anywhere. It reads a JSON state file the Flet app writes after every refresh and
writes one JSON file per command into a spool directory. There is no socket and
no network service; the two processes share a temporary directory.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import sys
import time
import tkinter as tk
from collections.abc import Iterable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

Vec3 = tuple[float, float, float]


@dataclass(frozen=True, slots=True)
class Tag:
    path: str
    name: str
    kind: str | None
    channel: int | None
    is_bool: bool
    value: object
    doc: str | None


@dataclass(frozen=True, slots=True)
class State:
    ready: bool
    running: bool
    scan: int
    status: str
    fault: str | None
    inputs: tuple[Tag, ...]
    outputs: tuple[Tag, ...]


def state_from_json(value: object) -> State:
    data = value if isinstance(value, dict) else {}
    tags: dict[str, tuple[Tag, ...]] = {}
    for key in ("inputs", "outputs"):
        raw = data.get(key)
        parsed: list[Tag] = []
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                path = item.get("path")
                if not isinstance(path, str):
                    continue
                parsed.append(
                    Tag(
                        path=path,
                        name=str(item.get("name", path)),
                        kind=(
                            str(item["kind"])
                            if item.get("kind") is not None
                            else None
                        ),
                        channel=(
                            int(item["channel"])
                            if isinstance(item.get("channel"), int)
                            else None
                        ),
                        is_bool=bool(item.get("is_bool", False)),
                        value=item.get("value"),
                        doc=(
                            str(item["doc"])
                            if item.get("doc") is not None
                            else None
                        ),
                    )
                )
        tags[key] = tuple(parsed)
    return State(
        ready=bool(data.get("ready", False)),
        running=bool(data.get("running", False)),
        scan=int(data.get("scan", 0) or 0),
        status=str(data.get("status", "")),
        fault=(str(data["fault"]) if data.get("fault") else None),
        inputs=tags["inputs"],
        outputs=tags["outputs"],
    )


@dataclass(frozen=True, slots=True)
class Face:
    points: tuple[Vec3, ...]
    fill: str
    outline: str = "#11151a"
    layer: int = 0


@dataclass(frozen=True, slots=True)
class Pad:
    tag: Tag
    x: float
    y: float
    z: float
    size: float
    is_input: bool
    on: bool


def _ordered(tags: Iterable[Tag]) -> tuple[Tag, ...]:
    return tuple(
        sorted(
            tags,
            key=lambda tag: (
                tag.channel is None,
                tag.channel if tag.channel is not None else 0,
                tag.name,
            ),
        )
    )


def pads_for(state: State) -> tuple[Pad, ...]:
    pads: list[Pad] = []
    for row, tags, is_input in (
        (-1.55, _ordered(state.inputs), True),
        (1.55, _ordered(state.outputs), False),
    ):
        count = len(tags)
        for index, tag in enumerate(tags):
            x = 0.0 if count == 1 else -4.4 + 8.8 * index / (count - 1)
            pads.append(
                Pad(
                    tag=tag,
                    x=x,
                    y=row,
                    z=1.72,
                    size=0.36,
                    is_input=is_input,
                    on=bool(tag.value) if tag.is_bool else False,
                )
            )
    return tuple(pads)


def _box(
    x: float,
    y: float,
    z: float,
    width: float,
    depth: float,
    height: float,
    top: str,
    side: str,
    front: str,
    layer: int = 0,
) -> list[Face]:
    x0, x1 = x - width / 2, x + width / 2
    y0, y1 = y - depth / 2, y + depth / 2
    z0, z1 = z, z + height
    a = (x0, y0, z1)
    b = (x1, y0, z1)
    c = (x1, y1, z1)
    d = (x0, y1, z1)
    e = (x0, y0, z0)
    f = (x1, y0, z0)
    g = (x1, y1, z0)
    h = (x0, y1, z0)
    return [
        Face((a, b, c, d), top, layer=layer),
        Face((e, f, b, a), front, layer=layer),
        Face((f, g, c, b), side, layer=layer),
        Face((h, g, f, e), front, layer=layer),
        Face((a, d, h, e), side, layer=layer),
    ]


def scene_faces(pads: tuple[Pad, ...]) -> tuple[Face, ...]:
    faces: list[Face] = []
    faces.extend(_box(0, 0, 0, 11.0, 6.4, 1.25, "#454d58", "#22282f", "#2b323a"))
    faces.extend(
        _box(
            0, -1.55, 1.25, 9.4, 1.2, 0.1, "#151a20", "#101419", "#181d23", 1
        )
    )
    faces.extend(
        _box(
            0, 1.55, 1.25, 9.4, 1.2, 0.1, "#151a20", "#101419", "#181d23", 1
        )
    )
    for pad in pads:
        if pad.is_input:
            top = "#2f6ea8" if pad.on else "#59616b"
            side = "#17364f" if pad.on else "#3a4149"
        elif pad.tag.is_bool:
            top = "#3fbf78" if pad.on else "#59616b"
            side = "#1d5b37" if pad.on else "#3a4149"
        else:
            top = "#d3a146"
            side = "#7b5a20"
        faces.extend(
            _box(
                pad.x,
                pad.y,
                pad.z,
                pad.size,
                pad.size,
                0.24,
                top,
                side,
                side,
                2,
            )
        )
    return tuple(faces)


@dataclass
class Camera:
    yaw: float = -0.68
    pitch: float = 0.52
    distance: float = 16.0

    def basis(self) -> tuple[Vec3, Vec3, Vec3, Vec3]:
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        cy, sy = math.cos(self.yaw), math.sin(self.yaw)
        position = (
            self.distance * cy * cp,
            self.distance * sy * cp,
            self.distance * sp,
        )
        forward = _normalise((-position[0], -position[1], -position[2]))
        right = _normalise(_cross(forward, (0.0, 0.0, 1.0)))
        up = _cross(right, forward)
        return position, right, up, forward

    def project(
        self, point: Vec3, width: float, height: float
    ) -> tuple[float, float, float] | None:
        position, right, up, forward = self.basis()
        delta = (
            point[0] - position[0],
            point[1] - position[1],
            point[2] - position[2],
        )
        depth = _dot(delta, forward)
        if depth <= 0.4:
            return None
        focal = 1.4 * min(width, height)
        x = _dot(delta, right)
        y = _dot(delta, up)
        return (
            width / 2.0 + focal * x / depth,
            height / 2.0 - focal * y / depth,
            depth,
        )


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _normalise(value: Vec3) -> Vec3:
    length = math.sqrt(_dot(value, value)) or 1.0
    return (value[0] / length, value[1] / length, value[2] / length)


class ChassisWindow:
    """The Tk window, its camera and its file spool."""

    def __init__(self, root: tk.Tk, state_path: Path, command_dir: Path) -> None:
        self.root = root
        self.state_path = state_path
        self.command_dir = command_dir
        self.camera = Camera()
        self.state = State(False, False, 0, "Waiting for Python2PLC…", None, (), ())
        self.pads: tuple[Pad, ...] = ()
        self.projected: dict[str, tuple[float, float, float]] = {}
        self.drag: tuple[int, int, float, float] | None = None
        self.drag_moved = False
        self.hover: str | None = None
        self.counter = 0
        self.last_mtime = 0.0

        root.title("Python2PLC · 3D I/O Chassis")
        root.geometry("1000x640+40+40")
        root.minsize(700, 480)
        root.configure(bg="#0b0d10")
        header = tk.Frame(root, bg="#0b0d10", padx=18, pady=12)
        header.pack(fill="x")
        tk.Label(
            header,
            text="Python2PLC  ·  3D I/O Chassis",
            fg="#e7edf4",
            bg="#0b0d10",
            font=("Segoe UI", 15, "bold"),
        ).pack(side="left")
        self.status = tk.Label(
            header,
            text="Waiting for Python2PLC…",
            fg="#8a96a3",
            bg="#0b0d10",
            font=("Segoe UI", 10),
            anchor="e",
            justify="right",
            wraplength=640,
        )
        self.status.pack(side="right", fill="x", expand=True, padx=(20, 0))
        self.canvas = tk.Canvas(
            root,
            bg="#0b0d10",
            highlightthickness=0,
            cursor="hand2",
        )
        footer = tk.Frame(root, bg="#0b0d10", padx=18, pady=14)
        footer.pack(side="bottom", fill="x")
        self.buttons: dict[str, tk.Button] = {}
        for label, action in (
            ("Start", "start"),
            ("Step", "step"),
            ("Run", "run"),
            ("Reset", "reset"),
        ):
            button = tk.Button(
                footer,
                text=label,
                command=partial(self.send, action),
                bg="#1b2128",
                fg="#e7edf4",
                activebackground="#27313b",
                activeforeground="#ffffff",
                relief="flat",
                padx=14,
                pady=5,
                font=("Segoe UI", 10, "bold"),
            )
            button.pack(side="left", padx=(0, 8))
            self.buttons[action] = button
        self.scan = tk.Label(
            footer,
            text="scan 0",
            fg="#8a96a3",
            bg="#0b0d10",
            font=("Consolas", 10),
        )
        self.scan.pack(side="left", padx=(8, 0))
        self.hint = tk.Label(
            footer,
            text="Drag to orbit · wheel to zoom · click a blue input pad",
            fg="#66717d",
            bg="#0b0d10",
            font=("Segoe UI", 9),
        )
        self.hint.pack(side="right")
        self.canvas.pack(side="top", fill="both", expand=True)

        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Motion>", self._hover)
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        self.root.after(80, self._poll)

    def send(self, action: str, path: str | None = None) -> None:
        self.counter += 1
        command: dict[str, object] = {"action": action}
        if path is not None:
            command["path"] = path
        target = self.command_dir / f"{time.time_ns()}_{self.counter}.json"
        temporary = target.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(command), encoding="utf-8")
            os.replace(temporary, target)
        except OSError:
            return

    def _poll(self) -> None:
        try:
            mtime = self.state_path.stat().st_mtime
        except OSError:
            mtime = 0.0
        if mtime != self.last_mtime:
            self.last_mtime = mtime
            with contextlib.suppress(OSError, json.JSONDecodeError):
                self.load(json.loads(self.state_path.read_text(encoding="utf-8")))
        self.root.after(80, self._poll)

    def load(self, value: object) -> None:
        self.state = state_from_json(value)
        self.pads = pads_for(self.state)
        text = self.state.fault or self.state.status or "Ready."
        if len(text) > 72:
            text = text[:69] + "…"
        self.status.configure(
            text=text,
            fg="#ff5d5d" if self.state.fault else "#8a96a3",
        )
        self.scan.configure(text=f"scan {self.state.scan}")
        if self.hover is not None:
            for pad in self.pads:
                if pad.tag.path == self.hover:
                    self.hint.configure(
                        text=f"{pad.tag.name} ({pad.tag.kind} {pad.tag.channel}) = {pad.tag.value}"
                    )
                    break
        for action, label in (
            ("start", "Start"),
            ("step", "Step"),
            ("run", "Pause" if self.state.running else "Run"),
            ("reset", "Reset"),
        ):
            self.buttons[action].configure(
                text=label,
                state=(
                    "normal"
                    if action == "start" or self.state.ready
                    else "disabled"
                ),
            )
        self.draw()

    def draw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        width = max(1, canvas.winfo_width())
        height = max(1, canvas.winfo_height())
        self.projected = {}
        faces = scene_faces(self.pads)
        rendered: list[tuple[float, list[tuple[float, float]], Face]] = []
        for face in faces:
            points: list[tuple[float, float]] = []
            depths: list[float] = []
            for point in face.points:
                projected = self.camera.project(point, width, height)
                if projected is None:
                    break
                points.append((projected[0], projected[1]))
                depths.append(projected[2])
            if len(points) != len(face.points):
                continue
            rendered.append((sum(depths) / len(depths), points, face))
        rendered.sort(key=lambda item: (item[2].layer, -item[0]))
        for _depth, points, face in rendered:
            canvas.create_polygon(
                *[coordinate for point in points for coordinate in point],
                fill=face.fill,
                outline=face.outline,
                width=1,
            )

        for pad in self.pads:
            projected = self.camera.project((pad.x, pad.y, pad.z + 0.25), width, height)
            if projected is None:
                continue
            x, y, depth = projected
            self.projected[pad.tag.path] = projected
            radius = max(2.0, min(6.0, 60.0 / depth))
            if pad.tag.is_bool:
                colour = (
                    "#4ea1ff"
                    if pad.is_input and pad.on
                    else "#45d483"
                    if not pad.is_input and pad.on
                    else "#11151a"
                )
                if pad.on or pad.is_input:
                    canvas.create_oval(
                        x - radius,
                        y - radius,
                        x + radius,
                        y + radius,
                        fill=colour,
                        outline="",
                    )
            label = (
                f"{pad.tag.kind} {pad.tag.channel}"
                if pad.tag.kind is not None and pad.tag.channel is not None
                else pad.tag.name
            )
            value = (
                ""
                if pad.tag.is_bool
                else f" {pad.tag.value}"
            )
            canvas.create_text(
                x,
                y + 16,
                text=label + value,
                fill="#aeb9c5" if self.hover == pad.tag.path else "#8793a0",
                font=("Consolas", 8),
                anchor="n",
            )

        font = ("Consolas", 9)
        front = self.camera.project((0.0, -3.21, 0.62), width, height)
        if front is not None:
            canvas.create_text(
                front[0],
                front[1],
                text="Python2PLC  ·  I/O CHASSIS",
                fill="#9aa6b2",
                font=font,
            )
        power = self.camera.project((-4.7, -3.21, 0.94), width, height)
        if power is not None:
            canvas.create_oval(
                power[0] - 4,
                power[1] - 4,
                power[0] + 4,
                power[1] + 4,
                fill="#45d483",
                outline="",
            )
        if not self.state.ready:
            canvas.create_text(
                width / 2,
                height - 28,
                text="Start the simulation in Python2PLC.",
                fill="#8a96a3",
                font=("Segoe UI", 10),
            )

    def _press(self, event: tk.Event) -> None:
        self.drag = (event.x, event.y, self.camera.yaw, self.camera.pitch)
        self.drag_moved = False

    def _motion(self, event: tk.Event) -> None:
        if self.drag is None:
            return
        x, y, yaw, pitch = self.drag
        if abs(event.x - x) + abs(event.y - y) > 3:
            self.drag_moved = True
        self.camera.yaw = yaw + (event.x - x) * 0.008
        self.camera.pitch = max(
            0.12, min(1.25, pitch - (event.y - y) * 0.008)
        )
        self.draw()

    def _release(self, event: tk.Event) -> None:
        drag, moved = self.drag, self.drag_moved
        self.drag = None
        if drag is None or moved:
            return
        nearest: tuple[float, str] | None = None
        for pad in self.pads:
            if not (pad.is_input and pad.tag.is_bool):
                continue
            projected = self.projected.get(pad.tag.path)
            if projected is None:
                continue
            distance = math.hypot(event.x - projected[0], event.y - projected[1])
            if distance <= 18 and (nearest is None or distance < nearest[0]):
                nearest = (distance, pad.tag.path)
        if nearest is not None:
            self.send("toggle", nearest[1])

    def _hover(self, event: tk.Event) -> None:
        hover: str | None = None
        if self.drag is None:
            for pad in self.pads:
                projected = self.projected.get(pad.tag.path)
                if projected is None:
                    continue
                if math.hypot(event.x - projected[0], event.y - projected[1]) <= 18:
                    hover = pad.tag.path
                    self.hint.configure(
                        text=f"{pad.tag.name} ({pad.tag.kind} {pad.tag.channel}) = {pad.tag.value}"
                    )
                    break
        if hover != self.hover:
            self.hover = hover
            if hover is None:
                self.hint.configure(
                    text="Drag to orbit · wheel to zoom · click a blue input pad"
                )
            self.draw()

    def _wheel(self, event: tk.Event) -> None:
        self.camera.distance = max(
            10.0, min(34.0, self.camera.distance - event.delta * 0.01)
        )
        self.draw()


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: chassis_window STATE_JSON COMMAND_DIR")
    if sys.platform == "win32":
        import ctypes

        with contextlib.suppress(Exception):
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
    state_path = Path(sys.argv[1])
    command_dir = Path(sys.argv[2])
    command_dir.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    ChassisWindow(root, state_path, command_dir)
    root.mainloop()


if __name__ == "__main__":
    main()
