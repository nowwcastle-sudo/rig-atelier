"""Build compact Live2D + VBridger diagnostic poses from inventory, .cdi3.json, or .model3.json."""
from __future__ import annotations

import argparse
import json
import math
import os
import stat
import sys
import tempfile
from pathlib import Path, PureWindowsPath
from typing import Any

MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_POSES = 32

AXES: dict[str, str] = {
    "yaw": "ParamAngleX",
    "pitch": "ParamAngleY",
    "roll": "ParamAngleZ",
    "body_x": "ParamBodyAngleX",
    "body_y": "ParamBodyAngleY",
    "body_z": "ParamBodyAngleZ",
    "look_x": "ParamEyeBallX",
    "look_y": "ParamEyeBallY",
    "eye_l": "ParamEyeLOpen",
    "eye_r": "ParamEyeROpen",
    "brow_l": "ParamBrowLY",
    "brow_r": "ParamBrowRY",
    "open": "ParamMouthOpenY",
    "form": "ParamMouthForm",
    "jaw": "ParamJawOpen",
    "pucker": "ParamMouthPucker",
    "funnel": "ParamMouthFunnel",
    "cheek": "ParamCheekPuff",
}

ALIASES: dict[str, str] = {
    "body": "body_x",
    "look": "look_x",
    "left": "eye_l",
    "right": "eye_r",
}

FALLBACK_IDS: dict[str, tuple[str, ...]] = {
    "cheek": ("ParamCheekPuff", "ParamCheek"),
}

DEFAULT_RANGES: dict[str, tuple[float, float, float]] = {
    "ParamAngleX": (-30.0, 0.0, 30.0),
    "ParamAngleY": (-30.0, 0.0, 30.0),
    "ParamAngleZ": (-30.0, 0.0, 30.0),
    "ParamBodyAngleX": (-10.0, 0.0, 10.0),
    "ParamBodyAngleY": (-10.0, 0.0, 10.0),
    "ParamBodyAngleZ": (-10.0, 0.0, 10.0),
    "ParamEyeBallX": (-1.0, 0.0, 1.0),
    "ParamEyeBallY": (-1.0, 0.0, 1.0),
    "ParamEyeLOpen": (0.0, 1.0, 1.0),
    "ParamEyeROpen": (0.0, 1.0, 1.0),
    "ParamBrowLY": (-1.0, 0.0, 1.0),
    "ParamBrowRY": (-1.0, 0.0, 1.0),
    "ParamMouthOpenY": (0.0, 0.0, 1.0),
    "ParamMouthForm": (-1.0, 0.0, 1.0),
    "ParamJawOpen": (0.0, 0.0, 1.0),
    "ParamMouthPucker": (0.0, 0.0, 1.0),
    "ParamMouthFunnel": (0.0, 0.0, 1.0),
    "ParamCheekPuff": (0.0, 0.0, 1.0),
    "ParamCheek": (0.0, 0.0, 1.0),
}


def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError("Duplicate mapping or inventory entry")
        obj[key] = val
    return obj


def finite(raw: str) -> float:
    val = float(raw)
    if not math.isfinite(val):
        raise ValueError("Non-finite JSON number")
    return val


def scalar(raw: Any) -> float:
    if type(raw) not in (int, float) or not math.isfinite(raw):
        raise ValueError("Expected a finite number")
    return float(raw)


def _is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junc = getattr(path, "is_junction", None)
    if callable(is_junc) and is_junc():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    if sys.platform == "win32" or os.name == "nt":
        reparse_tag = getattr(st, "st_reparse_tag", 0)
        mount_tag = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
        symlink_tag = getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C)
        if reparse_tag in (mount_tag, symlink_tag):
            return True
        if not callable(is_junc) and reparse_tag == 0:
            reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
            return bool(getattr(st, "st_file_attributes", 0) & reparse_attr)
    return False


