"""Audit a Live2D Cubism .model3.json package, .moc3 binary, VTS profile, and VBridger coverage."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import stat
import struct
import sys
from collections import defaultdict
from pathlib import Path, PureWindowsPath
from typing import Any

Data = dict[str, Any]
FADE_FIELDS = ("FadeInTime", "FadeOutTime")
MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_MOC3_BYTES = 128 * 1024 * 1024

MOC3_VERSIONS = {
    1: "3.00",
    2: "3.03",
    3: "4.00",
    4: "4.02",
    5: "5.00+",
}

VBRIDGER_CORE_AXES: tuple[tuple[str, ...], ...] = (
    ("ParamMouthPucker",),
    ("ParamJawOpen",),
    ("ParamCheekPuff", "ParamCheek"),
    ("ParamMouthFunnel",),
    ("ParamMouthShrug",),
    ("ParamBrowLY",),
    ("ParamBrowRY",),
    ("ParamEyeBallX",),
    ("ParamEyeBallY",),
    ("ParamAngleX",),
    ("ParamAngleY",),
    ("ParamAngleZ",),
)


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junc = getattr(path, "is_junction", None)
    if callable(is_junc) and is_junc():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    reparse_tag = getattr(st, "st_reparse_tag", 0)
    mount_tag = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
    symlink_tag = getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C)
    if reparse_tag and reparse_tag in (mount_tag, symlink_tag):
        return True
    if not callable(is_junc) and sys.platform == "win32":
        reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
        return bool(getattr(st, "st_file_attributes", 0) & reparse_attr)
    return False


def _check_no_link_ancestors(path: Path) -> None:
    abs_path = Path(os.path.abspath(path))
    for ancestor in (abs_path, *abs_path.parents):
        if sys.platform == "darwin" and str(ancestor) in ("/var", "/tmp", "/etc"):
            continue
        if _is_link_or_junction(ancestor):
            raise ValueError(f"Symlink or junction path is not allowed: {ancestor.name or ancestor}")


def _validate_regular_non_link(path: Path) -> None:
    _check_no_link_ancestors(path)
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"Path is not a regular file: {path.name}")


def unique(pairs: list[tuple[str, Any]]) -> Data:
    result: Data = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def finite(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite JSON number")
    return result


def read(path: Path) -> Data:
    _validate_regular_non_link(path)
    with path.open("rb") as stream:
        raw = stream.read(MAX_JSON_BYTES + 1)
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError(f"JSON file exceeds {MAX_JSON_BYTES // (1024 * 1024)} MB limit")
    value = json.loads(
        raw.decode("utf-8-sig"),
        object_pairs_hook=unique,
        parse_constant=finite,
        parse_float=finite,
    )
    if not isinstance(value, dict):
        raise ValueError("JSON root must be an object")
    return value


def inside(root: Path, name: str) -> Path:
    if (not isinstance(name, str) or not name or "\x00" in name
            or PureWindowsPath(name).anchor or ":" in name):
        raise ValueError("Reference outside model package")
    rel = name.replace("\\", "/")
    if rel.startswith("/") or rel.endswith("/"):
        raise ValueError("Reference outside model package")
    segments = rel.split("/")
    if ".." in segments or any(t != t.rstrip(" ") for t in segments):
        raise ValueError("Parent directory traversal or trailing space in reference")
    parts = Path(rel).parts
    if not parts:
        raise ValueError("Empty reference path")
    _check_no_link_ancestors(root)
    current = root
    for part in parts:
        if not current.is_dir():
            raise ValueError("Invalid directory component in reference")
        if not any(entry.name == part for entry in current.iterdir()):
            raise ValueError("Path case mismatch or missing reference")
        current = current / part
        if _is_link_or_junction(current):
            raise ValueError("Linked or junction asset is not allowed")
    root_resolved = root.resolve()
    path = current.resolve()
    if not path.is_relative_to(root_resolved) or not path.is_file():
        raise ValueError("Missing file or reference outside model package")
    return path


def signature(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def png_size(path: Path) -> list[int]:
    _validate_regular_non_link(path)
    with path.open("rb") as stream:
        data = stream.read(24)
    if len(data) != 24 or not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR":
        raise ValueError("Invalid PNG header")
    width, height = struct.unpack(">II", data[16:24])
    if not width or not height:
        raise ValueError("PNG texture has zero width or height")
    return [width, height]


def parse_moc3(path: Path) -> Data:
    _validate_regular_non_link(path)
    with path.open("rb") as stream:
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(".moc3 path is not a regular file")
        file_size = st.st_size
        if file_size > MAX_MOC3_BYTES:
            raise ValueError(f".moc3 file exceeds {MAX_MOC3_BYTES // (1024 * 1024)} MB limit")
        if file_size < 64:
            raise ValueError("Truncated .moc3 header (< 64 bytes)")
        if file_size < 72:
            raise ValueError("Truncated .moc3 section offset table (< 72 bytes)")
        head = stream.read(72)
        if len(head) < 72:
            raise ValueError("Truncated .moc3 header")
        if head[:4] != b"MOC3":
            raise ValueError("Invalid .moc3 magic bytes")
        version = head[4]
        if version == 0:
            raise ValueError("Unsupported .moc3 version 0")
        version_label = MOC3_VERSIONS.get(version, f"unknown_v{version}")
        endian_flag = head[5]
        if endian_flag == 0:
            endian = "<"
            endian_name = "little"
        elif endian_flag == 1:
            endian = ">"
            endian_name = "big"
        else:
            raise ValueError(f"Invalid .moc3 endian flag: {endian_flag}")

        count_info_off, canvas_info_off = struct.unpack_from(f"{endian}II", head, 0x40)
        if count_info_off < 64 or count_info_off + 24 > file_size:
            raise ValueError("Out-of-bounds .moc3 CountInfo offset")
        if canvas_info_off < 64 or canvas_info_off + 21 > file_size:
            raise ValueError("Out-of-bounds .moc3 CanvasInfo offset")

        stream.seek(count_info_off)
        count_buf = stream.read(24)
        if len(count_buf) != 24:
            raise ValueError("Truncated .moc3 CountInfo section")
        parts, deformers, warp_deformers, rotation_deformers, art_meshes, parameters = struct.unpack(
            f"{endian}6I", count_buf
        )

        stream.seek(canvas_info_off)
        canvas_buf = stream.read(21)
        if len(canvas_buf) != 21:
            raise ValueError("Truncated .moc3 CanvasInfo section")
        ppu, origin_x, origin_y, width, height, flags = struct.unpack(
            f"{endian}5fB", canvas_buf
        )

    if not all(math.isfinite(v) for v in (ppu, origin_x, origin_y, width, height)):
        raise ValueError("Non-finite float in .moc3 CanvasInfo")
    if ppu <= 0 or width < 0 or height < 0:
        raise ValueError("Invalid dimensions or pixels_per_unit in .moc3 CanvasInfo")

    return {
        "version": version,
        "version_label": version_label,
        "endian": endian_name,
        "file_size": file_size,
        "counts": {
            "parts": parts,
            "deformers": deformers,
            "warp_deformers": warp_deformers,
            "rotation_deformers": rotation_deformers,
            "art_meshes": art_meshes,
            "parameters": parameters,
        },
        "canvas": {
            "pixels_per_unit": ppu,
            "origin_x": origin_x,
            "origin_y": origin_y,
            "width": width,
            "height": height,
            "flags": flags,
        },
    }


def _vbridger_summary(known_ids: set[str]) -> Data:
    present: list[str] = []
    missing_axes: list[str] = []
    for candidates in VBRIDGER_CORE_AXES:
        matched = next((axis for axis in candidates if axis in known_ids), None)
        if matched is not None:
            present.append(matched)
        else:
            missing_axes.append(candidates[0])
    total = len(VBRIDGER_CORE_AXES)
    return {
        "core_axes_total": total,
        "present_axes": present,
        "missing_core_axes": missing_axes,
        "coverage_ratio": round(len(present) / total, 4) if total else 0.0,
    }


def _empty_report(model_name: str, errors: list[str]) -> Data:
    return {
        "model": model_name,
        "errors": errors,
        "review": [],
        "vts": False,
        "moc3": None,
        "vbridger": _vbridger_summary(set()),
        "display_ids": [],
        "texture_sizes": {},
        "physics": [],
        "physics_fps": None,
        "groups": {},
        "inputs": {},
        "conditional": {},
        "declared_expressions": [],
        "declared_motions": [],
        "expressions": [],
        "motions": [],
        "root_fades": {},
        "files": {},
        "model_sha256": None,
    }


def audit(model: Path, *, use_vts: bool = True) -> Data:
    if not model.name.lower().endswith(".model3.json"):
        raise ValueError("Expected a .model3.json file path")
    _validate_regular_non_link(model)
    root = model.resolve().parent
    report = read(model)
    missing: list[str] = []
    review: list[Data] = []
    hashes: dict[str, str] = {}

    raw_refs = report.get("FileReferences")
    if not isinstance(raw_refs, dict):
        missing.append("Missing or invalid 'FileReferences' object in .model3.json")
        refs: Data = {}
    else:
        refs = raw_refs

    def asset(name: str) -> Path | None:
        try:
            f = inside(root, name)
            if name not in hashes:
                hashes[name] = signature(f)
            return f
        except (ValueError, OSError, RuntimeError):
            missing.append("Invalid or missing asset reference: " + str(name)[:180])
            return None

    def linked(name: str) -> Data:
        f = asset(name)
        if f:
            try:
                return read(f)
            except (OSError, ValueError, UnicodeDecodeError, RecursionError) as exc:
                missing.append(f"Failed to parse JSON '{name}': {exc}")
        return {}

    moc_info: Data | None = None
    moc_name = refs.get("Moc")
    if not isinstance(moc_name, str) or not moc_name:
        missing.append("Missing or invalid 'FileReferences.Moc' string")
    else:
        moc = asset(moc_name)
        if moc:
            try:
                moc_info = parse_moc3(moc)
                if moc_info["version"] > 5:
                    review.append({
                        "kind": "unknown_moc3_version",
                        "version": moc_info["version"],
                    })
            except (OSError, ValueError) as exc:
                missing.append(f"Invalid .moc3 '{moc_name}': {exc}")

    textures: dict[str, list[int]] = {}
    tex_list = refs.get("Textures")
    if not isinstance(tex_list, list) or not tex_list:
        missing.append("Missing or empty 'FileReferences.Textures' list")
    else:
        for idx, name in enumerate(tex_list):
            if not isinstance(name, str) or not name:
                missing.append(f"Invalid texture entry at FileReferences.Textures[{idx}]")
                continue
            path = asset(name)
            if path:
                try:
                    w, h = png_size(path)
                except (OSError, ValueError) as exc:
                    missing.append(f"Invalid PNG texture '{name}': {exc}")
                else:
                    textures[name] = [w, h]
                    if max(w, h) > 4096:
                        review.append({
                            "kind": "oversized_texture",
                            "file": name,
                            "size": [w, h],
                        })
                    if (w & (w - 1)) != 0 or (h & (h - 1)) != 0:
                        review.append({
                            "kind": "non_pot_texture",
                            "file": name,
                            "size": [w, h],
                        })

    for key in ("Pose", "UserData", "MotionSync"):
        val = refs.get(key)
        if val is not None and val != "":
            if not isinstance(val, str):
                missing.append(f"Invalid 'FileReferences.{key}' reference")
            else:
                linked(val)

    metadata: Data = {}
    di_ref = refs.get("DisplayInfo")
    if di_ref is not None and di_ref != "":
        if not isinstance(di_ref, str):
            missing.append("Invalid 'FileReferences.DisplayInfo' reference")
        else:
            metadata = linked(di_ref)

    ids: list[str] = []
    params_raw = metadata.get("Parameters", [])
    if not isinstance(params_raw, list):
        missing.append("Invalid 'Parameters' list in DisplayInfo")
    else:
        for idx, x in enumerate(params_raw):
            if not isinstance(x, dict) or not isinstance(x.get("Id"), str) or not x["Id"]:
                missing.append(f"Invalid DisplayInfo parameter entry at index {idx}")
                continue
            ids.append(x["Id"])
    if len(ids) != len(set(ids)):
        review.append({"kind": "display_id_duplicate"})

    links: dict[str, list[str]] = defaultdict(list)
    writers: dict[str, list[str]] = defaultdict(list)
    groups: dict[str, list[str]] = {}
    groups_raw = report.get("Groups", [])
    if not isinstance(groups_raw, list):
        missing.append("Invalid 'Groups' list in .model3.json")
    else:
        for idx, g in enumerate(groups_raw):
            if not isinstance(g, dict):
                missing.append(f"Invalid group entry at Groups[{idx}]")
                continue
            target = g.get("Target")
            if target is not None and not isinstance(target, str):
                missing.append(f"Invalid 'Target' in Groups[{idx}]")
                continue
            if target == "Parameter":
                gname = g.get("Name")
                gids = g.get("Ids", [])
                if not isinstance(gname, str) or not gname:
                    missing.append(f"Missing or invalid 'Name' in Groups[{idx}]")
                    continue
                if not isinstance(gids, list) or any(not isinstance(item, str) for item in gids):
                    missing.append(f"Invalid 'Ids' list in Groups[{idx}]")
                    continue
                groups[gname] = list(gids)

    active_files: set[str] = set()
    vtname = model.name[:-len(".model3.json")] + ".vtube.json"

    def references_model(name: str) -> bool:
        try:
            return inside(root, name) == model.resolve()
        except (OSError, ValueError, RuntimeError):
            return False

    vts: Data = {}
    vt_candidate = root / vtname
    if use_vts and (vt_candidate.exists() or _is_link_or_junction(vt_candidate)):
        vt_path = asset(vtname)
        if vt_path:
            try:
                vt = read(vt_path)
            except (OSError, ValueError, UnicodeDecodeError, RecursionError) as exc:
                missing.append(f"Failed to parse JSON '{vtname}': {exc}")
            else:
                cfg = vt.get("FileReferences", {})
                if not isinstance(cfg, dict):
                    missing.append("Invalid VTube Studio FileReferences")
                elif any(key in cfg and not isinstance(cfg[key], str)
                         for key in ("Model", "Icon", "IdleAnimation", "IdleAnimationWhenTrackingLost")):
                    missing.append("Invalid VTube Studio reference type")
                elif "Model" in cfg and not references_model(cfg["Model"]):
                    missing.append("Matching .vtube.json references a different model")
                else:
                    vts = vt
                    if not cfg.get("Model"):
                        review.append({"kind": "vts_model_not_declared"})
                    if cfg.get("Icon"):
                        asset(cfg["Icon"])
    if use_vts and not vts:
        review.append({"kind": "vts_not_checked"})

    vts_output_ids: set[str] = set()
    ps_raw = vts.get("ParameterSettings", [])
    if not isinstance(ps_raw, list):
        missing.append("Invalid 'ParameterSettings' list in .vtube.json")
    else:
        for idx, row in enumerate(ps_raw):
            if not isinstance(row, dict):
                missing.append(f"Invalid ParameterSettings entry at index {idx}")
                continue
            key = row.get("OutputLive2D")
            if key is not None and not isinstance(key, str):
                missing.append(f"Invalid 'OutputLive2D' in ParameterSettings[{idx}]")
                continue
            if key:
                vts_output_ids.add(key)
            raw_input = row.get("Input")
            inp = raw_input if isinstance(raw_input, str) else ("" if raw_input is None else str(raw_input))
            sources = [s for s in [
                inp,
                "AutoBlink" if row.get("UseBlinking") else "",
                "AutoBreath" if row.get("UseBreathing") else "",
            ] if s]
            if key and sources:
                writers[key].append("VTS " + "+".join(sources))

    vts_refs = vts.get("FileReferences", {})
    if isinstance(vts_refs, dict):
        for key in ("IdleAnimation", "IdleAnimationWhenTrackingLost"):
            item = vts_refs.get(key)
            if isinstance(item, str) and item:
                active_files.add(item)

    hotkeys_raw = vts.get("Hotkeys", [])
    if not isinstance(hotkeys_raw, list):
        missing.append("Invalid 'Hotkeys' list in .vtube.json")
    else:
        for idx, hotkey in enumerate(hotkeys_raw):
            if not isinstance(hotkey, dict):
                missing.append(f"Invalid Hotkeys entry at index {idx}")
                continue
            item = hotkey.get("File")
            active = hotkey.get("IsActive", True)
            if active:
                if item is not None and not isinstance(item, str):
                    missing.append(f"Invalid 'File' in Hotkeys[{idx}]")
                elif isinstance(item, str) and item.lower().endswith((".exp3.json", ".motion3.json")):
                    active_files.add(item)

    physics: Data = {}
    phys_ref = refs.get("Physics")
    if phys_ref is not None and phys_ref != "":
        if not isinstance(phys_ref, str):
            missing.append("Invalid 'FileReferences.Physics' reference")
        else:
            physics = linked(phys_ref)

    chain: list[Data] = []
    phys_settings = physics.get("PhysicsSettings", [])
    if not isinstance(phys_settings, list):
        missing.append("Invalid 'PhysicsSettings' list in .physics3.json")
    else:
        for index, group in enumerate(phys_settings):
            if not isinstance(group, dict):
                missing.append(f"Invalid PhysicsSettings entry at index {index}")
                continue
            inputs_list: list[str] = []
            raw_in = group.get("Input", [])
            if not isinstance(raw_in, list):
                missing.append(f"Invalid 'Input' list in PhysicsSettings[{index}]")
            else:
                for i_idx, obj in enumerate(raw_in):
                    src = obj.get("Source") if isinstance(obj, dict) else None
                    sid = src.get("Id") if isinstance(src, dict) else None
                    if not isinstance(sid, str) or not sid:
                        missing.append(
                            f"Invalid physics input Source.Id in PhysicsSettings[{index}].Input[{i_idx}]"
                        )
                    else:
                        inputs_list.append(sid)

            outputs_list: list[str] = []
            raw_out = group.get("Output", [])
            if not isinstance(raw_out, list):
                missing.append(f"Invalid 'Output' list in PhysicsSettings[{index}]")
            else:
                for o_idx, obj in enumerate(raw_out):
                    dst = obj.get("Destination") if isinstance(obj, dict) else None
                    did = dst.get("Id") if isinstance(dst, dict) else None
                    if not isinstance(did, str) or not did:
                        missing.append(
                            f"Invalid physics output Destination.Id in PhysicsSettings[{index}].Output[{o_idx}]"
                        )
                    else:
                        outputs_list.append(did)

            verts = group.get("Vertices", [])
            points = len(verts) if isinstance(verts, list) else 0
            gid = group.get("Id", str(index))
            if not isinstance(gid, str):
                gid = str(gid)
            chain.append({
                "id": gid,
                "inputs": inputs_list,
                "outputs": outputs_list,
                "points": points,
            })
            for name in outputs_list:
                writers[name].append(f"Physics[{index}]")

    later: set[str] = set()
    for group in reversed(chain):
        delayed = sorted(set(group["inputs"]) & later)
        if delayed:
            review.append({"kind": "later_physics_input", "group": group["id"], "ids": delayed})
        later.update(group["outputs"])
    for key, sources in writers.items():
        if len(sources) > 1:
            review.append({"kind": "multiple_writers", "id": key, "sources": sources})

    expressions: list[str] = []
    expr_raw = refs.get("Expressions", [])
    if not isinstance(expr_raw, list):
        missing.append("Invalid 'FileReferences.Expressions' list")
    else:
        for idx, v in enumerate(expr_raw):
            if not isinstance(v, dict) or not isinstance(v.get("File"), str) or not v["File"]:
                missing.append(f"Invalid expression entry at FileReferences.Expressions[{idx}]")
                continue
            expressions.append(v["File"])

    motions: list[Data] = []
    listed_motions: list[str] = []
    motions_raw = refs.get("Motions", {})
    if not isinstance(motions_raw, dict):
        missing.append("Invalid 'FileReferences.Motions' object")
    else:
        for group_name, rows in motions_raw.items():
            if not isinstance(rows, list):
                missing.append(f"Invalid motion group list at FileReferences.Motions.{group_name}")
                continue
            for idx, t in enumerate(rows):
                if not isinstance(t, dict) or not isinstance(t.get("File"), str) or not t["File"]:
                    missing.append(
                        f"Invalid motion entry at FileReferences.Motions.{group_name}[{idx}]"
                    )
                    continue
                motions.append(t)
                listed_motions.append(t["File"])
                sound = t.get("Sound")
                if sound is not None and sound != "":
                    if not isinstance(sound, str):
                        missing.append(f"Invalid 'Sound' reference in motion '{t['File']}'")
                    else:
                        asset(sound)

    locations = set(listed_motions) | set(expressions)
    for name in sorted(active_files - locations):
        if not name.lower().endswith((".motion3.json", ".exp3.json")):
            asset(name)
        review.append({"kind": "vts_only_file", "file": name})

    names = sorted(set(expressions) | {n for n in active_files if n.lower().endswith(".exp3.json")})
    for name in names:
        exp_obj = linked(name)
        values = exp_obj.get("Parameters", [])
        if not isinstance(values, list):
            missing.append(f"Invalid 'Parameters' list in expression '{name}'")
            continue
        for idx, row in enumerate(values):
            if not isinstance(row, dict) or not isinstance(row.get("Id"), str) or not row["Id"]:
                missing.append(f"Invalid parameter entry in expression '{name}' at index {idx}")
                continue
            key = row["Id"]
            blend = row.get("Blend", "Add")
            if not isinstance(blend, str):
                missing.append(f"Invalid 'Blend' type in expression '{name}' for '{key}'")
                continue
            links[key].append(f"Expression {name} {blend}")
            if key in writers and blend == "Overwrite":
                review.append({
                    "kind": "expression_override",
                    "file": name,
                    "id": key,
                    "value": row.get("Value"),
                    "sources": writers[key],
                })

    motion_files = sorted(
        set(listed_motions) | {n for n in active_files if n.lower().endswith(".motion3.json")}
    )
    fades: dict[str, Data] = {}
    for name in motion_files:
        obj = linked(name)
        fades[name] = {k: obj[k] for k in FADE_FIELDS if k in obj}
        curves = obj.get("Curves", [])
        affected: set[str] = set()
        if not isinstance(curves, list):
            missing.append(f"Invalid 'Curves' list in motion '{name}'")
        else:
            for idx, row in enumerate(curves):
                if not isinstance(row, dict):
                    missing.append(f"Invalid curve entry in motion '{name}' at index {idx}")
                    continue
                target = row.get("Target")
                if target is not None and not isinstance(target, str):
                    missing.append(f"Invalid curve 'Target' in motion '{name}' at index {idx}")
                    continue
                if target == "Parameter":
                    cid = row.get("Id")
                    if not isinstance(cid, str) or not cid:
                        missing.append(
                            f"Invalid parameter curve Id in motion '{name}' at index {idx}"
                        )
                        continue
                    affected.add(cid)
        for key in sorted(affected):
            links[key].append(f"Motion {name}")
        joint = sorted(affected & writers.keys())
        if joint:
            review.append({"kind": "motion_overlap", "file": name, "ids": joint})

    mentioned = set(links) | set(writers) | {k for g in chain for k in g["inputs"]}
    mentioned.update(key for members in groups.values() for key in members)
    if ids and mentioned - set(ids):
        review.append({"kind": "absent_from_display_info", "ids": sorted(mentioned - set(ids))})

    known_ids = set(ids) | mentioned | vts_output_ids | {k for g in chain for k in g["outputs"]}
    phys_meta = physics.get("Meta")
    physics_fps = phys_meta.get("Fps") if isinstance(phys_meta, dict) else None

    return {
        "model": model.name,
        "errors": missing,
        "review": review,
        "vts": bool(vts),
        "moc3": moc_info,
        "vbridger": _vbridger_summary(known_ids),
        "display_ids": ids,
        "texture_sizes": textures,
        "physics": chain,
        "physics_fps": physics_fps,
        "groups": groups,
        "inputs": dict(writers),
        "conditional": dict(links),
        "declared_expressions": expressions,
        "declared_motions": listed_motions,
        "expressions": names,
        "motions": motion_files,
        "root_fades": fades,
        "files": hashes,
        "model_sha256": signature(model),
    }


def differences(old: Data, new: Data) -> Data:
    removed = {
        key: sorted(set(old[key]) - set(new[key]))
        for key in (
            "expressions",
            "motions",
            "declared_expressions",
            "declared_motions",
            "display_ids",
            "files",
        )
    }
    changes = {
        k: {"before": old[k], "after": new[k]}
        for k in ("texture_sizes", "vts", "physics", "physics_fps", "groups", "inputs")
        if old[k] != new[k]
    }
    edits = sorted(
        k for k, digest in old["files"].items()
        if k in new["files"] and new["files"][k] != digest
    )
    lost = {
        name: sorted(row.keys() - new["root_fades"][name].keys())
        for name, row in old["root_fades"].items()
        if name in new["root_fades"] and row.keys() - new["root_fades"][name].keys()
    }
    return {
        "descriptor_changed": old["model_sha256"] != new["model_sha256"],
        "missing_from_new": {k: v for k, v in removed.items() if v},
        "changed": changes,
        "modified_files": edits,
        "removed_root_fades": lost,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, help="Path to .model3.json to audit")
    parser.add_argument("--before", type=Path, help="Baseline .model3.json for comparison")
    parser.add_argument("--no-vts", action="store_true", help="Skip matching .vtube.json check")
    args = parser.parse_args()
    try:
        current = audit(args.model, use_vts=not args.no_vts)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError, UnicodeDecodeError, RecursionError) as exc:
        report = _empty_report(args.model.name, [f"Failed to audit model: {exc}"])
        print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
        return 2

    if args.before:
        try:
            baseline = audit(args.before, use_vts=not args.no_vts)
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError, UnicodeDecodeError, RecursionError) as exc:
            current["baseline_errors"] = [f"Failed to audit baseline: {exc}"]
            current["errors"].append("Baseline model audit failed")
        else:
            current["baseline_errors"] = baseline["errors"]
            if baseline["errors"]:
                current["errors"].append("Baseline model has reference errors")
            current["comparison"] = differences(baseline, current)

    print(json.dumps(current, ensure_ascii=True, allow_nan=False, indent=2))
    return 2 if current["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
