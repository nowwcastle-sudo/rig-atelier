"""Cubism 실행 폴더를 읽고 참조 누락, 입력 경합 후보, 새 내보내기의 손실을 보여 준다."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from collections import defaultdict
from pathlib import Path, PureWindowsPath
from typing import Any

Data = dict[str, Any]
FADE_FIELDS = ("FadeInTime", "FadeOutTime")


def unique(pairs: list[tuple[str, Any]]) -> Data:
    result: Data = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("중복 JSON 키")
        result[key] = value
    return result


def finite(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("non-finite JSON number")
    return result


def read(path: Path) -> Data:
    value = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                       parse_constant=finite, parse_float=finite)
    if not isinstance(value, dict):
        raise ValueError("JSON 최상위 형식")
    return value


def inside(root: Path, name: str) -> Path:
    # 파일 안 경로는 패키지 내부만 허용한다. 외부 공유 경로를 먼저 열지 않는다.
    if not isinstance(name, str) or not name or PureWindowsPath(name).anchor or ":" in name:
        raise ValueError("묶음 밖 파일 참조")
    rel = name.replace("\\", "/")
    if ".." in rel.split("/") or any(t != t.rstrip(" ") for t in rel.split("/")):
        raise ValueError("상위 폴더 참조")
    current = root
    for part in Path(rel).parts:
        if not any(entry.name == part for entry in current.iterdir()):
            raise ValueError("path case mismatch or missing reference")
        current = current / part
        if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
            raise ValueError("linked asset")
    path = current.resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("누락된 파일 또는 묶음 밖 참조")
    return path


def signature(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def png_size(path: Path) -> list[int]:
    with path.open("rb") as stream:
        data = stream.read(24)
    if len(data) != 24 or not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR":
        raise ValueError("PNG 헤더")
    width, height = struct.unpack(">II", data[16:24])
    if not width or not height:
        raise ValueError("크기가 0인 텍스처")
    return [width, height]


def audit(model: Path, *, use_vts: bool = True) -> Data:
    if not model.name.lower().endswith(".model3.json"):
        raise ValueError("model3.json 경로 필요")
    root = model.resolve().parent
    report = read(model)
    refs = report["FileReferences"]
    missing: list[str] = []
    review: list[Data] = []
    hashes: dict[str, str] = {}

    def asset(name: str) -> Path | None:
        try:
            f = inside(root, name)
            if name not in hashes:
                hashes[name] = signature(f)
            return f
        except (ValueError, OSError, RuntimeError):
            missing.append("참조 확인 필요 " + str(name)[:180])
            return None

    def linked(name: str) -> Data:
        f = asset(name)
        if f:
            try:
                return read(f)
            except (OSError, ValueError, RecursionError):
                missing.append("JSON을 읽지 못함 " + name)
        return {}

    moc = asset(refs["Moc"])
    if moc:
        with moc.open("rb") as stream:
            if stream.read(4) != b"MOC3":
                missing.append("moc3 머리말을 확인하세요.")
    textures: dict[str, list[int]] = {}
    if not isinstance(refs["Textures"], list) or not refs["Textures"]:
        raise ValueError("텍스처 목록")
    for name in refs["Textures"]:
        path = asset(name)
        if path:
            try:
                textures[name] = png_size(path)
            except ValueError:
                missing.append("텍스처 머리말을 확인하세요. " + name)
    for key in ("Pose", "UserData", "MotionSync"):
        if refs.get(key):
            linked(refs[key])
    metadata = linked(refs["DisplayInfo"]) if refs.get("DisplayInfo") else {}
    ids = [x["Id"] for x in metadata.get("Parameters", [])]
    if len(ids) != len(set(ids)):
        review.append({"kind": "display_id_duplicate"})
    links: dict[str, list[str]] = defaultdict(list)
    writers: dict[str, list[str]] = defaultdict(list)
    groups = {g["Name"]: g.get("Ids", []) for g in report.get("Groups", [])
              if g.get("Target") == "Parameter"}
    active_files: set[str] = set()
    vtname = model.name[:-len(".model3.json")] + ".vtube.json"
    def references_model(name: str) -> bool:
        try:
            return inside(root, name) == model.resolve()
        except (OSError, ValueError, RuntimeError):
            return False

    vts: Data = {}
    if use_vts and ((root / vtname).exists() or (root / vtname).is_symlink()):
        vt = linked(vtname)
        cfg = vt.get("FileReferences", {})
        if not isinstance(cfg, dict):
            missing.append("Invalid VTube Studio FileReferences")
        elif any(key in cfg and not isinstance(cfg[key], str)
                 for key in ("Model", "Icon", "IdleAnimation", "IdleAnimationWhenTrackingLost")):
            missing.append("Invalid VTube Studio reference type")
        elif "Model" in cfg and not references_model(cfg["Model"]):
            missing.append("동일 이름의 VTube Studio 설정이 다른 모델을 참조합니다.")
        else:
            vts = vt
            if not cfg.get("Model"):
                review.append({"kind": "vts_model_not_declared"})
            if cfg.get("Icon"):
                asset(cfg["Icon"])
    if use_vts and not vts:
        review.append({"kind": "vts_not_checked"})
    for row in vts.get("ParameterSettings", []):
        key = row.get("OutputLive2D")
        sources = [s for s in [row.get("Input"),
                   "자동 깜박임" if row.get("UseBlinking") else "",
                   "자동 호흡" if row.get("UseBreathing") else ""] if s]
        if key and sources:
            writers[key].append("VTS " + "+".join(sources))
    for key in ("IdleAnimation", "IdleAnimationWhenTrackingLost"):
        item = vts.get("FileReferences", {}).get(key)
        if item:
            active_files.add(item)
    for hotkey in vts.get("Hotkeys", []):
        item = hotkey.get("File")
        if (hotkey.get("IsActive", True) and isinstance(item, str)
                and item.lower().endswith((".exp3.json", ".motion3.json"))):
            active_files.add(item)
    physics = linked(refs["Physics"]) if refs.get("Physics") else {}
    chain = []
    for index, group in enumerate(physics.get("PhysicsSettings", [])):
        inputs = [obj["Source"]["Id"] for obj in group.get("Input", [])]
        outputs = [obj["Destination"]["Id"] for obj in group.get("Output", [])]
        chain.append({"id": group.get("Id", str(index)), "inputs": inputs,
                      "outputs": outputs, "points": len(group.get("Vertices", []))})
        for name in outputs:
            writers[name].append(f"Physics[{index}]")
    later: set[str] = set()
    for group in reversed(chain):
        delayed = sorted(set(group["inputs"]) & later)
        if delayed:
            review.append({"kind": "later_physics_input", "group": group["id"],
                           "ids": delayed})
        later.update(group["outputs"])
    for key, sources in writers.items():
        if len(sources) > 1:
            review.append({"kind": "multiple_writers", "id": key, "sources": sources})

    expressions = [v["File"] for v in refs.get("Expressions", [])]
    motions = [t for rows in refs.get("Motions", {}).values() for t in rows]
    for motion in motions:
        if motion.get("Sound"):
            asset(motion["Sound"])
    listed_motions = [x["File"] for x in motions]
    locations = set(listed_motions) | set(expressions)
    for name in sorted(active_files - locations):
        if not name.lower().endswith((".motion3.json", ".exp3.json")):
            asset(name)
        review.append({"kind": "vts_only_file", "file": name})
    names = sorted(set(expressions) | {n for n in active_files if n.lower().endswith(".exp3.json")})
    for name in names:
        values = linked(name).get("Parameters", [])
        for row in values:
            key = row["Id"]
            blend = row.get("Blend", "Add")
            links[key].append("표정 " + name + " " + blend)
            if key in writers and blend == "Overwrite":
                review.append({"kind": "expression_override", "file": name,
                               "id": key, "value": row["Value"], "sources": writers[key]})
    motion_files = sorted(set(listed_motions) |
                          {n for n in active_files if n.lower().endswith(".motion3.json")})
    fades = {}
    for name in motion_files:
        obj = linked(name)
        fades[name] = {k: obj[k] for k in FADE_FIELDS if k in obj}
        affected = {row["Id"] for row in obj.get("Curves", []) if row["Target"] == "Parameter"}
        for key in sorted(affected):
            links[key].append("모션 " + name)
        joint = sorted(affected & writers.keys())
        if joint:
            review.append({"kind": "motion_overlap", "file": name, "ids": joint})
    mentioned = set(links) | set(writers) | {k for g in chain for k in g["inputs"]}
    mentioned.update(key for members in groups.values() for key in members)
    if ids and mentioned - set(ids):
        review.append({"kind": "absent_from_display_info", "ids": sorted(mentioned - set(ids))})
    return {
        "model": model.name, "errors": missing, "review": review,
        "vts": bool(vts), "display_ids": ids, "texture_sizes": textures,
        "physics": chain, "physics_fps": physics.get("Meta", {}).get("Fps"),
        "groups": groups, "inputs": dict(writers), "conditional": dict(links),
        "declared_expressions": expressions, "declared_motions": listed_motions,
        "expressions": names, "motions": motion_files, "root_fades": fades,
        "files": hashes, "model_sha256": signature(model),
    }


def differences(old: Data, new: Data) -> Data:
    removed = {key: sorted(set(old[key]) - set(new[key]))
               for key in ("expressions", "motions", "declared_expressions", "declared_motions",
                           "display_ids", "files")}
    changes = {k: {"before": old[k], "after": new[k]}
               for k in ("texture_sizes", "vts", "physics", "physics_fps", "groups", "inputs")
               if old[k] != new[k]}
    edits = sorted(k for k, digest in old["files"].items()
                   if k in new["files"] and new["files"][k] != digest)
    lost = {name: sorted(row.keys() - new["root_fades"][name].keys())
            for name, row in old["root_fades"].items()
            if name in new["root_fades"] and row.keys() - new["root_fades"][name].keys()}
    return {"descriptor_changed": old["model_sha256"] != new["model_sha256"],
            "missing_from_new": {k: v for k, v in removed.items() if v},
            "changed": changes, "modified_files": edits, "removed_root_fades": lost}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, help="검사할 .model3.json")
    parser.add_argument("--before", type=Path, help="비교 기준 .model3.json")
    parser.add_argument("--no-vts", action="store_true", help="같은 이름의 .vtube.json을 제외")
    args = parser.parse_args()
    try:
        current = audit(args.model, use_vts=not args.no_vts)
        if args.before:
            baseline = audit(args.before, use_vts=not args.no_vts)
            current["baseline_errors"] = baseline["errors"]
            if baseline["errors"]:
                current["errors"].append("비교 기준의 참조 오류를 확인하세요.")
            current["comparison"] = differences(baseline, current)
        print(json.dumps(current, ensure_ascii=True, allow_nan=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError) as exc:
        print("입력 파일이나 형식 확인 필요", type(exc).__name__, file=sys.stderr)
        return 2
    return 2 if current["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
