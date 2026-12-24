"""Best-effort deterministic PDF text extraction (Python 3.8+, stdlib only).

Supports unencrypted PDFs whose content streams are compressed with
FlateDecode, ASCII85Decode, ASCIIHexDecode or RunLengthDecode, plus ToUnicode
CMaps (bfchar/bfrange) for embedded subset fonts. Image filters (DCT/JPX/
CCITT/JBIG2), LZW streams and encrypted PDFs are skipped rather than guessed.
Never raises; returns "" when nothing could be extracted.
"""
import base64
import re
import zlib

MAX_STREAM = 8_000_000
MAX_TEXT = 1_500_000
MAX_CMAP = 20000
MAX_RANGE = 4096

_STREAM_RE = re.compile(rb"stream(?:\r\n|\n|\r)")
_FILTER_RE = re.compile(rb"/Filter\s*(\[[^\]]*\]|/[A-Za-z0-9]+)")
_LENGTH_RE = re.compile(rb"/Length\s+(\d+)(?!\s*\d+\s+R)")
_SUBTYPE_IMAGE_RE = re.compile(rb"/Subtype\s*/Image")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HYPHEN_NL_RE = re.compile(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])")
_BT_RE = re.compile(rb"BT(.*?)ET", re.S)
_WS = b" \t\r\n\f\x00"

FILTER_ALIASES = {
    "FlateDecode": "flate", "Fl": "flate",
    "ASCII85Decode": "a85", "A85": "a85",
    "ASCIIHexDecode": "ahx", "AHx": "ahx",
    "RunLengthDecode": "rl", "RL": "rl",
}


def _clean_hex(raw):
    h = re.sub(rb"[^0-9A-Fa-f]", b"", raw)
    if len(h) % 2:
        h += b"0"
    try:
        return bytes.fromhex(h.decode("ascii"))
    except Exception:
        return b""


def _apply_filter(fname, data):
    kind = FILTER_ALIASES.get(fname)
    if kind is None:
        return None
    try:
        if kind == "flate":
            dec = zlib.decompressobj()
            out = dec.decompress(data, MAX_STREAM)
            return out if out else None
        if kind == "a85":
            core = re.sub(rb"\s+", b"", data)
            if core.endswith(b"~>"):
                core = core[:-2]
            if core.startswith(b"<~"):
                core = core[2:]
            return base64.a85decode(core, adobe=False)
        if kind == "ahx":
            head = data.split(b">")[0]
            return _clean_hex(head)
        if kind == "rl":
            out = bytearray()
            i, n = 0, len(data)
            while i < n and len(out) < MAX_STREAM:
                b = data[i]
                i += 1
                if b == 128:
                    break
                if b < 128:
                    out.extend(data[i:i + b + 1])
                    i += b + 1
                else:
                    if i >= n:
                        break
                    out.extend(bytes([data[i]]) * (257 - b))
                    i += 1
            return bytes(out[:MAX_STREAM])
    except Exception:
        return None
    return None


def _stream_header(data, pos):
    i = pos - 1
    while i >= 0 and data[i] in _WS:
        i -= 1
    end = i + 1
    if end < 2 or data[end - 2:end] != b">>":
        return data[max(0, pos - 2048):pos]
    depth = 0
    j = end
    while j >= 2:
        two = data[j - 2:j]
        if two == b">>":
            depth += 1
            j -= 2
            continue
        if two == b"<<":
            depth -= 1
            if depth == 0:
                return data[j - 2:end]
            j -= 2
            continue
        j -= 1
    return data[max(0, pos - 2048):pos]


def _iter_streams(data):
    for m in _STREAM_RE.finditer(data):
        start = m.end()
        header = _stream_header(data, m.start())
        body = None
        lm = _LENGTH_RE.search(header)
        if lm:
            length = int(lm.group(1))
            if 0 <= length <= len(data) - start:
                cand_end = start + length
                tail = data[cand_end:cand_end + 40].lstrip(b"\r\n \t")
                if tail.startswith(b"endstream"):
                    body = data[start:cand_end]
        if body is None:
            e = data.find(b"endstream", start)
            if e < 0:
                continue
            body = data[start:e]
            if body.endswith(b"\r\n"):
                body = body[:-2]
            elif body.endswith((b"\n", b"\r")):
                body = body[:-1]
        yield header, body


def _stream_filters(header):
    m = _FILTER_RE.search(header)
    if not m:
        return []
    names = [n.decode("ascii", "ignore") for n in re.findall(rb"/([A-Za-z0-9]+)", m.group(1))]
    return names