def _check_safe_path(path: Path) -> Path:
    if _is_link(path):
        raise ValueError(f"Symlink or junction is not allowed: {path}")
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"Expected a regular file: {path}")
    return path


def read_json(path: Path) -> dict[str, Any]:
    _check_safe_path(path)
    if os.lstat(path).st_size > MAX_JSON_BYTES:
        raise ValueError(f"JSON file exceeds {MAX_JSON_BYTES} bytes: {path.name}")
    data = json.loads(
        path.read_text(encoding="utf-8-sig"),
        object_pairs_hook=unique,
        parse_constant=finite,
        parse_float=finite,
    )
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path.name}")
    return data


def inside(root: Path, name: str) -> Path:
    if (not isinstance(name, str) or not name or "\x00" in name
            or PureWindowsPath(name).anchor or ":" in name):
        raise ValueError("Reference escapes package root")
    rel = name.replace("\\", "/")
    if rel.startswith("/") or rel.endswith("/"):
        raise ValueError("Reference escapes package root")
    segments = rel.split("/")
    if not segments or any(not p or p in (".", "..") or p != p.rstrip(" ") for p in segments):
        raise ValueError("Invalid relative asset path")
    root_resolved = root.resolve()
    if not root_resolved.is_dir():
        raise ValueError("Missing package root directory")
    current = root_resolved
    for part in segments:
        if not current.is_dir():
            raise ValueError("Missing asset directory")
        if not any(entry.name == part for entry in current.iterdir()):
            raise ValueError(f"Missing or case-mismatched asset: {name}")
        current = current / part
        if _is_link(current):
            raise ValueError(f"Linked asset is not allowed: {name}")
    resolved = current.resolve()
    st = os.lstat(resolved)
    if not resolved.is_relative_to(root_resolved) or not stat.S_ISREG(st.st_mode):
        raise ValueError(f"Asset outside package root or not a file: {name}")
    return resolved


def _synth_inventory(param_ids: list[str], overrides: dict[str, tuple[float, float, float]] | None = None) -> dict[str, Any]:
    bounds: dict[str, list[float]] = {}
    defaults: dict[str, float] = {}
    seen: set[str] = set()
    for pid in param_ids:
        if pid in seen:
            continue
        seen.add(pid)
        lo, base, hi = (overrides or {}).get(pid) or DEFAULT_RANGES.get(pid, (-1.0, 0.0, 1.0))
        bounds[pid] = [lo, hi]
        defaults[pid] = base
    return {"bounds": bounds, "defaults": defaults}


def _collect_cdi3(doc: dict[str, Any], param_ids: list[str], overrides: dict[str, tuple[float, float, float]]) -> None:
    params = doc.get("Parameters")
    if not isinstance(params, list):
        raise ValueError("Invalid DisplayInfo Parameters list")
    for item in params:
        if not isinstance(item, dict) or not isinstance(item.get("Id"), str) or not item["Id"]:
            raise ValueError("Invalid DisplayInfo parameter entry")
        pid = item["Id"]
        param_ids.append(pid)
        if all(k in item for k in ("Min", "Max", "Default")):
            lo, hi, base = scalar(item["Min"]), scalar(item["Max"]), scalar(item["Default"])
            if lo <= base <= hi and lo < hi:
                overrides[pid] = (lo, base, hi)


