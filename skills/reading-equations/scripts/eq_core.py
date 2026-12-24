"""Shared helpers: safe text IO, canonical JSON, digests, XML names. Stdlib only."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

TOOL = "reading-equations"
VERSION = "1.2.0"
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


_ENT = "nbsp:160 ensp:8194 emsp:8195 thinsp:8201 shy:173 zwj:8205 zwnj:8204 ndash:8211 mdash:8212 lsquo:8216 rsquo:8217 ldquo:8220 rdquo:8221 hellip:8230 minus:8722 times:215 divide:247 plusmn:177 deg:176 micro:181 middot:183 le:8804 ge:8805 ne:8800 asymp:8776 equiv:8801 prop:8733 infin:8734 sum:8721 prod:8719 int:8747 radic:8730 rarr:8594 larr:8592 uarr:8593 darr:8595 harr:8596 to:8594 alpha:945 beta:946 gamma:947 delta:948 epsilon:949 zeta:950 eta:951 theta:952 iota:953 kappa:954 lambda:955 mu:956 nu:957 xi:958 pi:960 rho:961 sigma:963 tau:964 upsilon:965 phi:966 chi:967 psi:968 omega:969 Gamma:915 Delta:916 Theta:917 Lambda:923 Xi:926 Pi:928 Sigma:931 Phi:934 Psi:936 Omega:937 sigmaf:962 thetasym:952 upsih:978 part:8706 nabla:8711 isin:8712 notin:8713 sub:8834 sup:8835 sube:8838 supe:8839 cup:8746 cap:8745 forall:8704 exist:8707 empty:8708 perp:8869 ang:8736 sim:8764 cong:8773 simeq:8771 prime:8242 Prime:8243 oline:8254 frasl:8260 bull:8226 dagger:8224 permil:8240 lceil:8968 rceil:8969 lfloor:8970 rfloor:8971 langle:10216 rangle:10217 lowast:8727 sdot:8901 lArr:8656 rArr:8658 hArr:8660"
NAMED_ENTITIES = {item.split(":")[0]: "&#" + item.split(":")[1] + ";" for item in _ENT.split()}
ENTITY_RE = re.compile(r"&([A-Za-z][A-Za-z0-9]*);")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
DOCTYPE_RE = re.compile(r"<!DOCTYPE[^>]*(?:\[[\s\S]*?\])?\s*>", re.I)


def sanitize_xml_text(text: str, strip_doctype: bool = True) -> str:
    """Make publisher XML parseable: drop DOCTYPE, invalid control chars and resolve common named entities."""
    if strip_doctype:
        text = DOCTYPE_RE.sub("", text)
    text = CONTROL_RE.sub("", text)

    def repl(match):
        name = match.group(1)
        if name in ("amp", "lt", "gt", "quot", "apos"):
            return match.group(0)
        return NAMED_ENTITIES.get(name, "")

    return ENTITY_RE.sub(repl, text)


def parse_xml(path):
    p = Path(path)
    if not p.is_file():
        raise EqError("E_NO_FILE", f"XML file not found: {p.as_posix()}")
    try:
        return ET.parse(p).getroot()
    except ET.ParseError as exc:
        line, col = getattr(exc, "position", (None, None))
        try:
            raw = p.read_bytes()
            if raw.startswith(b"\xef\xbb\xbf"):
                raw = raw[3:]
            fixed = sanitize_xml_text(raw.decode("utf-8", "replace"))
            return ET.fromstring(fixed)
        except (ET.ParseError, OSError):
            pass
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
