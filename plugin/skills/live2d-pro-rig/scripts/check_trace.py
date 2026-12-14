"""Report time-aware changes in exported parameter samples. No model or network access."""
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


def number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where} must be numeric")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError(f"{where} exceeds the floating point range") from exc
    if not math.isfinite(result):
        raise ValueError(f"{where} is not finite")
    return result


def labels(values: Any) -> list[str]:
    if not isinstance(values, list) or not values:
        raise ValueError("expected at least one field")
    if any(not isinstance(k, str) or not k or k != k.strip() for k in values):
        raise ValueError("each field needs a nonempty name with no surrounding spaces")
    if len(values) != len(set(values)):
        raise ValueError("duplicate field")
    return values


def measure(data: dict[str, Any], select: list[str] | None = None) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("complete") is not True:
        raise ValueError("supply a completed trace object")
    fields = labels(data.get("fields"))
    names = fields if select is None else labels(select)
    unknown = set(names) - set(fields)
    if unknown:
        raise ValueError(f"unknown fields {sorted(unknown)}")
    sequence = data.get("sequence")
    if not isinstance(sequence, list) or not sequence:
        raise ValueError("missing sequence")
    result: dict[str, Any] = {"samples": 0, "segments": {}}
    for segment in sequence:
        key = segment.get("id") if isinstance(segment, dict) else None
        if not isinstance(key, str) or not key.strip() or key != key.strip():
            raise ValueError("invalid segment id")
        if key in result["segments"]:
            raise ValueError(f"{key} is not unique")
        rows = segment.get("samples")
        if not isinstance(rows, list) or len(rows) < 2:
            raise ValueError(f"{key} needs at least two samples")
        points = []
        for i, row in enumerate(rows):
            if not isinstance(row, list) or len(row) != len(fields) + 1:
                raise ValueError(f"{key} sample {i} has the wrong width")
            points.append([number(x, f"{key} sample {i}") for x in row])
        times = [row[0] for row in points]
        gaps = [number(b - a, key) for a, b in zip(times, times[1:])]
        if min(gaps) <= 0:
            raise ValueError(f"{key} timestamps must increase strictly")
        stats: dict[str, Any] = {}
        for name in names:
            index = fields.index(name) + 1
            values = [p[index] for p in points]
            steps = [number(b - a, key) for a, b in zip(values, values[1:])]
            rates = [number(d / dt, key) for d, dt in zip(steps, gaps)]
            changes = [1 if d > 0 else -1 for d in steps if d]
            record = {
                "min": min(values), "max": max(values),
                "first": values[0], "last": values[-1],
                "reversals": sum(a != b for a, b in zip(changes, changes[1:])),
            }
            for label, series in (("peakStep", steps), ("peakPerSecond", rates)):
                j = max(range(len(series)), key=lambda k: abs(series[k]))
                record[label] = {"from": j, "to": j + 1, "time": times[j + 1],
                                 "dt": gaps[j], "signed": series[j]}
            stats[name] = record
        result["segments"][key] = {
            "samples": len(points), "elapsed": number(times[-1] - times[0], key),
            "minGap": min(gaps), "maxGap": max(gaps), "fields": stats,
        }
        result["samples"] += len(rows)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="JSON trace with seconds then parameter values")
    parser.add_argument("--field", action="append", help="report this exact field (repeatable)")
    args = parser.parse_args()
    try:
        raw = json.loads(args.trace.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        result = measure(raw, args.field)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
