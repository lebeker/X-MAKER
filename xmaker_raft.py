#!/usr/bin/env python3
"""Replace an Orca raft's bed-contact hatch with an X-MAKER-style base.

This deliberately accepts only a dense, parallel first-layer support hatch.
Unknown toolpaths are left untouched instead of guessing at printable moves.
No third-party Python packages are needed.
"""

from __future__ import annotations

import argparse
import math
import re
from dataclasses import dataclass
from pathlib import Path


NUMBER = r"-?(?:\d+(?:\.\d*)?|\.\d+)"
PARAM = re.compile(rf"(?<!\S)([XYZEF])({NUMBER})")
LAYER = re.compile(r"^;LAYER_CHANGE$")
MOTION = re.compile(r"^(?:K1|W0|G0|G1)(?:\s|$)")


@dataclass(frozen=True)
class Segment:
    start: tuple[float, float]
    end: tuple[float, float]
    length: float
    extrusion: float


class Footprint:
    """Raster union of all extruded first-layer paths, including curved paths."""

    def __init__(self, printed: list[Segment], cell: float = 0.2):
        if not printed:
            raise ValueError("first raft layer has no extrusion")
        points = [point for seg in printed for point in (seg.start, seg.end)]
        self.cell = cell
        self.x0 = min(x for x, _ in points) - 1
        self.y0 = min(y for _, y in points) - 1
        self.width = math.ceil((max(x for x, _ in points) - self.x0 + 1) / cell)
        self.height = math.ceil((max(y for _, y in points) - self.y0 + 1) / cell)
        if self.width * self.height > 1_000_000:
            raise ValueError("first raft footprint is too large to rasterize")
        self.bits = bytearray(self.width * self.height)
        for seg in printed:
            steps = max(1, math.ceil(seg.length / (cell / 2)))
            for step in range(steps + 1):
                t = step / steps
                x = seg.start[0] + (seg.end[0] - seg.start[0]) * t
                y = seg.start[1] + (seg.end[1] - seg.start[1]) * t
                ix = math.floor((x - self.x0) / cell)
                iy = math.floor((y - self.y0) / cell)
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        gx, gy = ix + dx, iy + dy
                        if not (0 <= gx < self.width and 0 <= gy < self.height):
                            continue
                        cx = self.x0 + (gx + 0.5) * cell
                        cy = self.y0 + (gy + 0.5) * cell
                        if math.hypot(cx - x, cy - y) <= 0.3:
                            self.bits[gy * self.width + gx] = 1
        self.area = sum(self.bits) * cell * cell
        if self.area < 10:
            raise ValueError("first raft footprint is too small")

    def inside(self, x: float, y: float) -> bool:
        ix = math.floor((x - self.x0) / self.cell)
        iy = math.floor((y - self.y0) / self.cell)
        return (0 <= ix < self.width and 0 <= iy < self.height
                and bool(self.bits[iy * self.width + ix]))

    def hatch(self, angle: float, pitch: float, min_length: float = 1.0) -> list[Segment]:
        ux, uy = math.cos(angle), math.sin(angle)
        nx, ny = -uy, ux
        corners = [(self.x0, self.y0),
                   (self.x0 + self.width * self.cell, self.y0),
                   (self.x0, self.y0 + self.height * self.cell),
                   (self.x0 + self.width * self.cell,
                    self.y0 + self.height * self.cell)]
        along = [ux * x + uy * y for x, y in corners]
        across = [nx * x + ny * y for x, y in corners]
        strokes: list[Segment] = []
        s = min(across) + pitch / 2
        while s <= max(across) - pitch / 2:
            u = min(along)
            start: float | None = None
            last = u
            while u <= max(along):
                x, y = nx * s + ux * u, ny * s + uy * u
                if self.inside(x, y):
                    if start is None:
                        start = u
                    last = u
                elif start is not None and u - last > 0.4:
                    lo, hi = start + 0.25, last - 0.25
                    if hi - lo >= min_length:
                        a = (nx * s + ux * lo, ny * s + uy * lo)
                        b = (nx * s + ux * hi, ny * s + uy * hi)
                        strokes.append(Segment(a, b, math.dist(a, b), 0))
                    start = None
                u += self.cell
            if start is not None:
                lo, hi = start + 0.25, last - 0.25
                if hi - lo >= min_length:
                    a = (nx * s + ux * lo, ny * s + uy * lo)
                    b = (nx * s + ux * hi, ny * s + uy * hi)
                    strokes.append(Segment(a, b, math.dist(a, b), 0))
            s += pitch
        if len(strokes) < 4:
            raise ValueError("raft footprint produced too few hatch strokes")
        if sum(seg.length for seg in strokes) * pitch < self.area * 0.55:
            raise ValueError("raft hatch does not cover enough of the original footprint")
        return strokes


