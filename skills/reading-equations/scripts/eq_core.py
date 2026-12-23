"""Shared helpers: safe text IO, canonical JSON, digests, XML names. Stdlib only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

TOOL = "reading-equations"
VERSION = "1.1.0"
STATUSES = ("success", "partial", "insufficient_evidence", "error")


class EqError(Exception):
    """Readable, expected failure. ``code`` is a stable identifier."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def read_text(path) -> str:
    p = Path(path)
    if not p.is_file():
        raise EqError("E_NO_FILE", f"file not found: {p.as_posix()}")
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise EqError("E_READ", f"cannot read {p.as_posix()}: {exc}") from exc
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise EqError("E_ENCODING", f"not UTF-8 text: {p.as_posix()} ({exc.reason} at byte {exc.start})") from exc


def load_json(path):
    p = Path(path)
    text = read_text(p)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise EqError("E_JSON", f"invalid JSON in {p.as_posix()}: {exc.msg} at line {exc.lineno} column {exc.colno}") from exc


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def pretty(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def write_text(path, text: str):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = text.replace("\r\n", "\n").replace("\r", "\n")
    p.write_text(data, encoding="utf-8", newline="\n")
    return {"path": p.as_posix(), "bytes": len(data.encode("utf-8")), "sha256": sha256_text(data)}


def write_json(path, obj):
    return write_text(path, pretty(obj))


def local(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_xml(path):
    p = Path(path)
    if not p.is_file():
        raise EqError("E_NO_FILE", f"XML file not found: {p.as_posix()}")
    try:
        return ET.parse(p).getroot()
    except ET.ParseError as exc:
        line, col = getattr(exc, "position", (None, None))
        raise EqError("E_XML", f"invalid XML in {p.as_posix()}: {exc} at line {line} column {col}") from exc
    except OSError as exc:
        raise EqError("E_READ", f"cannot read {p.as_posix()}: {exc}") from exc


def element_text(el) -> str:
    return "".join(el.itertext()).strip()


def norm_space(text: str) -> str:
    return " ".join(text.split())


def diag(code: str, message: str, **extra) -> dict:
    out = {"code": code, "message": message}
    out.update(extra)
    return out


def sorted_counts(items) -> dict:
    counts: dict = {}
    for item in items:
        counts[item] = counts.get(item, 0) + 1
    return {k: counts[k] for k in sorted(counts)}
