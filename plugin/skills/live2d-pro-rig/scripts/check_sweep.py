"""Measure motion on a one-way input sweep in a fixed camera. No SDK or network used."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any


def unique(fields: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(fields)
    if len(fields) != len(result):
        raise ValueError("duplicate JSON field")
    return result


def scalar(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected a finite number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError("value out of range") from exc
    if not math.isfinite(result):
        raise ValueError("expected a finite number")
    return result


def analyze(row: dict[str, Any]) -> dict[str, Any]:
    axis = row.get("forward")
    if not isinstance(axis, list) or len(axis) != 2:
        raise ValueError("supply the expected forward vector")
    fx, fy = map(scalar, axis)
    length = scalar(math.hypot(fx, fy))
    if not length:
        raise ValueError("forward vector must have nonzero length")
    fx, fy = fx / length, fy / length
    samples = row.get("samples")
    if not isinstance(samples, list) or len(samples) < 3:
        raise ValueError("supply at least three ordered samples")
    points = []
    for sample in samples:
        if not isinstance(sample, list) or len(sample) != 5:
            raise ValueError("expected driver, x, y, skin_x, skin_y")
        points.append(tuple(map(scalar, sample)))
    advance, slip, speeds = [], [], []
    for a, b in zip(points, points[1:]):
        step = scalar(b[0] - a[0])
        if step <= 0:
            raise ValueError("driver must strictly increase within each sweep")
        dx, dy = scalar((b[1] - a[1]) / step), scalar((b[2] - a[2]) / step)
        sx, sy = scalar((b[3] - a[3]) / step), scalar((b[4] - a[4]) / step)
        advance.append(scalar(dx * fx + dy * fy))
        slip.append(scalar(math.hypot(dx - sx, dy - sy)))
        speeds.append((dx, dy))
    turn = [scalar(math.dist(a, b)) for a, b in zip(speeds, speeds[1:])]
    at = max(range(len(turn)), key=turn.__getitem__) + 1
    return {
        "count": len(points),
        "minAdvancePerUnit": min(advance),
        "opposingSteps": [i for i, v in enumerate(advance) if v < 0],
        "peakSlipPerUnit": max(slip),
        "slipStart": max(range(len(slip)), key=slip.__getitem__),
        "peakSlopeChange": turn[at - 1],
        "slopeChangeAt": at,
        "driverAt": points[at][0],
    }


def measure(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("complete") is not True:
        raise ValueError("supply a complete sweep file")
    paths = data.get("paths")
    if not isinstance(paths, list) or not paths:
        raise ValueError("no motion paths")
    reports: dict[str, Any] = {}
    for item in paths:
        key = item.get("id") if isinstance(item, dict) else None
        if not isinstance(key, str) or not key.strip() or key.strip() != key or key in reports:
            raise ValueError("each sweep needs a unique id")
        reports[key] = analyze(item)
    return {"landmarkSamples": sum(v["count"] for v in reports.values()), "paths": reports}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweeps", type=Path, help="JSON input described in references/paired-tests.md")
    args = parser.parse_args()
    try:
        result = measure(json.loads(args.sweeps.read_text(encoding="utf-8-sig"), object_pairs_hook=unique))
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError, OverflowError, RecursionError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
