"""Fast-exit 3-host lifecycle hook entrypoint for rig-atelier."""
from __future__ import annotations

import json, os, sys


def _out(obj: dict[str, object]) -> int:
    sys.stdout.write(json.dumps(obj, ensure_ascii=True))
    sys.stdout.flush()
    return 0


def main() -> int:
    if os.environ.get("RIG_ATELIER_DISABLE_HOOKS") == "1":
        sys.stdout.write("{}")
        sys.stdout.flush()
        return 0
    try:
        # Decode JSON bytes directly so UTF BOMs from shell transports are handled.
        raw = getattr(sys.stdin, "buffer", sys.stdin).read()
        payload = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError):
        return _out({})
    if not isinstance(payload, dict):
        return _out({})

    is_agy = any(
        k in payload
        for k in ("toolCall", "continuationActive", "terminationReason", "hookEventName", "toolResponse")
    )
    event = str(
        payload.get("hookEventName")
        or payload.get("hook_event_name")
        or (
            "Stop"
            if any(k in payload for k in ("continuationActive", "stop_hook_active", "terminationReason"))
            else ("PostToolUse" if ("toolResponse" in payload or "tool_response" in payload) else "PreToolUse")
        )
    )
    if event == "Stop":
        if bool(payload.get("continuationActive") or payload.get("stop_hook_active")):
            return _out({"decision": "allow"} if is_agy else {})
        if is_agy and payload.get("terminationReason") and payload.get("terminationReason") != "NO_TOOL_CALL":
            return _out({"decision": "allow"})

    hooks_dir = os.path.dirname(os.path.abspath(__file__))
    if hooks_dir not in sys.path:
        sys.path.insert(0, hooks_dir)
    import _guard_core

    return _guard_core.dispatch(payload, is_agy, event)


if __name__ == "__main__":
    raise SystemExit(main())
