"""Issue and score a private, offline, synthetic visual localization exercise."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import struct
from typing import Any
import zlib


WIDTH, HEIGHT, FRAMES = 152, 176, 7
PAPER, DIVIDER, INK, HAIR, LIGHT, SKIN, SHADE, WHITE, IRIS, CLOTH, FADE = range(11)
PALETTE = bytes.fromhex("edf1ee d2dedc 22293e 354663 657e9a f6d2b4 ca8e79 "
                        "fff8ef 097f82 278689 8fa1b1")
MOTIFS = ("loop", "occlusion")
REGIONS = {
    "widening": ("face",),
    "ghost": ("left_hair", "right_hair"),
    "pop": ("left_eye", "right_eye"),
    "gap": ("collar",),
}


def frame(case: dict, index: int) -> list[bytearray]:
    """Draw one frame in screen coordinates. Mirror the whole drawing last."""
    rows = [bytearray([PAPER]) * WIDTH for _ in range(HEIGHT)]

    def oval(x: int, y: int, rx: int, ry: int, color: int) -> None:
        for dy in range(-ry, ry + 1):
            if 0 <= y + dy < HEIGHT:
                r = math.isqrt(rx * rx * (ry * ry - dy * dy) // (ry * ry))
                rows[y + dy][x - r:x + r + 1] = bytes([color]) * (2 * r + 1)

    def outlined(x: int, y: int, rx: int, ry: int, color: int) -> None:
        oval(x, y, rx, ry, INK)
        oval(x, y, rx - 2, ry - 2, color)

    event = case["finding"] if index == case["frame"] else "clear"
    step = index - 4
    x = WIDTH // 2 + 2 * step
    spread = 14 if event == "widening" else 0
    # Shoulder, collar and neck overlap in every intact frame.
    outlined(76, 184, 55, 38, CLOTH)
    outlined(76, 150, 29, 10, LIGHT)
    for y in range(111, 131 if event == "gap" else 147):
        rows[y][62:91] = bytes([INK] * 2 + [SHADE] * 25 + [INK] * 2)

    if case["motif"] == "loop":
        oval(x - 32 - spread, 31, 15, 17, INK)
        oval(x - 32 - spread, 31, 10, 12, PAPER)
    outlined(x, 63, 46 + spread, 54, HAIR)
    outlined(x, 78, 40 + spread, 48, SKIN)
    # A shared, gradual blink. The injected pop affects just one eyelid.
    for side in (-1, 1):
        eye = x + side * 16 + step
        radius = 3 * abs(step) + 1
        if event == "pop" and side == 1:
            radius = 14
        if radius == 1:
            oval(eye, 82, 11, 1, INK)
        else:
            oval(eye, 82, 11, radius, INK)
            oval(eye, 82, 9, radius - 2, WHITE)
            oval(eye, 82, 5, radius - 2, IRIS)
            oval(eye + 1, 82, 2, radius - 2, INK)
            oval(eye + 2, 82 - radius // 3, 1, 1, WHITE)
    oval(x + step, 96, 2, 1, SHADE)
    oval(x + step, 105, 6, 1, INK)
    outlined(x, 42, 40 + spread, 21, HAIR)
    oval(x - 9, 36, 16, 3, LIGHT)
    for side in (-1, 1):
        lock = x + side * (39 + spread)
        if side == 1 and event == "ghost":
            oval(lock + 14, 83, 8, 33, LIGHT)
            oval(lock + 14, 83, 6, 31, FADE)
        outlined(lock, 83, 8, 33, HAIR)
        oval(lock, 77, 2, 17, LIGHT)
    if case["motif"] == "occlusion":
        # A fringe slides continuously across the opposite eye.
        outlined(x - 25 + 2 * step, 62, 12, 34, HAIR)
    if case["mirror"]:
        for row in rows:
            row.reverse()
    return rows


def chunk(name: bytes, payload: bytes) -> bytes:
    return (struct.pack(">I", len(payload)) + name + payload
            + struct.pack(">I", zlib.crc32(name + payload)))


def sheet(case: dict) -> bytes:
    """Fixed-size indexed PNG. No variable metadata or compression-length cues."""
    cells = [frame(case, i) for i in range(1, FRAMES + 1)]
    scanlines = bytearray()
    for row in zip(*cells):
        scanlines.append(0)
        scanlines.extend(bytes([DIVIDER]).join(row))
    header = struct.pack(">2I5B", (WIDTH + 1) * FRAMES - 1, HEIGHT, 8, 3, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"PLTE", PALETTE)
            + chunk(b"IDAT", zlib.compress(scanlines, level=0)) + chunk(b"IEND", b""))


def draw_cases() -> dict[str, dict]:
    rng = secrets.SystemRandom()
    motifs = list(MOTIFS) * 2
    rng.shuffle(motifs)
    # Vary time and side. Keep both endpoints and the blink's neighbors intact.
    middle = rng.sample([3, 4, 5], 2)
    other = rng.sample([2, 3, 4, 5, 6], 2)
    cases = []
    for finding in REGIONS:
        at = (middle if finding in ("widening", "pop") else other).pop()
        cases.append((finding, at, motifs.pop()))
    cases.extend(("clear", None, motif) for motif in MOTIFS)
    rng.shuffle(cases)
    coded = {}
    for finding, at, motif in cases:
        code = secrets.token_hex(5)
        while code in coded:
            code = secrets.token_hex(5)
        coded[code] = {"finding": finding, "frame": at, "motif": motif,
                       "mirror": rng.choice([False, True])}
    return coded


def dump(path: Path, data: dict) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")


def issue(root: Path) -> dict:
    root.mkdir(mode=0o700)
    public = root / "public"
    public.mkdir()
    cases = draw_cases()
    for code, case in cases.items():
        with (public / f"{code}.png").open("xb") as stream:
            stream.write(sheet(case))
    dump(root / "key.json", {"version": 1, "cases": cases})
    dump(root / "answers.json", {"read_sha256": "", "answers": dict.fromkeys(cases)})
    return {"sheets": len(cases), "frames_per_sheet": FRAMES}


def unique(fields: list[tuple[str, Any]]) -> dict:
    result = dict(fields)
    if len(result) != len(fields):
        raise ValueError("duplicate JSON field or sheet ID")
    return result


def load(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def validate_cases(root: Path) -> dict:
    key = load(root / "key.json")
    cases = key.get("cases")
    if (set(key) != {"version", "cases"} or type(key["version"]) is not int
            or key["version"] != 1 or not isinstance(cases, dict) or len(cases) != 6):
        raise ValueError("invalid calibration key")
    for code, case in cases.items():
        if (not re.fullmatch("[0-9a-f]{10}", code) or not isinstance(case, dict)
                or set(case) != {"finding", "frame", "mirror", "motif"}
                or type(case["mirror"]) is not bool or case["motif"] not in MOTIFS):
            raise ValueError("invalid calibration case")
        finding, at = case["finding"], case["frame"]
        if finding == "clear":
            if at is not None:
                raise ValueError("invalid control")
        elif (not isinstance(finding, str) or finding not in REGIONS
              or type(at) is not int or at not in range(2, FRAMES)
              or (finding in ("widening", "pop") and at not in (3, 4, 5))):
            raise ValueError("invalid calibration event")
    if (Counter(c["finding"] for c in cases.values()) != Counter([*REGIONS, "clear", "clear"])
            or {c["motif"] for c in cases.values() if c["finding"] == "clear"} != set(MOTIFS)):
        raise ValueError("incomplete calibration set")
    public = root / "public"
    if {p.name for p in public.iterdir()} != {f"{code}.png" for code in cases}:
        raise ValueError("changed public set")
    for code, case in cases.items():
        if (public / f"{code}.png").read_bytes() != sheet(case):
            raise ValueError("changed public sheet")
    return cases


def observation(answer: Any) -> str:
    if not isinstance(answer, dict):
        raise ValueError("every sheet requires one coded observation")
    finding = answer.get("finding")
    if finding in ("clear", "unresolved") and set(answer) == {"finding"}:
        return finding
    if (not isinstance(finding, str) or finding not in REGIONS
            or set(answer) != {"finding", "frame", "region"}
            or type(answer["frame"]) is not int or answer["frame"] not in range(1, FRAMES + 1)
            or answer["region"] not in REGIONS[finding]):
        raise ValueError("invalid observation or missing location")
    return finding


def verify_read(path: Path, cases: dict, expected: str) -> str:
    transcript = path.read_bytes()
    digest = hashlib.sha256(transcript).hexdigest()
    if digest != expected:
        raise ValueError("first read changed")
    text = transcript.decode("utf-8-sig")
    labels = list(re.finditer(r"\b([0-9a-f]{10})\b(?i:\.png)?", text))
    if Counter(m[1] for m in labels) != Counter(cases.keys()):
        raise ValueError("include each sheet ID once in the first read")
    # Check for actual text after each ID. Coding the meaning remains a human task.
    ends = [m.start() for m in labels[1:]] + [len(text)]
    for label, end in zip(labels, ends):
        if not any(c.isalpha() for c in text[label.end():end]):
            raise ValueError("missing first observation")
    return digest


def score(root: Path, path: Path) -> dict:
    cases = validate_cases(root)
    data = load(path)
    answers = data.get("answers")
    if (set(data) != {"read_sha256", "answers"} or not isinstance(answers, dict)
            or answers.keys() != cases.keys()):
        raise ValueError("supply exactly the issued IDs and read_sha256")
    digest = verify_read(root / "read.txt", cases, data["read_sha256"])
    missed, false, controls, unresolved = [], [], [], []
    for code, case in cases.items():
        answer = answers[code]
        finding = observation(answer)
        if finding == "unresolved":
            unresolved.append(code)
        target = case["finding"]
        if target == "clear":
            if finding != "clear":
                controls.append(code)
        else:
            region = REGIONS[target][0 if case["mirror"] else -1]
            if (finding == target and answer["frame"] == case["frame"]
                    and answer["region"] == region):
                continue
            missed.append(code)
        if finding in REGIONS:
            false.append(code)
    return {"qualified": not missed and not controls, "read_sha256": digest,
            "recall": 1 - len(missed) / len(REGIONS), "false_positives": len(false),
            "missed_ids": missed, "false_positive_ids": false, "failed_control_ids": controls,
            "unresolved_ids": unresolved}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("issue").add_argument("root", type=Path)
    scoring = commands.add_parser("score")
    scoring.add_argument("root", type=Path)
    scoring.add_argument("answers", type=Path)
    args = parser.parse_args()
    try:
        result = issue(args.root) if args.command == "issue" else score(args.root, args.answers)
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    return 0 if result.get("qualified", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
