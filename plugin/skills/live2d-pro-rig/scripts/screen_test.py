#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Locate visible excursions in measured yaw sweeps. No automatic aesthetic verdict.

Each complete leg is analyzed from neutral to maximum turn. The source_frame
on every point maps back to playback order. See references/paired-tests.md.
"""
import argparse
import json
import math
import sys

SCHEMA = 1
MAX_CANVAS = 1_000_000
REL_EPS = 1e-9
TOP_KEYS = frozenset({"schema", "width", "height", "fps", "runs"})
RUN_KEYS = frozenset({"id", "samples"})
SAMPLE_KEYS = frozenset({"frame", "turn", "face_width", "head_width",
                         "root_gap", "shadow_gap", "double_edge", "aperture"})
WIDTH_METRICS = ("face_width", "head_width", "face_ratio")
POSITIVE_METRICS = (("root_gap", "positive_gap"), ("shadow_gap", "positive_gap"),
                    ("double_edge", "ghost_edge"))


class InputError(ValueError):
    """Malformed input. The CLI returns status 2."""


def _unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise InputError(f"duplicate key {ascii(key)}")
        obj[key] = value
    return obj


def _reject_constant(name):
    raise InputError(f"non-finite number {name}")


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise InputError(f"non-finite number {text[:24]}")
    return value


def loads(text):
    """Parse JSON without duplicate keys or non-finite floats."""
    try:
        return json.loads(text, object_pairs_hook=_unique_keys,
                          parse_constant=_reject_constant, parse_float=_finite_float)
    except InputError:
        raise
    except (ValueError, RecursionError) as exc:
        raise InputError(f"invalid JSON: {exc}") from None


def _object(value, keys, where):
    if not isinstance(value, dict):
        raise InputError(f"{where}: expected object")
    missing, unknown = keys - set(value), set(value) - keys
    if missing:
        raise InputError(f"{where}: missing field(s) {', '.join(sorted(missing))}")
    if unknown:
        raise InputError(f"{where}: unknown field(s) {', '.join(sorted(map(ascii, unknown)))}")
    return value


def _number(value, where, low, high, integer=False):
    kinds = (int,) if integer else (int, float)
    if isinstance(value, bool) or not isinstance(value, kinds):
        raise InputError(f"{where}: expected {'integer' if integer else 'number'}")
    if not low <= value <= high:
        raise InputError(f"{where}: must be within [{low}, {high}]")
    return value


def split_legs(turns, where):
    """Split the sweep into complete monotone legs, allowing holds."""
    legs, start, sign = [], 0, 0
    for i in range(1, len(turns)):
        step = (turns[i] > turns[i - 1]) - (turns[i] < turns[i - 1])
        if step and sign and step != sign:
            legs.append((start, i - 1, sign))
            start = i - 1
        sign = step or sign
    legs.append((start, len(turns) - 1, sign))
    for first, last, leg_sign in legs:
        span = turns[first:last + 1]
        ends = (0, 1) if leg_sign > 0 else (1, 0)
        if not leg_sign or (span[0], span[-1]) != ends or not any(0 < t < 1 for t in span):
            raise InputError(f"{where}: turn over frames {first}-{last} must move "
                             "monotonically 0->1 or 1->0 through an intermediate value")
    return legs


def validate(doc):
    """Validate every sample before producing any report."""
    _object(doc, TOP_KEYS, "top level")
    if type(doc["schema"]) is not int or doc["schema"] != SCHEMA:
        raise InputError(f"schema: must be {SCHEMA}")
    width = _number(doc["width"], "width", 1, MAX_CANVAS, integer=True)
    height = _number(doc["height"], "height", 1, MAX_CANVAS, integer=True)
    fps = doc["fps"]
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not 0 < fps < math.inf:
        raise InputError("fps: expected a positive finite number")
    reach = width + height
    limits = {"turn": (0, 1), "face_width": (0, width), "head_width": (1, width),
              "root_gap": (-reach, reach), "shadow_gap": (-reach, reach),
              "double_edge": (0, width * height), "aperture": (0, height)}
    runs = doc["runs"]
    if not isinstance(runs, list) or not runs:
        raise InputError("runs: expected a non-empty array")
    seen, checked = set(), []
    for r, run in enumerate(runs):
        where = f"runs[{r}]"
        _object(run, RUN_KEYS, where)
        run_id, samples = run["id"], run["samples"]
        if not isinstance(run_id, str) or not run_id.strip():
            raise InputError(f"{where}.id: expected a non-empty string")
        if run_id in seen:
            raise InputError(f"{where}.id: duplicate run id {ascii(run_id)}")
        seen.add(run_id)
        if not isinstance(samples, list) or len(samples) < 3:
            raise InputError(f"{where}.samples: expected an array of at least 3 samples")
        for i, sample in enumerate(samples):
            at = f"{where}.samples[{i}]"
            _object(sample, SAMPLE_KEYS, at)
            if type(sample["frame"]) is not int or sample["frame"] != i:
                raise InputError(f"{at}.frame: expected {i} (frames contiguous from 0)")
            for key, (low, high) in limits.items():
                _number(sample[key], f"{at}.{key}", low, high)
            if not 0 < sample["face_width"] <= sample["head_width"]:
                raise InputError(f"{at}.face_width: expected a visible face inside the head")
        checked.append((run_id, samples, split_legs([s["turn"] for s in samples], where)))
    return checked


def _rel(delta, base):
    if base == 0:
        return None
    ratio = delta / abs(base)
    return ratio if math.isfinite(ratio) else None


def _beyond(value, bound, above):
    if math.isclose(value, bound, rel_tol=REL_EPS, abs_tol=0.0):
        return False
    return value > bound if above else value < bound


def analyze_leg(samples, first, last, sign):
    """Inspect a complete leg in neutral-to-end order."""
    order = list(range(first, last + 1))
    if sign < 0:
        order.reverse()
    rows = [samples[i] for i in order]
    count = len(rows)
    series = {key: [row[key] for row in rows] for key in SAMPLE_KEYS - {"frame", "turn"}}
    series["face_ratio"] = [row["face_width"] / row["head_width"] for row in rows]

    def point(values, k):
        if not 0 <= k < count:
            return None
        return {"frame": k, "source_frame": order[k], "turn": rows[k]["turn"], "value": values[k]}

    def versus_start(values, k):
        change = values[k] - values[0]
        return {**point(values, k), "change": change, "change_rel": _rel(change, values[0])}

    def finding(kind, metric, values, bound, hits, at):
        excess = abs(values[at] - bound)
        return {"kind": kind, "metric": metric, "bound": bound, "excess": excess,
                "excess_rel": _rel(excess, bound), "count": len(hits),
                "first": point(values, hits[0]), "at": point(values, at),
                "prev": point(values, at - 1), "next": point(values, at + 1)}

    widths, findings = {}, []
    for metric in WIDTH_METRICS:
        values = series[metric]
        by_value = values.__getitem__
        widths[metric] = {
            "start": versus_start(values, 0), "end": versus_start(values, count - 1),
            "peak": versus_start(values, max(range(count), key=by_value)),
            "low": versus_start(values, min(range(count), key=by_value))}
        edges = (values[0], values[-1])
        for kind, bound, pick, above in (("above_endpoints", max(edges), max, True),
                                         ("below_endpoints", min(edges), min, False)):
            hits = [k for k in range(1, count - 1) if _beyond(values[k], bound, above)]
            if hits:
                findings.append(finding(kind, metric, values, bound, hits,
                                        pick(hits, key=by_value)))
    for metric, kind in POSITIVE_METRICS:
        values = series[metric]
        hits = [k for k in range(count) if values[k] > 0]
        if hits:
            findings.append(finding(kind, metric, values, 0, hits,
                                    max(hits, key=values.__getitem__)))
    findings.sort(key=lambda item: item["first"]["frame"])

    aperture = series["aperture"]
    steps = [aperture[k] - aperture[k - 1] for k in range(1, count)]
    to = 1 + max(range(len(steps)), key=lambda j: abs(steps[j]))
    aperture_step = None if steps[to - 1] == 0 else {
        "step": steps[to - 1], "from": point(aperture, to - 1), "to": point(aperture, to),
        "prev": point(aperture, to - 2), "next": point(aperture, to + 1)}
    return {"direction": "out" if sign > 0 else "return", "source_frames": [first, last],
            "samples": count, "widths": widths, "aperture_step": aperture_step,
            "findings": findings}


def build_report(doc):
    """Keep the original run length alongside independent legs."""
    runs = validate(doc)
    return {"schema": SCHEMA, "runs": [
        {"id": run_id, "samples": len(samples),
         "legs": [analyze_leg(samples, *leg) for leg in legs]}
        for run_id, samples, legs in runs]}


def _fail(message):
    text = f"screen_test.py: error: {message}"
    sys.stderr.write(text.encode("ascii", "backslashreplace").decode("ascii") + "\n")
    return 2


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="screen_test.py",
        description="Locate visible regressions in per-frame yaw mask measurements. "
                    "Reports locations only; never passes or fails a model.")
    parser.add_argument("scan", help="scan JSON file (schema 1)")
    args = parser.parse_args(argv)
    try:
        with open(args.scan, encoding="utf-8-sig") as handle:
            report = build_report(loads(handle.read()))
    except InputError as exc:
        return _fail(str(exc))
    except UnicodeDecodeError:
        return _fail("input is not valid UTF-8")
    except OSError as exc:
        return _fail(f"cannot read input: {exc.strerror or exc}")
    sys.stdout.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