def load_inventory(path: Path) -> dict[str, Any]:
    doc = read_json(path)
    if "bounds" in doc and "defaults" in doc:
        return doc

    param_ids: list[str] = []
    overrides: dict[str, tuple[float, float, float]] = {}

    if path.name.lower().endswith(".cdi3.json") or ("Parameters" in doc and "FileReferences" not in doc):
        _collect_cdi3(doc, param_ids, overrides)
        return _synth_inventory(param_ids, overrides)

    if path.name.lower().endswith(".model3.json") or "FileReferences" in doc:
        root = path.resolve().parent
        refs = doc.get("FileReferences")
        if not isinstance(refs, dict):
            raise ValueError("Invalid FileReferences in .model3.json")

        if refs.get("DisplayInfo") is not None:
            if not isinstance(refs["DisplayInfo"], str):
                raise ValueError("Invalid DisplayInfo reference")
            _collect_cdi3(read_json(inside(root, refs["DisplayInfo"])), param_ids, overrides)

        groups = doc.get("Groups")
        if groups is not None:
            if not isinstance(groups, list):
                raise ValueError("Invalid Groups list in .model3.json")
            for group in groups:
                if isinstance(group, dict) and group.get("Target") == "Parameter":
                    ids = group.get("Ids", [])
                    if not isinstance(ids, list) or any(not isinstance(x, str) or not x for x in ids):
                        raise ValueError("Invalid Group parameter Ids")
                    param_ids.extend(ids)

        if refs.get("Physics") is not None:
            if not isinstance(refs["Physics"], str):
                raise ValueError("Invalid Physics reference")
            phys = read_json(inside(root, refs["Physics"]))
            settings = phys.get("PhysicsSettings", [])
            if not isinstance(settings, list):
                raise ValueError("Invalid PhysicsSettings list")
            for group in settings:
                if not isinstance(group, dict):
                    raise ValueError("Invalid PhysicsSettings entry")
                inputs = group.get("Input", [])
                if not isinstance(inputs, list):
                    raise ValueError("Invalid Physics Input list")
                for src in inputs:
                    if isinstance(src, dict) and isinstance(src.get("Source"), dict) and isinstance(src["Source"].get("Id"), str):
                        param_ids.append(src["Source"]["Id"])
                outputs = group.get("Output", [])
                if not isinstance(outputs, list):
                    raise ValueError("Invalid Physics Output list")
                for dst in outputs:
                    if isinstance(dst, dict) and isinstance(dst.get("Destination"), dict) and isinstance(dst["Destination"].get("Id"), str):
                        param_ids.append(dst["Destination"]["Id"])

        exps = refs.get("Expressions")
        if exps is not None:
            if not isinstance(exps, list):
                raise ValueError("Invalid Expressions list")
            for exp in exps:
                if not isinstance(exp, dict) or not isinstance(exp.get("File"), str):
                    raise ValueError("Invalid Expression entry")
                exp_doc = read_json(inside(root, exp["File"]))
                exp_params = exp_doc.get("Parameters", [])
                if not isinstance(exp_params, list):
                    raise ValueError("Invalid Expression Parameters list")
                for row in exp_params:
                    if isinstance(row, dict) and isinstance(row.get("Id"), str) and row["Id"]:
                        param_ids.append(row["Id"])

        motions = refs.get("Motions")
        if motions is not None:
            if not isinstance(motions, dict):
                raise ValueError("Invalid Motions map")
            for group_rows in motions.values():
                if not isinstance(group_rows, list):
                    raise ValueError("Invalid Motion group list")
                for m in group_rows:
                    if not isinstance(m, dict) or not isinstance(m.get("File"), str):
                        raise ValueError("Invalid Motion entry")
                    m_doc = read_json(inside(root, m["File"]))
                    curves = m_doc.get("Curves", [])
                    if not isinstance(curves, list):
                        raise ValueError("Invalid Motion Curves list")
                    for curve in curves:
                        if isinstance(curve, dict) and curve.get("Target") == "Parameter" and isinstance(curve.get("Id"), str) and curve["Id"]:
                            param_ids.append(curve["Id"])

        return _synth_inventory(param_ids, overrides)

    raise ValueError("Unsupported input; expected inventory JSON, .cdi3.json, or .model3.json")


def _normalize_mapping(mapping: dict[str, str | None]) -> dict[str, str | None]:
    if not isinstance(mapping, dict):
        raise ValueError("Role mapping must be a JSON object")
    normalized: dict[str, str | None] = {}
    for raw_role, key in mapping.items():
        role = ALIASES.get(raw_role, raw_role)
        if role not in AXES:
            raise ValueError(f"Unknown control role: {raw_role}")
        if role in normalized:
            raise ValueError(f"Conflicting role mapping for {role}")
        normalized[role] = key
    return normalized