def _decode_stream(header, body):
    if _SUBTYPE_IMAGE_RE.search(header):
        return None
    names = _stream_filters(header)
    data = body
    for name in names:
        if name in ("DCTDecode", "DCT", "JPXDecode", "CCITTFaxDecode", "CCF", "JBIG2Decode", "LZWDecode", "Crypt"):
            return None
        data = _apply_filter(name, data)
        if data is None or not data:
            return None
    if len(data) > MAX_STREAM:
        data = data[:MAX_STREAM]
    return data


def _parse_cmap(blob, cmap):
    if b"beginbfchar" not in blob and b"beginbfrange" not in blob:
        return
    for m in re.finditer(rb"beginbfchar(.*?)endbfchar", blob, re.S):
        for mm in re.finditer(rb"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]+)>", m.group(1)):
            src = _clean_hex(mm.group(1))
            dst = _clean_hex(mm.group(2))
            if src and dst and len(cmap) < MAX_CMAP:
                cmap.setdefault((len(src), int.from_bytes(src, "big")),
                                dst.decode("utf-16-be", errors="ignore"))
    for m in re.finditer(rb"beginbfrange(.*?)endbfrange", blob, re.S):
        pattern = rb"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]+)>\s*(?:<([0-9A-Fa-f\s]+)>|\[([^\]]*)\])"
        for mm in re.finditer(pattern, m.group(1)):
            lo = _clean_hex(mm.group(1))
            hi = _clean_hex(mm.group(2))
            if not lo or not hi or len(lo) != len(hi):
                continue
            a = int.from_bytes(lo, "big")
            b = int.from_bytes(hi, "big")
            if b < a:
                continue
            cnt = min(b - a + 1, MAX_RANGE)
            if mm.group(3) is not None:
                dst = _clean_hex(mm.group(3))
                if not dst:
                    continue
                base = bytearray(dst)
                for k in range(cnt):
                    if len(cmap) >= MAX_CMAP:
                        break
                    cmap.setdefault((len(lo), a + k), bytes(base).decode("utf-16-be", errors="ignore"))
                    p = len(base) - 1
                    while p >= 0:
                        if base[p] < 0xFF:
                            base[p] += 1
                            break
                        base[p] = 0
                        p -= 1
            else:
                items = re.findall(rb"<([0-9A-Fa-f\s]+)>", mm.group(4) or b"")
                for k, it in enumerate(items[:cnt]):
                    dst = _clean_hex(it)
                    if dst and len(cmap) < MAX_CMAP:
                        cmap.setdefault((len(lo), a + k), dst.decode("utf-16-be", errors="ignore"))


def _map_codes(raw, cmaps):
    if not cmaps or not raw:
        return None
    for cmap in cmaps:
        if not cmap:
            continue
        for clen in (2, 1, 3, 4):
            if len(raw) % clen:
                continue
            parts = []
            ok = True
            for k in range(0, len(raw), clen):
                val = cmap.get((clen, int.from_bytes(raw[k:k + clen], "big")))
                if val is None:
                    ok = False
                    break
                parts.append(val)
            if ok and parts:
                return "".join(parts)
    return None


def _decode_pdf_string(raw, cmaps):
    mapped = _map_codes(raw, cmaps)
    if mapped is not None:
        return mapped
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="ignore")
    if len(raw) >= 4 and len(raw) % 2 == 0 and raw.count(b"\x00") >= len(raw) // 3:
        return raw.decode("utf-16-be", errors="ignore")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="ignore")


def _read_literal(blob, i):
    out = bytearray()
    n = len(blob)
    j = i + 1
    depth = 1
    escapes = {0x6e: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12, 0x28: 40, 0x29: 41, 0x5c: 92}
    while j < n and depth:
        c = blob[j]
        if c == 0x5c and j + 1 < n:
            nxt = blob[j + 1]
            if 48 <= nxt <= 55:
                k = j + 1
                digits = b""
                while k < n and len(digits) < 3 and 48 <= blob[k] <= 55:
                    digits += bytes([blob[k]])
                    k += 1
                out.append(int(digits, 8) & 0xFF)
                j = k
                continue
            if nxt in escapes:
                out.append(escapes[nxt])
                j += 2
                continue
            if nxt in (10, 13):
                j += 2
                if nxt == 13 and j < n and blob[j] == 10:
                    j += 1
                continue
            out.append(nxt)
            j += 2
            continue
        if c == 0x28:
            depth += 1
            out.append(c)
            j += 1
            continue
        if c == 0x29:
            depth -= 1
            j += 1
            if depth == 0:
                break
            out.append(c)
            continue
        out.append(c)
        j += 1
    return bytes(out), j


