"""Cubism 활성 모델의 값을 조회한다. --poses 또는 --standard를 지정하면 값을 임시로 변경하고 복원을 확인한다."""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import secrets
import sys
import time
from pathlib import Path
from typing import Any, Callable

Record = dict[str, Any]
Values = dict[str, float]
Call = Callable[[str, Record], Record]


class CheckError(Exception):
    """호출자에게 그대로 보여 줄 수 있는 짧은 진단."""


def number(value: object) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise CheckError("유한한 숫자가 필요합니다.")
    return float(value)


def unique(pairs: list[tuple[str, Any]]) -> Record:
    out: Record = {}
    for key, val in pairs:
        if key in out:
            raise CheckError("JSON에 중복된 키가 있습니다.")
        out[key] = val
    return out


def read_poses(path: Path | None) -> list[Values]:
    if path is None:
        return []
    if path.stat().st_size > 1_000_000:
        raise CheckError("자세 파일은 1 MB 이하로 나눠 주세요.")
    raw = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(raw, list) or not 1 <= len(raw) <= 500:
        raise CheckError("자세는 1~500개인 배열로 지정하세요.")
    if any(not isinstance(p, dict) or not p for p in raw):
        raise CheckError("각 자세에 조절할 파라미터를 지정하세요.")
    return [{k: number(v) for k, v in pose.items()} for pose in raw]


class Client:
    """한 번 연결해 순차 요청한다. 등록 응답은 보관하거나 출력하지 않는다."""

    def __init__(self, ws: Any):
        self.ws = ws
        self.serial = 0

    def call(self, method: str, data: Record) -> Record:
        self.serial += 1
        rid = str(self.serial)
        self.ws.send(json.dumps({
            "RequestId": rid, "Type": "Request", "Method": method, "Data": data,
        }, allow_nan=False))
        end = time.monotonic() + (20 if method == "RegisterPlugin" else 5)
        while time.monotonic() < end:
            try:
                msg = json.loads(self.ws.recv(timeout=max(0.01, end - time.monotonic())))
            except TimeoutError as exc:
                raise CheckError(method + " 응답 시간 초과. 현재 상태를 먼저 확인하세요.") from exc
            if msg.get("Type") == "Event" or str(msg.get("RequestId")) != rid:
                continue
            if msg.get("Method") != method or msg.get("Type") != "Response":
                raise CheckError(method + " 요청 실패. 버전, 허용 상태와 편집 모드를 확인하세요.")
            return msg.get("Data") or {}
        raise CheckError(method + " 응답이 늦습니다.")

    def register(self, wait: float) -> None:
        label = "RigQA-" + secrets.token_hex(3)
        print("Cubism의 '외부 애플리케이션 연동 설정'에서 이번 이름만 허용하세요.",
              label, file=sys.stderr, flush=True)
        self.call("RegisterPlugin", {"Name": label})
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if self.call("GetIsApproval", {}).get("Result") is True:
                return
            time.sleep(0.5)
        raise CheckError("허용 대기 시간 만료. 파라미터를 변경하지 않았습니다.")


def target(call: Call, path: Path) -> str:
    if call("GetCurrentEditMode", {}).get("EditMode") != "Modeling":
        raise CheckError("모델링 화면으로 돌아오세요. 메시 편집 중에는 실행하지 않습니다.")
    uid = call("GetCurrentModelUID", {}).get("ModelUID")
    docs = call("GetDocuments", {}).get("ModelingDocuments", [])
    hits = [d for d in docs if uid and any(v.get("ModelUID") == uid for v in d.get("Views", []))
            and d.get("DocumentFilePath") and Path(d["DocumentFilePath"]).resolve() == path]
    if not uid or len(hits) != 1:
        raise CheckError("활성 보기의 문서가 지정한 편집 사본과 일치하지 않습니다.")
    return uid


def matches(actual: Values, expected: Values) -> bool:
    return all(k in actual and math.isclose(actual[k], v, rel_tol=1e-6, abs_tol=1e-4)
               for k, v in expected.items())


