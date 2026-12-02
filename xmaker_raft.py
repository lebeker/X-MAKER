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
import statistics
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


def hatch_strokes(printed: list[Segment], target_pitch: float) -> list[Segment]:
    long = [seg for seg in printed if seg.length >= 2.0]
    if len(long) < 8:
        raise ValueError("first raft layer has too few long hatch strokes")

    # Directions are undirected: a serpentine hatch alternates travel direction.
    def angle(seg: Segment) -> float:
        return math.atan2(seg.end[1] - seg.start[1], seg.end[0] - seg.start[0]) % math.pi

    winner = max(long, key=lambda seg: sum(
        other.length for other in long
        if abs(math.sin(angle(seg) - angle(other))) < 0.035
    ))
    direction = angle(winner)
    aligned = [seg for seg in long if abs(math.sin(angle(seg) - direction)) < 0.035]
    if sum(seg.length for seg in aligned) < 0.75 * sum(seg.length for seg in printed):
        raise ValueError("first raft layer is not predominantly a parallel hatch")

    nx, ny = -math.sin(direction), math.cos(direction)
    ordered = sorted(aligned, key=lambda seg: nx * (seg.start[0] + seg.end[0]) / 2
                     + ny * (seg.start[1] + seg.end[1]) / 2)
    positions = [nx * (seg.start[0] + seg.end[0]) / 2
                 + ny * (seg.start[1] + seg.end[1]) / 2 for seg in ordered]
    unique = [positions[0]]
    for pos in positions[1:]:
        if pos - unique[-1] > 0.1:
            unique.append(pos)
    gaps = [b - a for a, b in zip(unique, unique[1:]) if 0.1 < b - a < 1.0]
    if len(gaps) < 6:
        raise ValueError("cannot determine the Orca hatch spacing")
    source_pitch = statistics.median(gaps)
    if source_pitch > 0.8 or source_pitch < 0.15:
        raise ValueError(f"unsupported Orca hatch spacing: {source_pitch:.3f} mm")

    # Choose actual source strokes rather than inventing intersections or
    # crossing holes. The nearest stroke is at most half a source pitch away.
    selected: list[Segment] = []
    used: set[int] = set()
    desired = unique[0]
    while desired <= unique[-1] + source_pitch / 2:
        nearest = min(range(len(unique)), key=lambda index: abs(unique[index] - desired))
        if nearest not in used and abs(unique[nearest] - desired) <= source_pitch:
            pos = unique[nearest]
            selected.extend(seg for seg, value in zip(ordered, positions)
                            if abs(value - pos) <= 0.1)
            used.add(nearest)
        desired += target_pitch
    if len(selected) < 4:
        raise ValueError("too few wide raft strokes would remain")
    return selected


def crosshatch_strokes(printed: list[Segment], pitch: float = 1.414) -> list[Segment]:
    """Trace diagonal support over the original dense bed-contact footprint."""
    long = [seg for seg in printed if seg.length >= 2.0]
    def angle(seg: Segment) -> float:
        return math.atan2(seg.end[1] - seg.start[1],
                          seg.end[0] - seg.start[0]) % math.pi

    winner = max(long, key=lambda seg: sum(
        other.length for other in long
        if abs(math.sin(angle(seg) - angle(other))) < 0.035
    ))
    direction = angle(winner)
    aligned = [seg for seg in long if abs(math.sin(
        math.atan2(seg.end[1] - seg.start[1], seg.end[0] - seg.start[0])
        - direction)) < 0.035]
    ux, uy = math.cos(direction), math.sin(direction)
    nx, ny = -uy, ux
    strips = []
    for seg in aligned:
        midpoint = ((seg.start[0] + seg.end[0]) / 2,
                    (seg.start[1] + seg.end[1]) / 2)
        perpendicular = nx * midpoint[0] + ny * midpoint[1]
        a = ux * seg.start[0] + uy * seg.start[1]
        b = ux * seg.end[0] + uy * seg.end[1]
        strips.append((perpendicular, min(a, b), max(a, b)))
    source_gaps = sorted({round(row[0], 3) for row in strips})
    gap = statistics.median(b - a for a, b in zip(source_gaps, source_gaps[1:]))
    if not 0.15 <= gap <= 0.8:
        raise ValueError("could not reconstruct first-layer footprint")

    diagonal = direction + math.pi / 4
    du = (math.cos(diagonal), math.sin(diagonal))
    dn = (-du[1], du[0])
    points = [point for seg in aligned for point in (seg.start, seg.end)]
    u_values = [du[0] * x + du[1] * y for x, y in points]
    s_values = [dn[0] * x + dn[1] * y for x, y in points]

    def inside(x: float, y: float) -> bool:
        s = nx * x + ny * y
        u = ux * x + uy * y
        return any(abs(s - stripe) <= max(0.45, gap * 1.15)
                   and low - 0.15 <= u <= high + 0.15
                   for stripe, low, high in strips)

    output: list[Segment] = []
    scan = min(s_values) + pitch / 2
    while scan <= max(s_values) - pitch / 2:
        step = 0.15
        u = min(u_values) - 1
        start_u: float | None = None
        last_inside = u
        while u <= max(u_values) + 1:
            x, y = dn[0] * scan + du[0] * u, dn[1] * scan + du[1] * u
            if inside(x, y):
                if start_u is None:
                    start_u = u
                last_inside = u
            elif start_u is not None:
                if last_inside - start_u >= 1.0:
                    a = (dn[0] * scan + du[0] * start_u,
                         dn[1] * scan + du[1] * start_u)
                    b = (dn[0] * scan + du[0] * last_inside,
                         dn[1] * scan + du[1] * last_inside)
                    output.append(Segment(a, b, math.dist(a, b), 0))
                start_u = None
            u += step
        scan += pitch
    if len(output) < 4:
        raise ValueError("crosshatch would have too few support strokes")
    return output


