"""Shared path safety, strict JSON, and workspace state helpers."""
from __future__ import annotations
import json, math, os, stat, sys, tempfile
from pathlib import Path, PureWindowsPath
from typing import Any
GITIGNORE_BODY, _DIR_CACHE = "*\n", {}
def clear_dir_cache() -> None: _DIR_CACHE.clear()
def is_junction(path: Path) -> bool:
    fn = getattr(path, "is_junction", None)
    if callable(fn) and fn(): return True
    if sys.platform != "win32" and os.name != "nt": return False
    try: st = os.lstat(path)
    except OSError: return False
    tag = getattr(st, "st_reparse_tag", 0)
    return tag == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003) or bool(not callable(fn) and tag == 0
        and not stat.S_ISLNK(st.st_mode) and (getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)))
def is_link_or_junction(path: Path) -> bool:
    if path.is_symlink() or is_junction(path): return True
    try: st = os.lstat(path)
    except OSError: return False
    return stat.S_ISLNK(st.st_mode) or ((sys.platform == "win32" or os.name == "nt")
        and getattr(st, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C))
def classify_leaf(path: Path, *, allow_valid_symlink: bool = True) -> tuple[str | None, int]:
    if is_junction(path): return "junction", 0
    if is_link_or_junction(path):
        if not allow_valid_symlink: return "symlink", 0
        try: st = os.stat(path)
        except OSError: return "broken_symlink", 0
        return (None, st.st_size) if stat.S_ISREG(st.st_mode) else ("dir_symlink", 0)
    try: st = os.lstat(path)
    except FileNotFoundError: return "not_found", 0
    except OSError: return "io_error", 0
    return (None, st.st_size) if stat.S_ISREG(st.st_mode) else ("not_regular", 0)
def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out: raise ValueError(f"Duplicate JSON key: {k}")
        out[k] = v
    return out
def finite(raw: str) -> float:
    if not math.isfinite(val := float(raw)): raise ValueError("Non-finite JSON number")
    return val
def inside(root: Path, name: str) -> Path:
    if not isinstance(name, str) or not name or "\x00" in name or PureWindowsPath(name).anchor or ":" in name:
        raise ValueError("Reference outside model package")
    rel = name.replace("\\", "/")
    parts = [] if (rel.startswith("/") or rel.endswith("/")) else rel.split("/")
    if not parts or any(not p or p in (".", "..") or p != p.rstrip(" ") for p in parts): raise ValueError("Invalid relative asset reference")
    if not (base := root.resolve()).is_dir(): raise ValueError("Missing package root directory")
    cur = base
    for part in parts:
        if not cur.is_dir(): raise ValueError("Invalid directory component in reference")
        if part not in (_DIR_CACHE.get(cur) or ()): _DIR_CACHE[cur] = set(os.listdir(cur))
        if part not in _DIR_CACHE[cur]: raise ValueError(f"Path case mismatch or missing reference: {name}")
        cur = cur / part
        if is_link_or_junction(cur): raise ValueError(f"Linked or junction asset is not allowed: {name}")
    resolved = cur.resolve()
    if not resolved.is_relative_to(base) or not stat.S_ISREG(os.lstat(resolved).st_mode):
        raise ValueError("Missing file or reference outside model package")
    return resolved
def atomic_write_json(path: Path, data: Any, *, mode: int | None = None) -> None:
    if is_link_or_junction(path) or (os.path.lexists(path) and not stat.S_ISREG(os.lstat(path).st_mode)):
        raise ValueError(f"Symlink or junction path is not allowed: {path}")
    path.parent.mkdir(parents=True, exist_ok=True); tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as fh:
            tmp = Path(fh.name)
            if mode is not None and os.name == "posix": os.chmod(tmp, mode)
            json.dump(data, fh, ensure_ascii=True, allow_nan=False, indent=2); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp, path); tmp = None
        if mode is not None and os.name == "posix": os.chmod(path, mode)
    finally:
        if tmp is not None and not is_link_or_junction(tmp): tmp.unlink(missing_ok=True)
def ensure_state_dir(ws_root: Path, *, explicit: bool = False) -> Path | None:
    if not explicit and os.environ.get("RIG_ATELIER_FORCE_LEDGER") != "1" and (os.environ.get("CI") == "1" or "PYTEST_CURRENT_TEST" in os.environ): return None
    try:
        sdir = ws_root / ".rig-atelier"; sdir.mkdir(parents=True, exist_ok=True); gi = sdir / ".gitignore"
        if not gi.exists(): gi.write_text(GITIGNORE_BODY, encoding="utf-8")
        return sdir
    except OSError:
        if explicit: raise
def _try_row(raw: str) -> dict[str, Any] | None:
    try: return obj if isinstance(obj := json.loads(raw, parse_constant=finite, parse_float=finite), dict) else None
    except ValueError: return None
def append_ledger(ws_root: Path, record: dict[str, Any], *, explicit: bool = False, max_records: int = 500) -> Path | None:
    if (not explicit and not (ws_root / ".rig-atelier").is_dir() and os.environ.get("RIG_ATELIER_FORCE_LEDGER") != "1") or (sdir := ensure_state_dir(ws_root, explicit=explicit)) is None or is_link_or_junction(lpath := sdir / "qa_ledger.jsonl"): return None
    rows = [obj for raw in (lpath.read_text("utf-8", errors="replace").splitlines() if lpath.is_file() else ()) if (obj := _try_row(raw)) is not None]
    try: lpath.write_text("".join(json.dumps(r, ensure_ascii=True, allow_nan=False) + "\n" for r in (rows + [record])[-max_records:]), encoding="utf-8"); return lpath
    except OSError:
        if explicit: raise
