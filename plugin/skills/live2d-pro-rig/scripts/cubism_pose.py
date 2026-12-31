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
import socket
import stat
import struct
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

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


def unique(pairs: list[tuple[str, Any]]) -> Record:
    out: Record = {}
    for key, val in pairs:
        if key in out:
            raise CheckError("Duplicate JSON key detected.")
        out[key] = val
    return out


def finite(raw: str) -> float:
    val = float(raw)
    if not math.isfinite(val):
        raise CheckError("Non-finite JSON number detected.")
    return val


def _loads_strict(text: str) -> Any:
    return json.loads(
        text,
        object_pairs_hook=unique,
        parse_constant=finite,
        parse_float=finite,
    )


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


def _check_leaf_file(path: Path, *, must_exist: bool = True, label: str = "Target path") -> None:
    if _is_link(path):
        raise CheckError(f"Symlink or junction path is not allowed: {path}")
    if os.path.lexists(path):
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode):
            raise CheckError(f"{label} must be a regular file: {path}")
    elif must_exist:
        raise CheckError(f"{label} not found: {path}")


def read_poses(path: Path | None) -> list[Values]:
    if path is None:
        return []
    _check_leaf_file(path, must_exist=True, label="Poses file")
    if os.lstat(path).st_size > 1_000_000:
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
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.parent.is_dir():
        raise CheckError("Token cache parent directory is invalid.")
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            if os.name == "posix":
                os.chmod(tmp_path, 0o600)
            handle.write(json.dumps(cache, ensure_ascii=True, indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
        if os.name == "posix":
            os.chmod(path, 0o600)
    finally:
        if tmp_path is not None and not _is_link(tmp_path):
            tmp_path.unlink(missing_ok=True)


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
            if opcode == 0x9:  # Ping
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:  # Pong
                continue
            if opcode == 0x8:  # Close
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
    if not poses:
        return result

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
    if not poses:
        return result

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
                report = run(
                    app.call,
                    path,
                    poses,
                    args.hold_ms / 1000.0,
                    standard=args.standard,
                    tolerance=args.tolerance,
                    timeout=args.timeout,
                    allow_idle_drift=args.allow_idle_drift,
                )
        else:
            if _is_link(args.model):
                raise CheckError(f"Symlink or junction path is not allowed: {args.model}")
            if args.model.exists():
                st = os.lstat(args.model)
                if not stat.S_ISREG(st.st_mode):
                    raise CheckError("VTS target path must be a regular file.")
                target_label = args.model.resolve(strict=True).name
            else:
                raw_str = str(args.model)
                if any(sep in raw_str for sep in ("/", "\\", ":")) or raw_str.lower().endswith(".json"):
                    raise CheckError(f"VTS target file not found: {args.model}")
                target_label = raw_str
            with RFC6455Client("127.0.0.1", port, "/", open_timeout=4.0, close_timeout=2.0, max_size=MAX_WS_BYTES) as ws:
                vts = VTSClient(ws)
                vts.authenticate(args.wait, token_file=args.token_file)
                report = run_vts(
                    vts.call,
                    target_label,
                    poses,
                    args.hold_ms / 1000.0,
                    standard=args.standard,
                    tolerance=args.tolerance,
                    timeout=args.timeout,
                    allow_idle_drift=args.allow_idle_drift,
                )

        print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
        return 0
    except KeyboardInterrupt:
        print("Interrupted; verify target model parameters before saving.", file=sys.stderr)
        return 130
    except CheckError as exc:
        print(str(exc), file=sys.stderr)
    except (OSError, ValueError, OverflowError, KeyError, TypeError, AttributeError) as exc:
        print(f"Probe failed ({type(exc).__name__}): {exc}", file=sys.stderr)
    except Exception as exc:
        print(f"Unexpected probe error ({type(exc).__name__}): {exc}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
