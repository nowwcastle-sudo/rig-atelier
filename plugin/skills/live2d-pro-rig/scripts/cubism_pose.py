"""Query or probe Live2D parameters via Cubism External API or VTube Studio Public API."""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import math
import os
import secrets
import shutil
import socket
import stat
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path
from typing import Any, Callable

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import _common

Record = dict[str, Any]
Values = dict[str, float]
Call = Callable[[str, Record], Record]

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_WS_BYTES = 8_000_000
MAX_JSON_BYTES = 16 * 1024 * 1024


class CheckError(Exception):
    """Short diagnostic message safe to show directly to callers."""


def number(value: object) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise CheckError("Expected a finite number.")
    return float(value)


unique = _common.unique
finite = _common.finite
_is_link = _common.is_link_or_junction


def _loads_strict(text: str) -> Any:
    try:
        return json.loads(
            text,
            object_pairs_hook=unique,
            parse_constant=finite,
            parse_float=finite,
        )
    except ValueError as exc:
        raise CheckError(str(exc)) from exc


def _check_leaf_file(path: Path, *, must_exist: bool = True, label: str = "Target path", allow_symlink: bool = False) -> int:
    err, size = _common.classify_leaf(path, allow_valid_symlink=allow_symlink)
    if err in ("junction", "symlink", "broken_symlink", "dir_symlink"):
        raise CheckError(f"Symlink or junction path is not allowed: {path}")
    if err == "not_found":
        if must_exist:
            raise CheckError(f"{label} not found: {path}")
        return 0
    if err is not None:
        raise CheckError(f"{label} must be a regular file: {path}")
    return size


def read_poses(path: Path | None) -> list[Values]:
    if path is None:
        return []
    size = _check_leaf_file(path, must_exist=True, label="Poses file", allow_symlink=True)
    if size > 1_000_000:
        raise CheckError("Poses JSON must be <= 1 MB.")
    raw = _loads_strict(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, list) or not 1 <= len(raw) <= 500:
        raise CheckError("Poses JSON must be a list of 1..500 pose objects.")
    if any(not isinstance(p, dict) or not p for p in raw):
        raise CheckError("Each pose must be a non-empty parameter map.")
    return [{k: number(v) for k, v in pose.items()} for pose in raw]