def emit_strokes(out: list[str], strokes: list[Segment], *, z: float,
                 flow: float, feed: int, footprint: list[Segment],
                 initial_e: float = 0.0) -> float:
    def near_footprint(point: tuple[float, float]) -> bool:
        px, py = point
        for stroke in footprint:
            ax, ay = stroke.start
            bx, by = stroke.end
            dx, dy = bx - ax, by - ay
            fraction = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy)
                                    / (dx * dx + dy * dy)))
            if math.hypot(px - ax - fraction * dx,
                          py - ay - fraction * dy) <= 0.55:
                return True
        return False

    def safe_connector(start: tuple[float, float], end: tuple[float, float]) -> bool:
        length = math.dist(start, end)
        if length > 4.0:
            return False
        steps = max(1, math.ceil(length / 0.2))
        return all(near_footprint((start[0] + (end[0] - start[0]) * i / steps,
                                   start[1] + (end[1] - start[1]) * i / steps))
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
                f"W0 Z{fmt(z + 0.3)} F6000",
                f"W0 X{fmt(start[0])} Y{fmt(start[1])} F7200",
                f"W0 Z{fmt(z)} F6000",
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
    base = hatch_strokes(first_printed, pitch)
    support = crosshatch_strokes(first_printed)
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

    delta = height - old_z
    second_z = layer_z(second, third) + delta
    third_z = layer_z(third, third_end) + delta
    if abs(second_z - height - 0.3) > 0.05:
        raise ValueError("unexpected second-layer spacing")

    out = lines[:first]
    out.extend([
        ";LAYER_CHANGE", f";Z:{fmt(height)}", f";HEIGHT:{fmt(height)}",
        ";TYPE:SUPPORT-INTERFACE", ";XMAKER_RAFT_BASE: wide hatch",
        "K1 E-6.5 F2100", layer_count, "G92 E0",
    ])
    footprint = [stroke for stroke in first_printed if stroke.length >= 2.0]
    e = emit_strokes(out, base, z=height, flow=extrusion_per_mm,
                     feed=feed, footprint=footprint)
    out.extend([
        f";XMAKER_RAFT_BASE_END: {len(base)} strokes",
        ";LAYER_CHANGE", f";Z:{fmt(second_z)}", layer_height(second, third),
        ";TYPE:SUPPORT", ";XMAKER_RAFT_SUPPORT: diagonal crosshatch",
        f"K1 E{fmt(e - 6.5)} F2100", "G92 E0",
    ])
    out.extend(line for line in lines[second:third]
               if line.startswith(("M104 ", "M109 ", "M140 ", "M190 ", "M204 ")))
    e = emit_strokes(out, support, z=second_z, flow=0.0998,
                     feed=1500, footprint=footprint)
    out.extend([
        f";XMAKER_RAFT_SUPPORT_END: {len(support)} strokes",
        "M106 S255", ";LAYER_CHANGE", f";Z:{fmt(third_z)}",
        layer_height(third, third_end),
        f"K1 E{fmt(e - 6.5)} F2100", "G92 E0",
    ])
    for line in lines[reset + 1:]:
        if line.startswith(";Z:"):
            line = f";Z:{fmt(float(line[3:]) + delta)}"
        elif MOTION.match(line):
            line = re.sub(rf"(?<!\S)Z({NUMBER})", lambda match: f"Z{fmt(float(match.group(1)) + delta)}", line)
        out.append(line)
    return out, (f"Converted raft: {len(base)} wide bed strokes, "
                 f"{len(support)} diagonal support strokes, Z +{fmt(delta)} mm")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    args = parser.parse_args()
    source = args.input.read_text().splitlines()
    converted, message = convert(source)
    target = args.output or args.input
    target.write_text("\n".join(converted) + "\n")
    print(message)


if __name__ == "__main__":
    main()
