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
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import _common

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
SDK_CLIPPING_MASK_CAP = 36
LEGACY_BLEND_MODES = frozenset({"Normal", "Additive", "Multiplicative", "Add", "Multiply", "Overwrite"})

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


_is_link_or_junction = _common.is_link_or_junction
unique = _common.unique
finite = _common.finite
inside = _common.inside


def _validate_read_leaf(path: Path, *, allow_symlink: bool = True) -> None:
    err, _ = _common.classify_leaf(path, allow_valid_symlink=allow_symlink)
    if err in ("junction", "symlink", "broken_symlink", "dir_symlink"):
        raise ValueError(f"Symlink or junction path is not allowed: {path.name or path}")
    if err == "not_found":
        raise FileNotFoundError(f"File not found: {path}")
    if err is not None:
        raise ValueError(f"Path is not a regular file: {path.name or path}")


def read(path: Path, *, allow_symlink: bool = True) -> Data:
    _validate_read_leaf(path, allow_symlink=allow_symlink)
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


def signature(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def png_size(path: Path) -> list[int]:
    _validate_read_leaf(path, allow_symlink=False)
    with path.open("rb") as stream:
        data = stream.read(24)
    if len(data) != 24 or not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR":
        raise ValueError("Invalid PNG header")
    width, height = struct.unpack(">II", data[16:24])
    if not width or not height:
        raise ValueError("PNG texture has zero width or height")
    return [width, height]


def parse_moc3(path: Path) -> Data:
    _validate_read_leaf(path, allow_symlink=False)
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
        ext_avail = (canvas_info_off - count_info_off) if canvas_info_off > count_info_off else (file_size - count_info_off)
        ext_counts: Data = {}
        if ext_avail >= 72 and count_info_off + 72 <= file_size:
            ext_len = min(64, ext_avail - 24, file_size - (count_info_off + 24))
            ext_buf = stream.read(ext_len)
            if len(ext_buf) >= 48:
                ext_counts["drawable_masks"] = struct.unpack_from(f"{endian}I", ext_buf, 44)[0]
            if version >= 5 and len(ext_buf) >= 64:
                off_cnt, blend_cnt = struct.unpack_from(f"{endian}II", ext_buf, 56)
                if off_cnt:
                    ext_counts["offscreen_drawables"] = off_cnt
                if blend_cnt:
                    ext_counts["extended_blend_drawables"] = blend_cnt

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
            **ext_counts,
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


AUDIT_ERROR_REMEDIATION = (
    "Verify .model3.json and all referenced .moc3/texture/physics/motion paths stay case-exact inside the package root.\n"
    "Remove symlinks/junctions inside package assets and re-export matching .moc3 + .cdi3.json from Cubism."
)


def _empty_report(model_name: str, errors: list[str]) -> Data:
    rep: Data = {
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
    if errors:
        rep["craft_remediation"] = AUDIT_ERROR_REMEDIATION
    return rep


def audit(model: Path, *, use_vts: bool = True) -> Data:
    if not model.name.lower().endswith(".model3.json"):
        raise ValueError("Expected a .model3.json file path")
    _common.clear_dir_cache()
    _validate_read_leaf(model, allow_symlink=True)
    root = model.resolve().parent
    report = read(model, allow_symlink=True)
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
                return read(f, allow_symlink=False)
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
    di_loaded = False
    di_ref = refs.get("DisplayInfo")
    if di_ref is not None and di_ref != "":
        if not isinstance(di_ref, str):
            missing.append("Invalid 'FileReferences.DisplayInfo' reference")
        else:
            prev_err = len(missing)
            metadata = linked(di_ref)
            di_loaded = len(missing) == prev_err and bool(metadata)

    ids: list[str] = []
    params_raw = metadata.get("Parameters", [])
    if not isinstance(params_raw, list):
        missing.append("Invalid 'Parameters' list in DisplayInfo")
        di_loaded = False
    else:
        for idx, x in enumerate(params_raw):
            if not isinstance(x, dict) or not isinstance(x.get("Id"), str) or not x["Id"]:
                missing.append(f"Invalid DisplayInfo parameter entry at index {idx}")
                di_loaded = False
                continue
            ids.append(x["Id"])
    if len(ids) != len(set(ids)):
        review.append({"kind": "display_id_duplicate"})

    if "Parts" in metadata:
        parts_raw = metadata.get("Parts")
        if not isinstance(parts_raw, list):
            missing.append("Invalid 'Parts' list in DisplayInfo")
        else:
            part_ids: list[str] = []
            for idx, p_item in enumerate(parts_raw):
                if not isinstance(p_item, dict) or not isinstance(p_item.get("Id"), str) or not p_item["Id"]:
                    missing.append(f"Invalid DisplayInfo part entry at index {idx}")
                    continue
                part_ids.append(p_item["Id"])
            if di_loaded and moc_info is not None and len(set(part_ids)) != moc_info["counts"]["parts"]:
                review.append({
                    "kind": "cdi3_part_count_mismatch",
                    "cdi3_parts": len(set(part_ids)),
                    "moc3_parts": moc_info["counts"]["parts"],
                })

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
                vt = read(vt_path, allow_symlink=False)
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

    features_53: set[str] = set()
    if moc_info is not None and moc_info["version"] >= 5:
        if moc_info["counts"].get("offscreen_drawables", 0) > 0 or (moc_info["canvas"]["flags"] & 0x02):
            features_53.add("offscreen_drawing")
        if moc_info["counts"].get("extended_blend_drawables", 0) > 0 or (moc_info["canvas"]["flags"] & 0x04):
            features_53.add("extended_blend_modes")
    if report.get("Offscreen") or report.get("OffscreenDrawables"):
        features_53.add("offscreen_drawing")
    raw_blends = report.get("BlendModes")
    if isinstance(raw_blends, list) and any(isinstance(b, str) and b not in LEGACY_BLEND_MODES for b in raw_blends):
        features_53.add("extended_blend_modes")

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
            if blend not in LEGACY_BLEND_MODES:
                features_53.add(f"expression_blend:{blend}")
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

    mentioned = set(links) | set(writers) | vts_output_ids | {k for g in chain for k in g["inputs"]}
    mentioned.update(key for members in groups.values() for key in members)
    if ids and mentioned - set(ids):
        review.append({"kind": "absent_from_display_info", "ids": sorted(mentioned - set(ids))})
    if di_loaded and moc_info is not None and len(set(ids)) != moc_info["counts"]["parameters"]:
        review.append({
            "kind": "cdi3_parameter_count_mismatch",
            "cdi3_count": len(set(ids)),
            "moc3_count": moc_info["counts"]["parameters"],
            "craft_remediation": (
                "Re-export .moc3 and .cdi3.json together so DisplayInfo parameter IDs match the compiled .moc3 table.\n"
                "Stale .cdi3.json descriptors desynchronize parameter names and pose planning axes."
            ),
        })

    moc_masks = moc_info["counts"].get("drawable_masks", 0) if moc_info is not None else 0
    json_masks = 0
    for mkey in ("ClippingMasks", "Masks"):
        mval = report.get(mkey)
        if isinstance(mval, list):
            json_masks = max(json_masks, len(mval))
    raw_mcount = report.get("ClippingMaskCount")
    if type(raw_mcount) is int and raw_mcount > 0:
        json_masks = max(json_masks, raw_mcount)
    mask_count = max(moc_masks, json_masks)
    if mask_count > SDK_CLIPPING_MASK_CAP:
        review.append({
            "kind": "clipping_mask_cap_exceeded",
            "mask_count": mask_count,
            "sdk_default_cap": SDK_CLIPPING_MASK_CAP,
            "craft_remediation": (
                "Merge identical mask ID lists onto shared parent parts or enable HighPrecisionMask.\n"
                "Exceeding 36 unique mask permutations degrades Cubism SDK render-target atlas subdivisions."
            ),
        })
    if features_53:
        review.append({
            "kind": "cubism53_runtime_incompatibility",
            "features": sorted(features_53),
            "craft_remediation": (
                "Bake Cubism 5.3 Offscreen Drawing and extended Blend Modes to Normal/Multiply/Additive meshes.\n"
                "Verify target VTube Studio or Cubism SDK host version supports 5.3 runtime flags before release."
            ),
        })

    known_ids = set(ids) | mentioned | vts_output_ids | {k for g in chain for k in g["outputs"]}
    phys_meta = physics.get("Meta")
    physics_fps = phys_meta.get("Fps") if isinstance(phys_meta, dict) else None

    out_doc: Data = {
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
    if missing:
        out_doc["craft_remediation"] = AUDIT_ERROR_REMEDIATION
    return out_doc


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

    if current["errors"]:
        current["craft_remediation"] = AUDIT_ERROR_REMEDIATION
    print(json.dumps(current, ensure_ascii=True, allow_nan=False, indent=2))
    return 2 if current["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