def run(call: Call, path: Path, poses: list[Values], hold: float, *,
        standard: bool = False) -> Record:
    uid = target(call, path)
    model = {"ModelUID": uid}
    params = call("GetParameters", model)["Parameters"]
    bounds = {p["Id"]: (number(p["Min"]), number(p["Max"])) for p in params}
    if not bounds or len(bounds) != len(params):
        raise CheckError("모델의 활성 파라미터 목록이 비었거나 ID가 겹칩니다.")
    defaults = {p["Id"]: number(p["Default"]) for p in params if "Default" in p}
    skipped = []
    if standard:
        spec = importlib.util.spec_from_file_location(
            "rig_pose_plan", Path(__file__).resolve().with_name("plan_poses.py"))
        planner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(planner)
        poses, skipped = planner.build({"bounds": bounds, "defaults": defaults}, {})
    for row in poses:
        for key, v in row.items():
            if key not in bounds or not bounds[key][0] <= v <= bounds[key][1]:
                raise CheckError(f"정의되지 않았거나 범위를 벗어나는 값입니다. {key}")

    def read() -> Values:
        rows = call("GetParameterValues", model)["Parameters"]
        result = {p["Id"]: number(p["Value"]) for p in rows}
        if len(rows) != len(result):
            raise CheckError("읽은 파라미터 ID가 중복되었습니다.")
        return result

    def send(values: Values) -> None:
        call("SetParameterValues", {**model, "Parameters": [
            {"Id": k, "Value": v} for k, v in sorted(values.items())]})

    before = read()
    keys = {key for row in poses for key in row}
    if before.keys() != bounds.keys():
        raise CheckError("파라미터 목록과 처음 읽은 ID가 달라 시험을 중단합니다.")
    if any(not bounds[k][0] <= v <= bounds[k][1] for k, v in before.items()):
        raise CheckError("현재값이 허용 범위를 벗어나 안전하게 복원할 수 없습니다.")
    rest = {k: before[k] for k in sorted(keys)}
    result: Record = {
        "file": path.name, "parameters": len(params), "values": before,
        "defaults": defaults, "skipped_roles": skipped,
        "bounds": bounds, "keyforms": {
            p["Id"]: [t["Value"] for t in p["Keyform"]]
            for p in params if isinstance(p.get("Keyform"), list)
        },
        "samples": [], "restored": None,
    }
    if not poses:
        return result
    touched = False
    start = time.monotonic()
    try:
        for idx, row in enumerate(poses):
            if target(call, path) != uid:
                raise CheckError("도중에 활성 모델이 바뀌었습니다.")
            # 모든 자세는 같은 시작점에서 비교한다. 앞 자세의 값을 물려받지 않는다.
            expected = {**rest, **row}
            touched = True
            send(expected)
            time.sleep(hold)
            actual = read()
            if actual.keys() != before.keys() or not matches(actual, {**before, **expected}):
                raise CheckError(f"자세 {idx + 1}의 요청값과 재조회값이 다릅니다.")
            result["samples"].append({k: actual[k] for k in rest})
    finally:
        if touched:
            try:
                if target(call, path) != uid:
                    raise CheckError("문서 전환")
                send(rest)
                time.sleep(max(0.08, hold))
                if target(call, path) != uid:
                    raise CheckError("문서 전환")
                call("ClearParameterValues", model)
                time.sleep(0.08)
                final = read()
                if target(call, path) != uid:
                    raise CheckError("문서 전환")
                if final.keys() != before.keys() or not matches(final, before):
                    raise CheckError("복원값 불일치")
                result["restored"] = True
            except Exception as exc:
                raise CheckError("초기 자세 복원 미확인. 저장하지 말고 시험 사본을 다시 여세요.") from exc
    result["seconds"] = round(time.monotonic() - start, 3)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("model", type=Path, help="현재 열려 있는 .cmo3 사본 경로")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--standard", action="store_true", help="표준 ID와 모델 범위로 자세를 생성해 미리보기 없이 즉시 적용")
    mode.add_argument("--poses", type=Path, help="지정한 JSON 자세 목록을 임시 적용")
    parser.add_argument("--port", type=int, default=22033)
    parser.add_argument("--wait", type=int, default=90, help="연동 허용 대기 초")
    parser.add_argument("--hold-ms", type=int, default=90)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 1 <= args.wait <= 600 or not 20 <= args.hold_ms <= 3000:
        parser.error("포트는 1~65535, 대기는 1~600초, 자세 유지는 20~3000 ms입니다.")
    try:
        from websockets.sync.client import connect
    except ImportError:
        print("이 도구에는 Python websockets 15 이상이 필요합니다.", file=sys.stderr)
        return 2
    try:
        path = args.model.resolve(strict=True)
        if path.suffix.lower() != ".cmo3" or not path.is_file():
            raise CheckError("편집 사본으로 실제 .cmo3 파일이 필요합니다.")
        poses = read_poses(args.poses)
        with connect(f"ws://127.0.0.1:{args.port}", proxy=None, open_timeout=4,
                     close_timeout=2, max_size=8_000_000) as ws:
            app = Client(ws)
            app.register(args.wait)
            report = run(app.call, path, poses, args.hold_ms / 1000, standard=args.standard)
        print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
        return 0
    except KeyboardInterrupt:
        print("중단됨. 저장 전 시험 사본의 자세를 확인하세요.", file=sys.stderr)
        return 130
    except CheckError as exc:
        print(str(exc), file=sys.stderr)
    except (OSError, ValueError, OverflowError, KeyError, TypeError, AttributeError) as exc:
        print("모델 경로, 입력, 로컬 연동 및 응답 형식을 확인하세요.", type(exc).__name__, file=sys.stderr)
    except Exception as exc:
        print("연동 중단. 시험 사본의 자세를 확인하세요.", type(exc).__name__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