def build(info: dict[str, Any], mapping: dict[str, str | None]) -> tuple[list[dict[str, float]], list[str]]:
    if not isinstance(info, dict):
        raise ValueError("Expected a pose inventory object")
    norm_map = _normalize_mapping(mapping)
    bounds, defaults = info.get("bounds"), info.get("defaults")
    if not isinstance(bounds, dict) or not isinstance(defaults, dict):
        raise ValueError("Need bounds and defaults from the same model")

    for role, key in norm_map.items():
        if key is not None and (not isinstance(key, str) or key not in bounds):
            raise ValueError("Mapped ID not present for " + role)

    ids: dict[str, str | None] = dict(AXES)
    for role, candidates in FALLBACK_IDS.items():
        if role not in norm_map:
            for cand in candidates:
                if cand in bounds:
                    ids[role] = cand
                    break
    ids.update(norm_map)

    enabled = {role: key for role, key in ids.items() if key and key in bounds}
    if len(set(enabled.values())) != len(enabled):
        raise ValueError("Two roles cannot share a parameter in this diagnostic")

    ranges: dict[str, tuple[float, float, float]] = {}
    for role, key in list(enabled.items()):
        pair = bounds[key]
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("Bad bounds pair for " + role)
        lo, hi = scalar(pair[0]), scalar(pair[1])
        if role not in norm_map and (key not in defaults or lo == hi):
            del enabled[role]
            continue
        if key not in defaults:
            raise ValueError("Missing default for " + role)
        base = scalar(defaults[key])
        if not lo <= base <= hi or lo >= hi:
            raise ValueError("Bad interval for " + role)
        ranges[role] = (lo, base, hi)

    poses: list[dict[str, float]] = []
    used: set[tuple[float, ...]] = set()

    def push(**fractions: float) -> None:
        if len(poses) >= MAX_POSES - 1:
            return
        if fractions and not any(role in enabled for role in fractions):
            return
        row: dict[str, float] = {}
        for role, key in enabled.items():
            low, base, high = ranges[role]
            f = fractions.get(role, 0.0)
            val = base + abs(f) * ((low if f < 0 else high) - base)
            row[key] = max(low, min(high, val))
        identity = tuple(row.values())
        if row and identity not in used:
            used.add(identity)
            poses.append(row)

    def excursion(role: str, fraction: float) -> float:
        if role in ranges:
            low, base, high = ranges[role]
            if (fraction > 0 and base == high) or (fraction < 0 and base == low):
                return -fraction
        return fraction

    # 1. Neutral baseline
    push()

    # 2. Head XYZ extremes (6)
    for axis in ("yaw", "pitch", "roll"):
        if axis in enabled:
            push(**{axis: -1.0})
            push(**{axis: 1.0})

    # 3. 4 diagonal Yaw x Pitch obliques with opposing Body X/Y/Z
    if "yaw" in enabled and "pitch" in enabled:
        for y in (-1.0, 1.0):
            for p in (-1.0, 1.0):
                push(yaw=y, pitch=p, body_x=-0.7 * y, body_y=0.7 * p, body_z=-0.7 * y * p)

    # 4. Eyes & brows (6)
    if "eye_l" in enabled or "eye_r" in enabled:
        push(eye_l=excursion("eye_l", -1.0), eye_r=excursion("eye_r", -1.0))
        if "eye_l" in enabled:
            push(eye_l=excursion("eye_l", -1.0))
        if "eye_r" in enabled:
            push(eye_r=excursion("eye_r", -1.0))
    if "brow_l" in enabled or "brow_r" in enabled:
        push(brow_l=excursion("brow_l", 1.0), brow_r=excursion("brow_r", 1.0))
        push(brow_l=excursion("brow_l", -1.0), brow_r=excursion("brow_r", -1.0))
        if "brow_l" in enabled and "brow_r" in enabled:
            push(brow_l=excursion("brow_l", 1.0), brow_r=excursion("brow_r", -1.0))

    # 5. Gaze extremes + 2 diagonal gaze-under-head-turn (6)
    if "look_x" in enabled:
        push(look_x=-1.0)
        push(look_x=1.0)
    if "look_y" in enabled:
        push(look_y=-1.0)
        push(look_y=1.0)
    if "look_x" in enabled or "look_y" in enabled:
        push(yaw=-0.8, look_x=1.0, look_y=0.6)
        push(yaw=0.8, look_x=-1.0, look_y=-0.6)

    # 6. Mouth & VBridger ARKit probes
    if "form" in enabled or "open" in enabled:
        push(form=0.8, open=excursion("open", 0.6))
        push(form=-0.8, open=excursion("open", -1.0))
    if "jaw" in enabled or "funnel" in enabled:
        push(jaw=excursion("jaw", 1.0), funnel=excursion("funnel", 1.0), open=excursion("open", 0.8))
    if "pucker" in enabled or "cheek" in enabled:
        push(pucker=excursion("pucker", 1.0), cheek=excursion("cheek", 1.0))

    # 7. Speaking-while-turned L/R obliques
    if "yaw" in enabled and ("open" in enabled or "eye_l" in enabled or "eye_r" in enabled):
        for y in (-1.0, 1.0):
            push(yaw=y, form=0.7, open=excursion("open", 0.5))
            push(yaw=y, pitch=-0.4, open=excursion("open", 1.0),
                 eye_l=excursion("eye_l", -1.0), eye_r=excursion("eye_r", -1.0))

    # 8. Partial-rig fallback: ensure every enabled axis is exercised at least once
    for role, key in enabled.items():
        if len({p[key] for p in poses}) < 2:
            push(**{role: -1.0})
            push(**{role: 1.0})

    if len(poses) < 2:
        raise ValueError("No variable axis. Check the explicit role mapping.")

    # 9. Explicit trailing neutral baseline
    poses.append(poses[0].copy())
    return poses, sorted(AXES.keys() - enabled.keys())