def load_token_cache(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    if _is_link(path):
        raise CheckError(f"Symlink or junction path is not allowed: {path}")
    if not os.path.lexists(path):
        return {}
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode) or st.st_size > 65_536:
        raise CheckError("Invalid token cache file.")
    data = _loads_strict(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or any(
        not isinstance(k, str) or not isinstance(v, str) for k, v in data.items()
    ):
        raise CheckError("Token cache must be a JSON object of string tokens.")
    return dict(data)


def save_token_cache(path: Path | None, runtime: str, token: str) -> None:
    if path is None or not token:
        return
    if _is_link(path):
        raise CheckError(f"Symlink or junction path is not allowed: {path}")
    cache = load_token_cache(path) if os.path.lexists(path) else {}
    cache[runtime] = token
    try:
        _common.atomic_write_json(path, cache, mode=0o600)
    except ValueError as exc:
        raise CheckError(str(exc)) from exc


class RFC6455Client:
    """Minimal pure-stdlib RFC 6455 WebSocket client over TCP loopback."""

    def __init__(
        self,
        host: str,
        port: int,
        path: str = "/",
        *,
        open_timeout: float = 4.0,
        close_timeout: float = 2.0,
        max_size: int = MAX_WS_BYTES,
    ):
        self.host = host
        self.port = port
        self.path = path
        self.open_timeout = open_timeout
        self.close_timeout = close_timeout
        self.max_size = max_size
        self.sock: socket.socket | None = None
        self._buf = bytearray()
        self._closed = False
        self._connect()

    def _connect(self) -> None:
        key_bytes = os.urandom(16)
        ws_key = base64.b64encode(key_bytes).decode("ascii")
        expected_accept = base64.b64encode(
            hashlib.sha1((ws_key + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")

        deadline = time.monotonic() + self.open_timeout
        sock = socket.create_connection((self.host, self.port), timeout=self.open_timeout)
        self.sock = sock
        try:
            req = (
                f"GET {self.path} HTTP/1.1\r\n"
                f"Host: {self.host}:{self.port}\r\n"
                f"Upgrade: websocket\r\n"
                f"Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {ws_key}\r\n"
                f"Sec-WebSocket-Version: 13\r\n"
                f"\r\n"
            ).encode("ascii")
            sock.settimeout(max(0.05, deadline - time.monotonic()))
            sock.sendall(req)

            raw = bytearray()
            while b"\r\n\r\n" not in raw:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise TimeoutError("WebSocket handshake timed out.")
                sock.settimeout(rem)
                chunk = sock.recv(4096)
                if not chunk:
                    raise ConnectionError("WebSocket handshake closed before completion.")
                raw.extend(chunk)
                if len(raw) > 65_536:
                    raise CheckError("WebSocket handshake response headers too large.")

            head_bytes, leftover = bytes(raw).split(b"\r\n\r\n", 1)
            self._buf = bytearray(leftover)
            lines = head_bytes.decode("latin-1").split("\r\n")
            status_parts = lines[0].split(" ", 2)
            if len(status_parts) < 2 or status_parts[1] != "101":
                raise CheckError(f"WebSocket upgrade rejected: {lines[0]}")

            headers: dict[str, str] = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            if headers.get("upgrade", "").lower() != "websocket":
                raise CheckError("Missing Upgrade: websocket header in handshake.")
            conn_tokens = [t.strip().lower() for t in headers.get("connection", "").split(",")]
            if "upgrade" not in conn_tokens:
                raise CheckError("Missing Connection: Upgrade header in handshake.")
            if headers.get("sec-websocket-accept") != expected_accept:
                raise CheckError("Invalid Sec-WebSocket-Accept digest in handshake.")
        except Exception:
            sock.close()
            self.sock = None
            raise

    def _recv_exact(self, n: int, deadline: float) -> bytes:
        if n == 0:
            return b""
        assert self.sock is not None
        while len(self._buf) < n:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError("WebSocket read timed out.")
            self.sock.settimeout(rem)
            chunk = self.sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise ConnectionError("WebSocket connection closed unexpectedly.")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _read_frame(self, deadline: float) -> tuple[bool, int, bytes]:
        b1, b2 = self._recv_exact(2, deadline)
        fin = bool(b1 & 0x80)
        rsv = (b1 >> 4) & 0x07
        if rsv != 0:
            raise CheckError("WebSocket protocol error: non-zero RSV bits.")
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        if masked:
            raise CheckError("WebSocket protocol error: server frame must not be masked.")
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._recv_exact(2, deadline))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._recv_exact(8, deadline))[0]
        if length > self.max_size:
            raise CheckError("WebSocket frame exceeds max message size.")
        if opcode >= 0x8 and (not fin or length > 125):
            raise CheckError("WebSocket protocol error: invalid control frame.")
        payload = self._recv_exact(length, deadline)
        return fin, opcode, payload

    def _send_frame(self, opcode: int, payload: bytes, *, fin: bool = True) -> None:
        assert self.sock is not None
        b1 = (0x80 if fin else 0) | (opcode & 0x0F)
        n = len(payload)
        if n < 126:
            header = struct.pack("!BB", b1, 0x80 | n)
        elif n <= 0xFFFF:
            header = struct.pack("!BBH", b1, 0x80 | 126, n)
        else:
            header = struct.pack("!BBQ", b1, 0x80 | 127, n)
        mask = os.urandom(4)
        if n:
            mask_rep = (mask * ((n // 4) + 1))[:n]
            masked = (int.from_bytes(payload, "little") ^ int.from_bytes(mask_rep, "little")).to_bytes(n, "little")
        else:
            masked = b""
        self.sock.sendall(header + mask + masked)

    def send(self, data: str | bytes) -> None:
        if isinstance(data, str):
            self._send_frame(0x1, data.encode("utf-8"))
        else:
            self._send_frame(0x2, data)

    def recv(self, timeout: float = 5.0) -> str | bytes:
        deadline = time.monotonic() + timeout
        msg_opcode: int | None = None
        fragments: list[bytes] = []
        total = 0
        while True:
            fin, opcode, payload = self._read_frame(deadline)
            if opcode == 0x9:
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x8:
                if not self._closed:
                    try:
                        self._send_frame(0x8, b"\x03\xe8")
                    except OSError:
                        pass
                    self._closed = True
                raise CheckError("WebSocket closed by server.")
            if opcode == 0x0:
                if msg_opcode is None:
                    raise CheckError("WebSocket protocol error: unexpected continuation frame.")
            elif opcode in (0x1, 0x2):
                if msg_opcode is not None:
                    raise CheckError("WebSocket protocol error: expected continuation frame.")
                msg_opcode = opcode
            else:
                raise CheckError(f"WebSocket protocol error: unsupported opcode {opcode}.")

            total += len(payload)
            if total > self.max_size:
                raise CheckError("WebSocket message exceeds max size.")
            fragments.append(payload)
            if fin:
                full = b"".join(fragments)
                if msg_opcode == 0x1:
                    try:
                        return full.decode("utf-8")
                    except UnicodeDecodeError as exc:
                        raise CheckError("Invalid UTF-8 in WebSocket text frame.") from exc
                return full

    def close(self) -> None:
        if self.sock is None:
            return
        if not self._closed:
            try:
                self.sock.settimeout(self.close_timeout)
                self._send_frame(0x8, b"\x03\xe8")
            except OSError:
                pass
            self._closed = True
        try:
            self.sock.close()
        except OSError:
            pass
        self.sock = None

    def __enter__(self) -> RFC6455Client:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class CubismClient:
    """Sequential JSON-RPC client for Cubism Editor External Application API."""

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
                raw = self.ws.recv(timeout=max(0.01, end - time.monotonic()))
            except TimeoutError as exc:
                raise CheckError(f"{method} timed out.") from exc
            if not isinstance(raw, str):
                raise CheckError(f"{method} received non-text WebSocket frame.")
            msg = _loads_strict(raw)
            if not isinstance(msg, dict):
                raise CheckError(f"{method} received non-object JSON payload.")
            if msg.get("Type") == "Event" or str(msg.get("RequestId")) != rid:
                continue
            if msg.get("Method") != method or msg.get("Type") != "Response":
                raise CheckError(f"{method} request failed; check Cubism version, approval, and edit mode.")
            return msg.get("Data") or {}
        raise CheckError(f"{method} timed out.")

    def register(self, wait: float, token_file: Path | None = None) -> None:
        cached = load_token_cache(token_file).get("cubism") if token_file else None
        if cached:
            try:
                label = "RigQA-" + secrets.token_hex(3)
                resp = self.call("RegisterPlugin", {"Name": label, "Token": cached})
                if self.call("GetIsApproval", {}).get("Result") is True:
                    tok = resp.get("Token") if isinstance(resp.get("Token"), str) and resp.get("Token") else cached
                    save_token_cache(token_file, "cubism", tok)
                    return
            except CheckError:
                pass

        label = "RigQA-" + secrets.token_hex(3)
        print(f"Approve Cubism plugin '{label}' in External Application Settings.",
              file=sys.stderr, flush=True)
        resp = self.call("RegisterPlugin", {"Name": label})
        new_tok = resp.get("Token") if isinstance(resp.get("Token"), str) and resp.get("Token") else None
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            approval = self.call("GetIsApproval", {})
            if approval.get("Result") is True:
                tok = approval.get("Token") if isinstance(approval.get("Token"), str) and approval.get("Token") else new_tok
                if token_file and tok:
                    save_token_cache(token_file, "cubism", tok)
                return
            time.sleep(min(0.5, max(0.01, deadline - time.monotonic())))
        raise CheckError("Cubism approval timed out; no parameters were modified.")


class VTSClient:
    """Sequential JSON-RPC client for VTube Studio Public API v1.0."""

    def __init__(self, ws: Any):
        self.ws = ws
        self.serial = 0

    def call(self, message_type: str, data: Record | None = None, *, timeout: float | None = None) -> Record:
        self.serial += 1
        rid = f"rig-{self.serial}"
        self.ws.send(json.dumps({
            "apiName": "VTubeStudioPublicAPI",
            "apiVersion": "1.0",
            "requestID": rid,
            "messageType": message_type,
            "data": data or {},
        }, allow_nan=False))
        wait_s = timeout if timeout is not None else (20.0 if message_type == "AuthenticationTokenRequest" else 5.0)
        end = time.monotonic() + wait_s
        expected_resp = (
            message_type[:-7] + "Response" if message_type.endswith("Request") else message_type
        )
        while time.monotonic() < end:
            try:
                raw = self.ws.recv(timeout=max(0.01, end - time.monotonic()))
            except TimeoutError as exc:
                raise CheckError(f"VTS {message_type} timed out.") from exc
            if not isinstance(raw, str):
                raise CheckError(f"VTS {message_type} received non-text frame.")
            msg = _loads_strict(raw)
            if not isinstance(msg, dict):
                raise CheckError(f"VTS {message_type} received non-object JSON payload.")
            if msg.get("requestID") != rid:
                continue
            mtype = msg.get("messageType")
            mdata = msg.get("data") or {}
            if not isinstance(mdata, dict):
                raise CheckError(f"VTS {message_type} returned invalid data payload.")
            if mtype == "APIError":
                err_id = mdata.get("errorID", "unknown")
                err_msg = mdata.get("message", "VTube Studio API error")
                raise CheckError(f"VTS APIError ({err_id}): {err_msg}")
            if mtype != expected_resp:
                raise CheckError(f"Unexpected VTS response '{mtype}' for {message_type}.")
            return mdata
        raise CheckError(f"VTS {message_type} timed out.")

    def authenticate(self, wait: float, token_file: Path | None = None) -> None:
        plugin_info = {"pluginName": "rig-atelier", "pluginDeveloper": "rig-atelier"}
        cached = load_token_cache(token_file).get("vts") if token_file else None
        if cached:
            try:
                resp = self.call("AuthenticationRequest", {**plugin_info, "authenticationToken": cached})
                if resp.get("authenticated") is True:
                    return
            except CheckError:
                pass

        print("Approve 'rig-atelier' plugin prompt in VTube Studio.", file=sys.stderr, flush=True)
        tok_resp = self.call("AuthenticationTokenRequest", plugin_info, timeout=wait)
        token = tok_resp.get("authenticationToken")
        if not isinstance(token, str) or not token:
            raise CheckError("VTube Studio did not return an authentication token.")
        auth_resp = self.call("AuthenticationRequest", {**plugin_info, "authenticationToken": token})
        if auth_resp.get("authenticated") is not True:
            reason = auth_resp.get("reason", "authentication denied")
            raise CheckError(f"VTube Studio authentication failed: {reason}")
        save_token_cache(token_file, "vts", token)


def _plan_standard_poses(bounds: dict[str, tuple[float, float]], defaults: Values) -> tuple[list[Values], list[str]]:
    planner_path = Path(__file__).resolve().with_name("plan_poses.py")
    spec = importlib.util.spec_from_file_location("rig_pose_plan", planner_path)
    if spec is None or spec.loader is None:
        raise CheckError("Unable to load sibling plan_poses.py.")
    planner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(planner)
    return planner.build({"bounds": bounds, "defaults": defaults}, {})


def target(call: Call, path: Path) -> str:
    if call("GetCurrentEditMode", {}).get("EditMode") != "Modeling":
        raise CheckError("Switch Cubism back to Modeling mode before running.")
    uid = call("GetCurrentModelUID", {}).get("ModelUID")
    docs = call("GetDocuments", {}).get("ModelingDocuments", [])
    resolved_path = path.resolve()
    hits = [
        d for d in docs
        if uid
        and isinstance(d, dict)
        and any(isinstance(v, dict) and v.get("ModelUID") == uid for v in d.get("Views", []))
        and d.get("DocumentFilePath")
        and Path(d["DocumentFilePath"]).resolve() == resolved_path
    ]
    if not uid or len(hits) != 1:
        raise CheckError("Active Cubism view does not match the specified .cmo3 file.")
    return uid


def matches(actual: Values, expected: Values, *, tolerance: float = 1e-3) -> bool:
    return all(
        k in actual and math.isclose(actual[k], v, rel_tol=1e-6, abs_tol=tolerance)
        for k, v in expected.items()
    )


def _resolve_state_dir(ws_dir: Path | None, *, explicit: bool = False) -> Path | None:
    if ws_dir is None or not ws_dir.is_dir():
        return None
    try:
        sdir = ws_dir / ".rig-atelier"
        if sdir.is_dir():
            gi = sdir / ".gitignore"
            if not gi.exists():
                gi.write_text(_common.GITIGNORE_BODY, encoding="utf-8")
            return sdir
        return _common.ensure_state_dir(ws_dir, explicit=explicit)
    except OSError:
        return None


def _write_state_json(
    ws_dir: Path | None, filename: str, payload: Record, *, explicit: bool = False
) -> Path | None:
    sdir = _resolve_state_dir(ws_dir, explicit=explicit)
    if sdir is None:
        return None
    dest = sdir / filename
    try:
        _common.atomic_write_json(dest, payload)
    except (OSError, ValueError):
        return None
    return dest


def _probe_cubism_structure(call: Call, model: Record) -> Record:
    out: Record = {}
    for rpc, key in (
        ("GetParameterStructure", "parameters"),
        ("GetPartStructure", "parts"),
        ("GetDeformerStructure", "deformers"),
    ):
        try:
            resp = call(rpc, model)
            out[key] = resp if isinstance(resp, dict) and resp else None
        except CheckError:
            out[key] = None
    out["supported"] = any(v is not None for v in out.values())
    return out


def _probe_vts_structure(call: Call) -> Record:
    out: Record = {}
    for rpc, payload, key in (
        ("ArtMeshListRequest", {}, "art_meshes"),
        ("ExpressionStateRequest", {"details": True}, "expressions"),
    ):
        try:
            resp = call(rpc, payload)
            out[key] = resp if isinstance(resp, dict) and resp else None
        except CheckError:
            out[key] = None
    out["supported"] = any(v is not None for v in out.values())
    return out


def restore_from_backup(
    call: Call,
    target_path_or_label: Path | str,
    backup_path: Path,
    *,
    runtime: str = "cubism",
    tolerance: float = 1e-3,
    hold: float = 0.08,
) -> Record:
    size = _check_leaf_file(backup_path, must_exist=True, label="Pose backup", allow_symlink=False)
    if size > 2_000_000:
        raise CheckError("Pose backup JSON exceeds 2 MB limit.")
    doc = _loads_strict(backup_path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict) or doc.get("runtime") != runtime:
        raise CheckError(f"Pose backup runtime mismatch (expected {runtime}).")
    raw_vals = doc.get("values")
    if not isinstance(raw_vals, dict) or not raw_vals:
        raise CheckError("Pose backup contains no baseline values.")
    baseline: Values = {str(k): number(v) for k, v in raw_vals.items()}

    if runtime == "cubism":
        assert isinstance(target_path_or_label, Path)
        if doc.get("file") and doc.get("file") != target_path_or_label.name:
            raise CheckError("Pose backup file name does not match target .cmo3.")
        uid = target(call, target_path_or_label)
        model = {"ModelUID": uid}
        call("SetParameterValues", {
            **model,
            "Parameters": [{"Id": k, "Value": v} for k, v in sorted(baseline.items())],
        })
        time.sleep(max(0.08, hold))
        if target(call, target_path_or_label) != uid:
            raise CheckError("Active document changed before clearing overrides.")
        call("ClearParameterValues", model)
        time.sleep(0.08)
        rows = call("GetParameterValues", model).get("Parameters")
        if not isinstance(rows, list):
            raise CheckError("Invalid parameter values response after backup restore.")
        final = {p["Id"]: number(p["Value"]) for p in rows if isinstance(p, dict) and isinstance(p.get("Id"), str)}
        if not matches(final, baseline, tolerance=tolerance):
            raise CheckError("Restored Cubism values do not match backup baseline.")
        file_label = target_path_or_label.name
    else:
        file_label = str(target_path_or_label)
        call("InjectParameterDataRequest", {
            "faceFound": True,
            "mode": "set",
            "parameterValues": [{"id": k, "value": v} for k, v in sorted(baseline.items())],
        })
        time.sleep(max(0.08, hold))
        resp = call("Live2DParameterListRequest", {})
        raw_params = resp.get("parameters") if resp.get("modelLoaded") is True else None
        if not isinstance(raw_params, list):
            raise CheckError("Unable to verify VTS parameters after backup restore.")
        final = {
            (p.get("name") or p.get("id")): number(p["value"])
            for p in raw_params if isinstance(p, dict) and isinstance(p.get("name") or p.get("id"), str)
        }
        if not matches(final, baseline, tolerance=tolerance):
            raise CheckError("Restored VTS values do not match backup baseline.")

    doc["restored"] = True
    doc["restored_ts"] = round(time.time(), 3)
    try:
        _common.atomic_write_json(backup_path, doc)
    except ValueError as exc:
        raise CheckError(str(exc)) from exc
    return {
        "runtime": runtime,
        "file": file_label,
        "parameters": len(baseline),
        "restored": True,
        "restored_from_backup": True,
    }


def _write_rgba_png(path: Path, width: int, height: int, rgba: bytes) -> None:
    if _is_link(path) or len(rgba) != width * height * 4:
        raise CheckError(f"Invalid PNG render output or buffer length: {path}")
    def _chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    mv = memoryview(rgba)
    raw = b"".join(b"\x00" + bytes(mv[y * width * 4 : (y + 1) * width * 4]) for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, level=1)) + _chunk(b"IEND", b""))


def render_poses_offline(
    model_path: Path, poses: list[Values], render_dir: Path, *,
    renderer: str, standard: bool = False, width: int = 512, height: int = 512, backend: Any = None,
) -> Record:
    _check_leaf_file(model_path, must_exist=True, label="Model descriptor", allow_symlink=True)
    if _is_link(render_dir) or (render_dir.exists() and not render_dir.is_dir()):
        raise CheckError(f"Render output directory must be a non-linked directory: {render_dir}")
    if width < 16 or height < 16 or width * height > 67_108_864:
        raise CheckError("Invalid render canvas dimensions.")
    if standard and not poses:
        import plan_poses as planner
        poses, _ = planner.build(planner.load_inventory(model_path), {})
    if not poses:
        raise CheckError("Specify --poses or --standard when using --renderer.")
    render_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    if renderer == "live2d-py":
        mod = backend
        if mod is None:
            try:
                import live2d.v3 as mod  # type: ignore[import-not-found]
            except ImportError as exc:
                raise CheckError("live2d-py is not installed; install live2d-py or export PNGs manually.") from exc
        mod.init()
        try:
            inst = mod.LAppModel()
            inst.LoadModelJson(str(model_path.resolve()))
            inst.Resize(width, height)
            for idx, pose in enumerate(poses):
                for pid, val in pose.items():
                    inst.SetParameterValue(pid, float(val), 1.0)
                inst.Update(); inst.Draw()
                out_png = render_dir / f"pose_{idx:03d}.png"
                _write_rgba_png(out_png, width, height, bytes(inst.ReadPixels(width, height)))
                written.append(str(out_png))
        finally:
            if hasattr(mod, "dispose"):
                mod.dispose()
    elif renderer == "p2l-player":
        if callable(backend):
            for idx, pose in enumerate(poses):
                out_png = render_dir / f"pose_{idx:03d}.png"
                _write_rgba_png(out_png, width, height, bytes(backend(model_path, pose, width, height)))
                written.append(str(out_png))
        else:
            exe = backend if isinstance(backend, str) else (shutil.which("p2l-player") or shutil.which("p2l-cli"))
            if not exe:
                raise CheckError("p2l-player executable not found on PATH.")
            for idx, pose in enumerate(poses):
                out_png = render_dir / f"pose_{idx:03d}.png"
                if _is_link(out_png):
                    raise CheckError(f"Refusing linked output PNG: {out_png}")
                proc = subprocess.run(
                    [exe, "render", str(model_path.resolve()), "--pose-json", json.dumps(pose),
                     "--width", str(width), "--height", str(height), "--out", str(out_png)],
                    capture_output=True, text=True, check=False, timeout=30,
                )
                if proc.returncode != 0 or not out_png.is_file():
                    raise CheckError(f"p2l-player failed on pose {idx + 1}: {proc.stderr.strip()}")
                written.append(str(out_png))
    else:
        raise CheckError(f"Unsupported renderer: {renderer}")
    return {"runtime": renderer, "renderer": renderer, "file": model_path.name, "dimensions": [width, height],
            "poses_rendered": len(written), "frames": written, "restored": True}


def run(
    call: Call,
    path: Path,
    poses: list[Values],
    hold: float,
    *,
    standard: bool = False,
    tolerance: float = 1e-3,
    timeout: float = 120.0,
    allow_idle_drift: bool = False,
    structure: bool = False,
    workspace_dir: Path | None = None,
) -> Record:
    uid = target(call, path)
    model = {"ModelUID": uid}
    params = call("GetParameters", model).get("Parameters")
    if not isinstance(params, list) or not params:
        raise CheckError("Active model returned no parameters.")
    bounds: dict[str, tuple[float, float]] = {}
    for p in params:
        if not isinstance(p, dict) or not isinstance(p.get("Id"), str):
            raise CheckError("Invalid parameter entry from GetParameters.")
        bounds[p["Id"]] = (number(p["Min"]), number(p["Max"]))
    if len(bounds) != len(params):
        raise CheckError("Duplicate parameter IDs returned by GetParameters.")
    defaults = {p["Id"]: number(p["Default"]) for p in params if "Default" in p}

    skipped: list[str] = []
    if standard:
        poses, skipped = _plan_standard_poses(bounds, defaults)

    for row in poses:
        for key, v in row.items():
            if key not in bounds or not bounds[key][0] <= v <= bounds[key][1]:
                raise CheckError(f"Pose value out of bounds or unknown parameter: {key}")

    def read() -> Values:
        rows = call("GetParameterValues", model).get("Parameters")
        if not isinstance(rows, list):
            raise CheckError("Invalid parameter values response.")
        result = {p["Id"]: number(p["Value"]) for p in rows if isinstance(p, dict) and isinstance(p.get("Id"), str)}
        if len(rows) != len(result):
            raise CheckError("Duplicate or invalid parameter IDs in readback.")
        return result

    def send(values: Values) -> None:
        call("SetParameterValues", {
            **model,
            "Parameters": [{"Id": k, "Value": v} for k, v in sorted(values.items())],
        })

    before = read()
    keys = {key for row in poses for key in row}
    if before.keys() != bounds.keys():
        raise CheckError("Parameter IDs changed between GetParameters and GetParameterValues.")
    if any(not bounds[k][0] <= v <= bounds[k][1] for k, v in before.items()):
        raise CheckError("Current parameter values are out of bounds; aborting safely.")
    rest = {k: before[k] for k in sorted(keys)}
    result: Record = {
        "runtime": "cubism",
        "file": path.name,
        "parameters": len(params),
        "values": before,
        "defaults": defaults,
        "skipped_roles": skipped,
        "bounds": bounds,
        "keyforms": {
            p["Id"]: [number(t["Value"]) for t in p["Keyform"] if isinstance(t, dict) and "Value" in t]
            for p in params if isinstance(p.get("Keyform"), list)
        },
        "samples": [],
        "restored": None,
    }
    if structure:
        result["structure"] = _probe_cubism_structure(call, model)
    ws_root = workspace_dir if workspace_dir is not None else path.parent
    if not poses:
        _write_state_json(ws_root, "cubism_inventory.json", {
            "runtime": "cubism",
            "file": path.name,
            "ts": round(time.time(), 3),
            "bounds": {k: list(v) for k, v in bounds.items()},
            "defaults": defaults,
            "values": before,
        })
        return result

    backup_doc: Record = {
        "runtime": "cubism",
        "file": path.name,
        "ts": round(time.time(), 3),
        "values": before,
        "bounds": {k: list(v) for k, v in bounds.items()},
        "restored": False,
    }
    backup_file = _write_state_json(ws_root, "last_pose_backup.json", backup_doc, explicit=True)

    touched = False
    start = time.monotonic()
    deadline = start + timeout
    primary_exc: BaseException | None = None
    try:
        for idx, row in enumerate(poses):
            if time.monotonic() >= deadline:
                raise CheckError(f"Timeout ({timeout}s) exceeded at pose {idx + 1}.")
            expected = {**rest, **row}
            touched = True
            send(expected)
            time.sleep(hold)
            actual = read()
            check_map = expected if allow_idle_drift else {**before, **expected}
            if actual.keys() != before.keys() or not matches(actual, check_map, tolerance=tolerance):
                raise CheckError(f"Pose {idx + 1} readback mismatch (tolerance {tolerance}).")
            result["samples"].append({k: actual[k] for k in rest})
    except BaseException as exc:
        primary_exc = exc
        raise
    finally:
        if touched:
            try:
                if target(call, path) != uid:
                    raise CheckError("Active document changed before restoration.")
                send(rest)
                time.sleep(max(0.08, hold))
                if target(call, path) != uid:
                    raise CheckError("Active document changed before clearing overrides.")
                call("ClearParameterValues", model)
                time.sleep(0.08)
                final = read()
                if target(call, path) != uid:
                    raise CheckError("Active document changed during restoration.")
                restore_map = rest if allow_idle_drift else before
                if final.keys() != before.keys() or not matches(final, restore_map, tolerance=tolerance):
                    raise CheckError("Restored parameter values do not match baseline.")
                result["restored"] = True
                if backup_file is not None:
                    backup_doc["restored"] = True
                    backup_doc["restored_ts"] = round(time.time(), 3)
                    try:
                        _common.atomic_write_json(backup_file, backup_doc)
                    except (OSError, ValueError):
                        pass
            except Exception as restore_exc:
                if primary_exc is None:
                    raise CheckError(
                        "Failed to verify baseline restoration; do not save and reopen test copy."
                    ) from restore_exc

    result["seconds"] = round(time.monotonic() - start, 3)
    return result


def run_vts(
    call: Call,
    target_label: str,
    poses: list[Values],
    hold: float,
    *,
    standard: bool = False,
    tolerance: float = 1e-3,
    timeout: float = 120.0,
    allow_idle_drift: bool = False,
    structure: bool = False,
    workspace_dir: Path | None = None,
) -> Record:
    def read_params() -> tuple[Record, list[Record], dict[str, tuple[float, float]], Values, Values]:
        resp = call("Live2DParameterListRequest", {})
        if resp.get("modelLoaded") is not True:
            raise CheckError("No Live2D model is currently loaded in VTube Studio.")
        raw_params = resp.get("parameters")
        if not isinstance(raw_params, list) or not raw_params:
            raise CheckError("VTube Studio returned an empty or invalid Live2D parameter list.")
        bounds: dict[str, tuple[float, float]] = {}
        defaults: Values = {}
        values: Values = {}
        for p in raw_params:
            if not isinstance(p, dict):
                raise CheckError("Invalid parameter object from VTube Studio.")
            pid = p.get("name") or p.get("id")
            if not isinstance(pid, str) or not pid or pid in bounds:
                raise CheckError("Missing or duplicate parameter name/id in VTube Studio response.")
            bounds[pid] = (number(p["min"]), number(p["max"]))
            defaults[pid] = number(p.get("defaultValue", 0.0))
            values[pid] = number(p["value"])
        return resp, raw_params, bounds, defaults, values

    resp, raw_params, bounds, defaults, before = read_params()
    skipped: list[str] = []
    if standard:
        poses, skipped = _plan_standard_poses(bounds, defaults)

    for row in poses:
        for key, v in row.items():
            if key not in bounds or not bounds[key][0] <= v <= bounds[key][1]:
                raise CheckError(f"Pose value out of bounds or unknown parameter: {key}")

    keys = {key for row in poses for key in row}
    rest = {k: before[k] for k in sorted(keys)}
    result: Record = {
        "runtime": "vts",
        "file": target_label,
        "model_name": resp.get("modelName", ""),
        "model_id": resp.get("modelID", ""),
        "parameters": len(raw_params),
        "values": before,
        "defaults": defaults,
        "skipped_roles": skipped,
        "bounds": bounds,
        "samples": [],
        "restored": None,
    }
    if structure:
        result["structure"] = _probe_vts_structure(call)
    if not poses:
        _write_state_json(workspace_dir, "cubism_inventory.json", {
            "runtime": "vts",
            "file": target_label,
            "ts": round(time.time(), 3),
            "bounds": {k: list(v) for k, v in bounds.items()},
            "defaults": defaults,
            "values": before,
        })
        return result

    backup_doc: Record = {
        "runtime": "vts",
        "file": target_label,
        "ts": round(time.time(), 3),
        "values": before,
        "bounds": {k: list(v) for k, v in bounds.items()},
        "restored": False,
    }
    backup_file = _write_state_json(workspace_dir, "last_pose_backup.json", backup_doc, explicit=True)

    touched = False
    start = time.monotonic()
    deadline = start + timeout
    primary_exc: BaseException | None = None
    try:
        for idx, row in enumerate(poses):
            if time.monotonic() >= deadline:
                raise CheckError(f"Timeout ({timeout}s) exceeded at pose {idx + 1}.")
            expected = {**rest, **row}
            touched = True
            call("InjectParameterDataRequest", {
                "faceFound": True,
                "mode": "set",
                "parameterValues": [{"id": k, "value": v} for k, v in sorted(expected.items())],
            })
            time.sleep(hold)
            _, _, _, _, actual = read_params()
            check_map = expected if allow_idle_drift else {**before, **expected}
            if actual.keys() != before.keys() or not matches(actual, check_map, tolerance=tolerance):
                raise CheckError(f"Pose {idx + 1} readback mismatch (tolerance {tolerance}).")
            result["samples"].append({k: actual[k] for k in rest})
    except BaseException as exc:
        primary_exc = exc
        raise
    finally:
        if touched:
            try:
                call("InjectParameterDataRequest", {
                    "faceFound": True,
                    "mode": "set",
                    "parameterValues": [{"id": k, "value": v} for k, v in sorted(rest.items())],
                })
                time.sleep(max(0.08, hold))
                _, _, _, _, final = read_params()
                restore_map = rest if allow_idle_drift else before
                if final.keys() != before.keys() or not matches(final, restore_map, tolerance=tolerance):
                    raise CheckError("Restored VTube Studio parameter values do not match baseline.")
                result["restored"] = True
                if backup_file is not None:
                    backup_doc["restored"] = True
                    backup_doc["restored_ts"] = round(time.time(), 3)
                    try:
                        _common.atomic_write_json(backup_file, backup_doc)
                    except (OSError, ValueError):
                        pass
            except Exception as restore_exc:
                if primary_exc is None:
                    raise CheckError("Failed to verify baseline restoration in VTube Studio.") from restore_exc

    result["seconds"] = round(time.monotonic() - start, 3)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("model", type=Path, help="Target .cmo3 file (cubism) or .vtube.json/.model3.json/model name (vts)")
    parser.add_argument("--runtime", choices=("cubism", "vts"), default="cubism", help="Target runtime API")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--standard", action="store_true", help="Generate and probe standard Live2D + VBridger poses")
    mode.add_argument("--poses", type=Path, help="Apply poses from a JSON pose array")
    mode.add_argument("--restore-from-backup", action="store_true", help="Restore live parameters from .rig-atelier/last_pose_backup.json")
    parser.add_argument("--backup-file", type=Path, default=None, help="Explicit pose backup JSON path for --restore-from-backup")
    parser.add_argument("--structure", action="store_true", help="Opt-in Cubism 5.4 Alpha structure or VTS ArtMesh/Expression read-only probe")
    parser.add_argument("--renderer", choices=("live2d-py", "p2l-player"), default=None, help="Optional offline headless pose renderer")
    parser.add_argument("--render-dir", type=Path, default=None, help="Output directory for --renderer PNG frames")
    parser.add_argument("--canvas-size", type=int, nargs=2, default=[512, 512], metavar=("W", "H"), help="Canvas size for --renderer (default: 512 512)")
    parser.add_argument("--allow-live-drive", action="store_true", help="Explicit authorization flag for live parameter mutation")
    parser.add_argument("--port", type=int, default=None, help="WebSocket port (default: 22033 cubism, 8001 vts)")
    parser.add_argument("--wait", type=int, default=90, help="Approval wait timeout in seconds (1..600)")
    parser.add_argument("--hold-ms", type=int, default=90, help="Hold duration per pose in ms (20..3000)")
    parser.add_argument("--tolerance", type=float, default=1e-3, help="Readback absolute tolerance (default: 1e-3)")
    parser.add_argument("--timeout", type=float, default=120.0, help="Overall probe timeout in seconds (1..1800)")
    parser.add_argument("--token-file", type=Path, default=None, help="Opt-in runtime-keyed JSON token cache path")
    parser.add_argument("--allow-idle-drift", action="store_true", help="Verify only driven parameter keys on readback")
    args = parser.parse_args()

    port = args.port if args.port is not None else (22033 if args.runtime == "cubism" else 8001)
    if not 1 <= port <= 65535:
        parser.error("Port must be in range 1..65535.")
    if not 1 <= args.wait <= 600:
        parser.error("--wait must be in range 1..600.")
    if not 20 <= args.hold_ms <= 3000:
        parser.error("--hold-ms must be in range 20..3000.")
    if not math.isfinite(args.tolerance) or args.tolerance < 0:
        parser.error("--tolerance must be a non-negative finite number.")
    if not math.isfinite(args.timeout) or not 1 <= args.timeout <= 1800:
        parser.error("--timeout must be in range 1..1800.")

    try:
        poses = read_poses(args.poses)
        if args.renderer is not None:
            if args.render_dir is None:
                raise CheckError("--render-dir is required when --renderer is specified.")
            report = render_poses_offline(
                args.model,
                poses,
                args.render_dir,
                renderer=args.renderer,
                standard=args.standard,
                width=args.canvas_size[0],
                height=args.canvas_size[1],
            )
            print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
            return 0

        if args.token_file is not None:
            _check_leaf_file(args.token_file, must_exist=False, label="Token cache")

        if args.runtime == "cubism":
            _check_leaf_file(args.model, must_exist=True, label="Cubism model")
            path = args.model.resolve(strict=True)
            if path.suffix.lower() != ".cmo3":
                raise CheckError("Cubism runtime requires an existing .cmo3 file.")
            with RFC6455Client("127.0.0.1", port, "/", open_timeout=4.0, close_timeout=2.0, max_size=MAX_WS_BYTES) as ws:
                app = CubismClient(ws)
                app.register(args.wait, token_file=args.token_file)
                if args.restore_from_backup:
                    bpath = args.backup_file or (path.parent / ".rig-atelier" / "last_pose_backup.json")
                    report = restore_from_backup(
                        app.call, path, bpath, runtime="cubism", tolerance=args.tolerance, hold=args.hold_ms / 1000.0
                    )
                else:
                    report = run(
                        app.call,
                        path,
                        poses,
                        args.hold_ms / 1000.0,
                        standard=args.standard,
                        tolerance=args.tolerance,
                        timeout=args.timeout,
                        allow_idle_drift=args.allow_idle_drift,
                        structure=args.structure,
                        workspace_dir=path.parent,
                    )
        else:
            if _is_link(args.model):
                raise CheckError(f"Symlink or junction path is not allowed: {args.model}")
            ws_vts: Path | None = None
            if args.model.exists():
                st = os.lstat(args.model)
                if not stat.S_ISREG(st.st_mode):
                    raise CheckError("VTS target path must be a regular file.")
                resolved_vts = args.model.resolve(strict=True)
                target_label = resolved_vts.name
                ws_vts = resolved_vts.parent
            else:
                raw_str = str(args.model)
                if any(sep in raw_str for sep in ("/", "\\", ":")) or raw_str.lower().endswith(".json"):
                    raise CheckError(f"VTS target file not found: {args.model}")
                target_label = raw_str
                ws_vts = Path.cwd()
            with RFC6455Client("127.0.0.1", port, "/", open_timeout=4.0, close_timeout=2.0, max_size=MAX_WS_BYTES) as ws:
                vts = VTSClient(ws)
                vts.authenticate(args.wait, token_file=args.token_file)
                if args.restore_from_backup:
                    bpath = args.backup_file or ((ws_vts or Path.cwd()) / ".rig-atelier" / "last_pose_backup.json")
                    report = restore_from_backup(
                        vts.call, target_label, bpath, runtime="vts", tolerance=args.tolerance, hold=args.hold_ms / 1000.0
                    )
                else:
                    report = run_vts(
                        vts.call,
                        target_label,
                        poses,
                        args.hold_ms / 1000.0,
                        standard=args.standard,
                        tolerance=args.tolerance,
                        timeout=args.timeout,
                        allow_idle_drift=args.allow_idle_drift,
                        structure=args.structure,
                        workspace_dir=ws_vts,
                    )

        print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
        return 0
    except KeyboardInterrupt:
        print("Interrupted; verify target model parameters before saving.", file=sys.stderr)
        return 130
    except CheckError as exc:
        err_msg = str(exc)
    except (OSError, ValueError, OverflowError, KeyError, TypeError, AttributeError) as exc:
        err_msg = f"Probe failed ({type(exc).__name__}): {exc}"
    except Exception as exc:
        err_msg = f"Unexpected probe error ({type(exc).__name__}): {exc}"
    print(
        json.dumps(
            {
                "ok": False,
                "errors": [err_msg],
                "craft_remediation": (
                    "Confirm the target .cmo3/VTS model is open in Modeling mode on a regular non-junction path.\n"
                    "Run cubism_pose.py <target> --restore-from-backup if a prior live pose probe interrupted restoration."
                ),
            },
            ensure_ascii=True,
            allow_nan=False,
        ),
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