def _find_array_end(s, i):
    j = i + 1
    depth = 1
    n = len(s)
    while j < n and depth:
        c = s[j]
        if c == 0x28:
            _, j = _read_literal(s, j)
            continue
        if c == 0x3c:
            k = s.find(b">", j + 1)
            j = n if k < 0 else k + 1
            continue
        if c == 0x5b:
            depth += 1
            j += 1
            continue
        if c == 0x5d:
            depth -= 1
            j += 1
            continue
        j += 1
    return min(j, n)


def _array_text(arr, cmaps):
    out = []
    i, n = 0, len(arr)
    while i < n:
        c = arr[i]
        if c == 0x28:
            raw, j = _read_literal(arr, i)
            out.append(_decode_pdf_string(raw, cmaps))
            i = j
            continue
        if c == 0x3c:
            j = arr.find(b">", i + 1)
            if j < 0:
                break
            out.append(_decode_pdf_string(_clean_hex(arr[i + 1:j]), cmaps))
            i = j + 1
            continue
        if c in b"+-.0123456789":
            j = i
            while j < n and arr[j] in b"+-.0123456789":
                j += 1
            try:
                if float(arr[i:j]) < -120:
                    out.append(" ")
            except Exception:
                pass
            i = j
            continue
        i += 1
    return "".join(out)


_TEXT_NL_OPS = {b"Td", b"TD", b"T*", b"Tm", b"'", b'"', b"BT", b"ET"}
_TEXT_SKIP_OPS = {b"Tj", b"TJ", b"Tf", b"Tc", b"Tw", b"Tz", b"TL", b"Tr", b"Ts"}


def _text_block(s, cmaps):
    out = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == 0x28:
            raw, j = _read_literal(s, i)
            out.append(_decode_pdf_string(raw, cmaps))
            i = j
            continue
        if c == 0x3c:
            if s[i:i + 2] == b"<<":
                i += 2
                continue
            j = s.find(b">", i + 1)
            if j < 0:
                break
            out.append(_decode_pdf_string(_clean_hex(s[i + 1:j]), cmaps))
            i = j + 1
            continue
        if c == 0x5b:
            j = _find_array_end(s, i)
            out.append(_array_text(s[i + 1:j], cmaps))
            i = j
            if i < n and s[i] == 0x5d:
                i += 1
            continue
        if c == 0x25:
            j = s.find(b"\n", i)
            i = n if j < 0 else j + 1
            continue
        if c in _WS:
            i += 1
            continue
        j = i
        while j < n and s[j] not in b" \t\r\n\f\x00()<>[]{}/%":
            j += 1
        if j == i:
            i += 1
            continue
        tok = s[i:j]
        if tok in _TEXT_NL_OPS:
            out.append("\n")
        i = j
    return "".join(out)


def _stream_text(blob, cmaps):
    blocks = [m.group(1) for m in _BT_RE.finditer(blob)]
    if not blocks:
        blocks = [blob]
    parts = []
    for block in blocks:
        t = _text_block(block, cmaps)
        if t.strip():
            parts.append(t)
    return "\n".join(parts)


def _clean_pdf_text(text):
    s = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\u00a0", " ").replace("\ufb01", "fi").replace("\ufb02", "fl")
    s = _HYPHEN_NL_RE.sub("", s)
    lines = []
    pending_blank = False
    for ln in s.split("\n"):
        ln = _CTRL_RE.sub(" ", ln)
        ln = re.sub(r"[ \t]+", " ", ln).strip()
        if ln:
            if pending_blank and lines:
                lines.append("")
            pending_blank = False
            lines.append(ln)
        elif lines:
            pending_blank = True
    return "\n".join(lines).strip()


def extract_text(data):
    """Return extracted text (may be ""); never raises."""
    try:
        data = bytes(data or b"")
        if not data.startswith(b"%PDF"):
            return ""
        if b"/Encrypt" in data:
            return ""
        streams = []
        for header, body in _iter_streams(data):
            blob = _decode_stream(header, body)
            if blob:
                streams.append((header, blob))
        cmaps = []
        for header, blob in streams:
            if b"beginbfchar" in blob or b"beginbfrange" in blob:
                cmap = {}
                _parse_cmap(blob, cmap)
                if cmap and len(cmaps) < 64:
                    cmaps.append(cmap)
        chunks = []
        total = 0
        for header, blob in streams:
            if b"beginbfchar" in blob or b"beginbfrange" in blob:
                continue
            if b"BT" not in blob and b"Tj" not in blob and b"TJ" not in blob:
                continue
            t = _stream_text(blob, cmaps)
            if t.strip():
                chunks.append(t)
                total += len(t)
                if total > MAX_TEXT:
                    break
        return _clean_pdf_text("\n".join(chunks))[:MAX_TEXT]
    except Exception:
        return ""
