"""Build diagnostic poses offline. Verify control polarity before applying them."""
from __future__ import annotations

import argparse
import json
import math
import sys
from itertools import product
from pathlib import Path
from typing import Any

AXES = {
    "yaw": "ParamAngleX", "pitch": "ParamAngleY", "roll": "ParamAngleZ",
    "body": "ParamBodyAngleX", "look": "ParamEyeBallX",
    "left": "ParamEyeLOpen", "right": "ParamEyeROpen",
    "open": "ParamMouthOpenY", "form": "ParamMouthForm",
}


def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("Duplicate mapping or inventory entry")
    return obj


def scalar(raw: Any) -> float:
    if type(raw) not in (int, float) or not math.isfinite(raw):
        raise ValueError("Expected a finite number")
    return float(raw)


def build(info: dict[str, Any], mapping: dict[str, str | None]) -> tuple[list, list]:
    if not isinstance(info, dict):
        raise ValueError("Expected a pose inventory object")
    if not isinstance(mapping, dict) or mapping.keys() - AXES.keys():
        raise ValueError("Unknown control role")
    ids = {**AXES, **mapping}
    bounds, defaults = info["bounds"], info["defaults"]
    if not isinstance(bounds, dict) or not isinstance(defaults, dict):
        raise ValueError("Need bounds and defaults from the same model")
    for role, key in mapping.items():
        if key is not None and (not isinstance(key, str) or key not in bounds):
            raise ValueError("Mapped ID not present for " + role)
    enabled = {role: key for role, key in ids.items() if key and key in bounds}
    if len(set(enabled.values())) != len(enabled):
        raise ValueError("Two roles cannot share a parameter in this diagnostic")
    ranges = {}
    for role, key in list(enabled.items()):
        lo, hi = map(scalar, bounds[key])
        if role not in mapping and (key not in defaults or lo == hi):
            del enabled[role]
            continue
        if key not in defaults:
            raise ValueError("Missing default for " + role)
        base = scalar(defaults[key])
        if not lo <= base <= hi or lo >= hi:
            raise ValueError("Bad interval for " + role)
        ranges[role] = (lo, base, hi)

    poses: list[dict[str, float]] = []
    used = set()

    def push(**fractions: float) -> None:
        # Negative fractions point to Min, positive to Max. All unrelated axes
        # in this subset return to their own default at every step.
        # Project a combined test onto supported roles. A rig with yaw and
        # jaw but no smile axis still needs yaw + jaw, in both directions.
        if fractions and not any(role in enabled for role in fractions):
            return
        row = {}
        for role, key in enabled.items():
            low, base, high = ranges[role]
            f = fractions.get(role, 0.0)
            val = base + abs(f) * ((low if f < 0 else high) - base)
            row[key] = max(low, min(high, val))
        identity = tuple(row.values())
        if row and identity not in used:
            used.add(identity)
            poses.append(row)

    push()
    for role in enabled:
        push(**{role: -1.0})
        push(**{role: 1.0})
    for yaw, pitch in product((-1, -0.5, 0, 0.5, 1), repeat=2):
        push(yaw=yaw, pitch=pitch)
    # At a pinned default the usual sampling direction can produce only rest.
    # Probe the available range without assigning a meaning to either endpoint.
    def excursion(role: str, fraction: float) -> float:
        if role in ranges:
            low, base, high = ranges[role]
            if (fraction > 0 and base == high) or (fraction < 0 and base == low):
                return -fraction
        return fraction

    for yaw in (-1, -0.8, 0, 0.8, 1):
        for form, mouth in product((-0.7, 0, 0.7), (0, 0.05, 0.18, 0.55, 1)):
            push(yaw=yaw, form=form, open=excursion("open", mouth))
        for left, right in [(-1, -1), (-1, 0), (0, -1), (-0.5, -0.5)]:
            lids = dict(left=excursion("left", left), right=excursion("right", right))
            push(yaw=yaw, **lids)
            for look in (-1, 1):
                push(yaw=yaw, look=look, **lids)
        for sign in (-1, 1):
            push(yaw=yaw, pitch=0.6, roll=0.7 * sign, body=-0.6 * sign)
        push(yaw=yaw, pitch=-0.6, left=excursion("left", -0.55),
             right=excursion("right", -0.55), form=0.7, open=excursion("open", 0.25))
    if len(poses) < 2:
        raise ValueError("No variable axis. Check the explicit role mapping.")
    # Explicit neutral frame for reuse by players that have no restoration step.
    poses.append(poses[0].copy())
    return poses, sorted(AXES.keys() - enabled.keys())


def main() -> int:
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("inventory", type=Path, help="cubism_pose.py output")
    cmd.add_argument("--map", type=Path, help="Optional object from role to model ID, null disables a role")
    cmd.add_argument("--out", type=Path, required=True, help="New path, never overwrite")
    args = cmd.parse_args()
    try:
        info = json.loads(args.inventory.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        mapping = json.loads(args.map.read_text(encoding="utf-8-sig"), object_pairs_hook=unique) if args.map else {}
        frames, skipped = build(info, mapping)
        with args.out.open("x", encoding="utf-8") as out:
            json.dump(frames, out, ensure_ascii=False, allow_nan=False, indent=2)
        print(f"{len(frames)} poses. Skipped roles: {', '.join(skipped) or 'none'}")
        return 0
    except (ValueError, TypeError, OSError, KeyError, OverflowError, RecursionError) as exc:
        print("No valid new plan. Check input and output path.", type(exc).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