def params(line: str) -> dict[str, float]:
    return {key: float(value) for key, value in PARAM.findall(line)}


def fmt(value: float) -> str:
    return f"{value:.5f}".rstrip("0").rstrip(".")


def segments(lines: list[str]) -> tuple[list[Segment], float | None]:
    x = y = e = None
    printed: list[Segment] = []
    for line in lines:
        if line.startswith("G92 "):
            value = params(line).get("E")
            if value is not None:
                e = value
        if not MOTION.match(line):
            continue
        values = params(line)
        nx, ny, ne = values.get("X", x), values.get("Y", y), values.get("E", e)
        if None not in (x, y, e, nx, ny, ne) and line.startswith(("K1 ", "G1 ")):
            length = math.hypot(nx - x, ny - y)
            extrusion = ne - e
            if length > 0.1 and extrusion > 0:
                printed.append(Segment((x, y), (nx, ny), length, extrusion))
        x, y, e = nx, ny, ne
    return printed, e


def net_filament_movement(lines: list[str]) -> float:
    position = 0.0
    total = 0.0
    for line in lines:
        value = params(line).get("E")
        if value is None:
            continue
        if line.startswith("G92 "):
            position = value
        elif line.startswith(("K1 ", "G1 ")):
            total += value - position
            position = value
    return total


def emit_strokes(out: list[str], strokes: list[Segment], *, z: float,
                 flow: float, feed: int, footprint: Footprint,
                 initial_e: float = 0.0) -> float:
    def safe_connector(start: tuple[float, float], end: tuple[float, float]) -> bool:
        length = math.dist(start, end)
        if length > 4.0:
            return False
        steps = max(1, math.ceil(length / 0.2))
        return all(footprint.inside(start[0] + (end[0] - start[0]) * i / steps,
                                    start[1] + (end[1] - start[1]) * i / steps)
                   for i in range(steps + 1))

    e = initial_e
    current: tuple[float, float] | None = None
    for seg in strokes:
        start, end = seg.start, seg.end
        if current is not None and math.dist(current, end) < math.dist(current, start):
            start, end = end, start
        if current is not None and safe_connector(current, start):
            e += math.dist(current, start) * flow
            out.append(f"K1 X{fmt(start[0])} Y{fmt(start[1])} E{fmt(e)}")
        elif current is None or math.dist(current, start) > 0.01:
            if current is not None:
                out.append(f"K1 E{fmt(e - 6.5)} F2100")
            out.extend([
                f"K1 Z{fmt(z + 0.3)} F6000",
                f"K1 X{fmt(start[0])} Y{fmt(start[1])} F7200",
                f"K1 Z{fmt(z)} F6000",
            ])
            if current is None:
                out.append(f"K1 E{fmt(initial_e + 6.5)} F2100")
                e = initial_e + 6.5
            else:
                out.append(f"K1 E{fmt(e)} F2100")
        e += seg.length * flow
        out.extend([f"K1 F{feed}", f"K1 X{fmt(end[0])} Y{fmt(end[1])} E{fmt(e)}"])
        current = end
    return e


