"""Shared deterministic IO helpers for writing-latex (Python 3.10+, stdlib only)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def read_text_meta(path):
    """Read a UTF-8 text file and report its newline style and BOM.

    Returns a dict with keys: text (LF-normalised), newline, bom, bytes.
    Raises ValueError with a readable message when the file is not UTF-8.
    """
    p = Path(path)
    data = p.read_bytes()
    bom = data.startswith(b"\xef\xbb\xbf")
    body = data[3:] if bom else data
    try:
        raw = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"{p.name}: not valid UTF-8 (first bad byte at offset {exc.start})"
        ) from None
    newline = "\r\n" if "\r\n" in raw else ("\r" if "\r" in raw else "\n")
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    return {"text": text, "newline": newline, "bom": bom, "bytes": data}


def encode_lines(lines, newline="\n", bom=False) -> bytes:
    text = "\n".join(lines)
    if newline != "\n":
        text = text.replace("\n", newline)
    raw = text.encode("utf-8")
    return (b"\xef\xbb\xbf" + raw) if bom else raw


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False)


def dump_json(path, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + "\n"
    p.write_bytes(payload.encode("utf-8"))


def load_json(path):
    p = Path(path)
    try:
        return json.loads(p.read_text("utf-8"))
    except FileNotFoundError:
        raise ValueError(f"missing JSON file: {p.name}") from None
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"invalid JSON in {p.name}: {str(exc)[:160]}") from None


def inside(root, rel):
    """Resolve a project-relative path safely; return Path or None if it escapes root."""
    rel = str(rel).replace("\\", "/").strip()
    if not rel or rel.startswith("/") or ".." in rel.split("/"):
        return None
    root = Path(root)
    p = root / rel
    try:
        rp, rr = p.resolve(), root.resolve()
    except OSError:
        return None
    if rp != rr and rr not in rp.parents:
        return None
    return p


def posix_rel(path, root) -> str:
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def clamp_text(value, limit=160) -> str:
    s = " ".join(str(value).split())
    return s if len(s) <= limit else s[: limit - 3] + "..."