def _write_poses_json(out_path: Path, data: Any, *, force: bool = False) -> None:
    out_dir = out_path.parent
    if not out_dir.is_dir():
        raise ValueError(f"Output directory does not exist: {out_dir}")
    if _is_link(out_path):
        raise ValueError(f"Symlink or junction output target is not allowed: {out_path}")
    if not force:
        with out_path.open("x", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=True, allow_nan=False, indent=2)
        return

    if os.path.lexists(out_path):
        st = os.lstat(out_path)
        if stat.S_ISLNK(st.st_mode) or _is_link(out_path) or not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Cannot overwrite non-regular or linked output target: {out_path}")

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=out_dir,
            prefix=f".{out_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            json.dump(data, handle, ensure_ascii=True, allow_nan=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, out_path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def main() -> int:
    cmd = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cmd.add_argument("inventory", type=Path, help="cubism_pose.py inventory, .cdi3.json, or .model3.json")
    cmd.add_argument("--map", type=Path, help="Optional JSON mapping role names to parameter IDs (null disables a role)")
    cmd.add_argument("--out", type=Path, required=True, help="Output JSON path")
    cmd.add_argument("-f", "--force", action="store_true", help="Overwrite existing --out regular file atomically")
    args = cmd.parse_args()
    try:
        info = load_inventory(args.inventory)
        mapping = read_json(args.map) if args.map else {}
        frames, skipped = build(info, mapping)
        _write_poses_json(args.out, frames, force=args.force)
        print(f"{len(frames)} poses. Skipped roles: {', '.join(skipped) or 'none'}")
        return 0
    except (ValueError, TypeError, OSError, KeyError, OverflowError, RecursionError) as exc:
        print(f"Failed to plan poses ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