def convert(lines: list[str], *, height: float = 0.4, pitch: float = 1.5,
            extrusion_per_mm: float = 0.26608, feed: int = 600) -> tuple[list[str], str]:
    markers = [index for index, line in enumerate(lines) if LAYER.match(line)]
    if len(markers) < 3:
        return lines, "No Orca raft found; left unchanged"
    first, second = markers[:2]
    first_block = lines[first:second]
    if ";TYPE:Support" not in first_block:
        return lines, "No Orca bed-contact support layer found; left unchanged"
    layer_count = next((line for line in first_block
                        if line.startswith(";LAYER_COUNT:")), None)
    if layer_count is None:
        raise ValueError("Orca raft is missing X-MAKER's LAYER_COUNT marker")
    old_z_text = next((line[3:] for line in first_block if line.startswith(";Z:")), None)
    if old_z_text is None:
        raise ValueError("first raft layer has no Z marker")
    old_z = float(old_z_text)
    if not (0.1 <= old_z < height):
        raise ValueError(f"unexpected first raft height: {old_z} mm")

    # Include the startup moves to recover the correct absolute E position.
    # Only first-layer strokes count; startup purge is before the first marker.
    first_printed, terminal_e = segments(lines[:second])
    start_printed, _ = segments(lines[:first])
    first_printed = first_printed[len(start_printed):]
    if terminal_e is None or not first_printed:
        raise ValueError("first raft layer has no usable extrusion")
    footprint = Footprint(first_printed)
    base = footprint.hatch(math.pi / 2, pitch)
    support = footprint.hatch(math.pi / 4, 1.414)
    third = markers[2]
    third_end = markers[3] if len(markers) > 3 else len(lines)
    reset = next((index for index in range(third, third_end)
                  if lines[index] == "G92 E0"), None)
    if reset is None or not any("WIPE_END" in line for line in lines[third:reset]):
        raise ValueError("third layer has no expected wipe/reset boundary")

    def layer_z(index: int, end: int) -> float:
        return float(next(line[3:] for line in lines[index:end] if line.startswith(";Z:")))

    def layer_height(index: int, end: int) -> str:
        return next(line for line in lines[index:end] if line.startswith(";HEIGHT:"))

    original_second_z = layer_z(second, third)
    original_third_z = layer_z(third, third_end)
    original_third_gap = original_third_z - original_second_z
    if not 0.15 <= original_third_gap <= 0.4:
        raise ValueError("unexpected third-layer spacing")
    second_z = height + 0.3
    third_z = second_z + original_third_gap
    later_shift = third_z - original_third_z

    out = lines[:first].copy()
    # The verified moving coin and both stock PLA examples use a 50 C bed.
    # Orca's 60 C wait can keep the printer in its reported "printing" state
    # before any purge or raft move. Use the native PLA raft startup target.
    for command in ("M140", "M190"):
        positions = [i for i, line in enumerate(out)
                     if re.fullmatch(rf"{command} S{NUMBER}", line)]
        if len(positions) != 1:
            raise ValueError(f"expected one startup {command} bed command")
        out[positions[0]] = f"{command} S50"
    out.extend([
        ";LAYER_CHANGE", f";Z:{fmt(height)}", f";HEIGHT:{fmt(height)}",
        ";BEFORE_LAYER_CHANGE", f";{fmt(height)}", ";G92 E0", "",
        "K1 E-6.5 F2100", layer_count, "G92 E0",
        ";AFTER_LAYER_CHANGE", f";{fmt(height)}",
        ";_SET_FAN_SPEED_CHANGING_LAYER",
    ])
    out.extend(line for line in first_block if line.startswith("M204 "))
    out.append(";TYPE:Support")
    original_width = next((line for line in first_block
                           if line.startswith(";WIDTH:")), None)
    if original_width is not None:
        out.append(original_width)
    e = emit_strokes(out, base, z=height, flow=extrusion_per_mm,
                     feed=feed, footprint=footprint)
    out.extend([
        ";LAYER_CHANGE", f";Z:{fmt(second_z)}", ";HEIGHT:0.3",
        ";BEFORE_LAYER_CHANGE", f";{fmt(second_z)}", ";G92 E0", "",
        f"K1 E{fmt(e - 6.5)} F2100", "G92 E0",
        ";AFTER_LAYER_CHANGE", f";{fmt(second_z)}",
        ";_SET_FAN_SPEED_CHANGING_LAYER",
    ])
    out.extend(line for line in lines[second:third]
               if line.startswith(("M104 ", "M109 ", "M140 ", "M190 ", "M204 ")))
    e = emit_strokes(out, support, z=second_z, flow=0.0998,
                     feed=1500, footprint=footprint)
    out.extend([
        "M106 S255", ";LAYER_CHANGE", f";Z:{fmt(third_z)}",
        layer_height(third, third_end),
        ";BEFORE_LAYER_CHANGE", f";{fmt(third_z)}", ";G92 E0", "",
        f"K1 E{fmt(e - 6.5)} F2100", "G92 E0",
    ])
    for line in lines[reset + 1:]:
        if line.startswith(";Z:"):
            line = f";Z:{fmt(float(line[3:]) + later_shift)}"
        elif re.fullmatch(rf";{NUMBER}", line):
            line = f";{fmt(float(line[1:]) + later_shift)}"
        elif MOTION.match(line):
            line = re.sub(rf"(?<!\S)Z({NUMBER})", lambda match: f"Z{fmt(float(match.group(1)) + later_shift)}", line)
        out.append(line)
    filament_delta = net_filament_movement(out) - net_filament_movement(lines)
    for index, line in enumerate(out[:first]):
        if line.startswith(";Filament used:"):
            old = int(line.split(":", 1)[1])
            out[index] = f";Filament used:{max(0, round(old + filament_delta))}"
        elif line.startswith(";Volume used:"):
            old = int(line.split(":", 1)[1])
            out[index] = f";Volume used:{max(0, round(old + filament_delta * 2.405))}"
    return out, (f"Converted raft (50 C first-layer bed wait): {len(base)} wide bed strokes, "
                 f"{len(support)} diagonal support strokes, "
                 f"later layers Z +{fmt(later_shift)} mm")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    args = parser.parse_args()
    raw_source = args.input.read_bytes()
    source = raw_source.decode("ascii").splitlines()
    converted, message = convert(source)
    target = args.output or args.input
    if converted == source:
        target.write_bytes(raw_source)
    else:
        first = source.index(";LAYER_CHANGE")
        marker = re.search(rb"(?m)^;LAYER_CHANGE(?:\r?\n|$)", raw_source)
        if marker is None:
            raise ValueError("could not locate first layer in source bytes")
        # Preserve the image, header, blank lines, and their exact line endings.
        # Change only the usage estimates and the native PLA bed startup target.
        prefix = raw_source[:marker.start()]
        for key in (";Filament used:", ";Volume used:", "M140 S", "M190 S"):
            updated = next((line for line in converted[:first]
                            if line.startswith(key)), None)
            if updated is not None:
                pattern = rb"(?m)^" + re.escape(key.encode()) + rb"[^\r\n]*"
                prefix, count = re.subn(pattern, updated.encode(), prefix, count=1)
                if count != 1:
                    raise ValueError(f"missing {key} in original header")
        eol = b"\r\n" if raw_source.count(b"\r\n") > raw_source.count(b"\n") / 2 else b"\n"
        body = eol.join(line.encode("ascii") for line in converted[first:]) + eol
        target.write_bytes(prefix + body)
    print(message)


if __name__ == "__main__":
    main()
