"""Stdlib-only, offline PDF text/line extractor for the search-patents skill.

Extracts the embedded text layer (page numbers + line order) from PDF files
without third-party packages and without network access.  It never performs
OCR: when a PDF has no usable text layer it reports ``ocr_required`` instead
of inventing text.

Public API:
    PdfError(code, message)
    extract_pdf(path, page_limit=None) -> dict
    extract_text(path, page_limit=None) -> str   (page/line marked plain text)
    locate(pdf_name, page, line) -> "name.pdf#pN-Ln"
    looks_like_pdf(path) -> bool

Version: search-patents/1.2 (companion module of the search-patents skill).
"""

import codecs
import re
import zlib

__all__ = [
    "PdfError",
    "PdfDoc",
    "Stream",
    "Name",
    "Ref",
    "Op",
    "extract_pdf",
    "extract_text",
    "format_text",
    "locate",
    "looks_like_pdf",
]

MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_FORM_DEPTH = 4


class PdfError(Exception):
    """Extraction error carrying a stable code (SP-PDF-*)."""

    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code
        self.message = message


class Name(str):
    """PDF name object (stored without the leading slash)."""


class Op(str):
    """Content stream operator token."""


class Ref(object):
    __slots__ = ("num", "gen")

    def __init__(self, num, gen=0):
        self.num = num
        self.gen = gen

    def __repr__(self):
        return "Ref(%d,%d)" % (self.num, self.gen)


class Stream(object):
    __slots__ = ("dict", "raw")

    def __init__(self, sdict, raw):
        self.dict = sdict
        self.raw = raw


# ---------------------------------------------------------------------------
# PDF object tokenizer / parser
# ---------------------------------------------------------------------------

_WS = b"\x00\t\n\x0c\r "
_DELIM = b"()<>[]{}/%"


def _skip_ws(data, pos, n):
    while pos < n:
        c = data[pos]
        if c in _WS:
            pos += 1
            continue
        if c == 0x25:  # % comment
            end = data.find(b"\n", pos)
            if end < 0:
                end = data.find(b"\r", pos)
            pos = n if end < 0 else end + 1
            continue
        break
    return pos


def _parse_literal(data, pos, n):
    # data[pos] == '('
    pos += 1
    out = bytearray()
    depth = 1
    while pos < n:
        c = data[pos]
        if c == 0x5C:  # backslash
            pos += 1
            if pos >= n:
                break
            e = data[pos]
            if e in b"nrtbf":
                out.append({0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}[e])
                pos += 1
            elif e in b"()\\":
                out.append(e)
                pos += 1
            elif 0x30 <= e <= 0x37:
                oct_digits = 0
                val = 0
                while pos < n and oct_digits < 3 and 0x30 <= data[pos] <= 0x37:
                    val = val * 8 + (data[pos] - 0x30)
                    pos += 1
                    oct_digits += 1
                out.append(val & 0xFF)
            elif e in b"\r\n":
                if e == 0x0D and pos + 1 < n and data[pos + 1] == 0x0A:
                    pos += 1
                pos += 1
            else:
                out.append(e)
                pos += 1
            continue
        if c == 0x28:  # (
            depth += 1
            out.append(c)
            pos += 1
            continue
        if c == 0x29:  # )
            depth -= 1
            if depth == 0:
                pos += 1
                return bytes(out), pos
            out.append(c)
            pos += 1
            continue
        out.append(c)
        pos += 1
    return bytes(out), pos


def _parse_hex_string(data, pos, n):
    # data[pos] == '<'
    end = data.find(b">", pos + 1)
    if end < 0:
        end = n
    raw = re.sub(rb"[^0-9A-Fa-f]", b"", data[pos + 1:end])
    if len(raw) % 2:
        raw += b"0"
    try:
        out = bytes.fromhex(raw.decode("ascii"))
    except ValueError:
        out = b""
    return out, min(end + 1, n)


def _parse_name(data, pos, n):
    # data[pos] == '/'
    pos += 1
    start = pos
    while pos < n and data[pos] not in _WS and data[pos] not in _DELIM:
        pos += 1
    raw = data[start:pos]
    # decode #xx escapes
    if b"#" in raw:
        out = bytearray()
        i = 0
        while i < len(raw):
            if raw[i] == 0x23 and i + 2 < len(raw):
                try:
                    out.append(int(raw[i + 1:i + 3].decode("ascii"), 16))
                    i += 3
                    continue
                except ValueError:
                    pass
            out.append(raw[i])
            i += 1
        raw = bytes(out)
    return Name(raw.decode("latin-1")), pos


_NUM_RE = re.compile(rb"[+-]?(?:\d+\.\d*|\.\d+|\d+)")
_REF_TAIL_RE = re.compile(rb"[\s]+(\d+)[\s]+R(?![A-Za-z0-9_])")


def _parse_obj(data, pos, n, refs=True, depth=0):
    if depth > 64:
        raise ValueError("nesting too deep")
    pos = _skip_ws(data, pos, n)
    if pos >= n:
        return None, pos
    c = data[pos]
    if c == 0x2F:  # /
        return _parse_name(data, pos, n)
    if c == 0x28:  # (
        return _parse_literal(data, pos, n)
    if c == 0x3C:  # <
        if data.startswith(b"<<", pos):
            return _parse_dict(data, pos + 2, n, depth)
        return _parse_hex_string(data, pos, n)
    if c == 0x5B:  # [
        pos += 1
        arr = []
        while True:
            pos = _skip_ws(data, pos, n)
            if pos >= n:
                break
            if data[pos] == 0x5D:  # ]
                pos += 1
                break
            try:
                item, pos2 = _parse_obj(data, pos, n, refs, depth + 1)
            except Exception:
                pos += 1
                continue
            if pos2 <= pos:
                pos += 1
                continue
            pos = pos2
            arr.append(item)
        return arr, pos
    if c == 0x2F:
        return _parse_name(data, pos, n)
    # keywords / numbers / refs / operators
    if data.startswith(b"true", pos):
        return True, pos + 4
    if data.startswith(b"false", pos):
        return False, pos + 5
    if data.startswith(b"null", pos):
        return None, pos + 4
    m = _NUM_RE.match(data, pos)
    if m:
        tok = m.group(0)
        end = m.end()
        if refs and b"." not in tok:
            tm = _REF_TAIL_RE.match(data, end)
            if tm:
                return Ref(int(tok), int(tm.group(1))), tm.end()
        if b"." in tok:
            try:
                return float(tok), end
            except ValueError:
                return 0.0, end
        return int(tok), end
    # operator or bare keyword: consume non-delimiter/whitespace token
    start = pos
    while pos < n and data[pos] not in _WS and data[pos] not in _DELIM:
        pos += 1
    if pos == start:
        return Op(chr(c)), pos + 1
    tok = data[start:pos].decode("latin-1", "replace")
    # a stray 'R'/'obj' keyword outside object context: treat as Op
    return Op(tok), pos


def _parse_dict(data, pos, n, depth=0):
    d = {}
    while True:
        pos = _skip_ws(data, pos, n)
        if pos >= n:
            break
        if data.startswith(b">>", pos):
            pos += 2
            break
        if data[pos] != 0x2F:  # not a name -> skip junk token
            try:
                _, pos2 = _parse_obj(data, pos, n, False, depth + 1)
            except Exception:
                pos2 = pos + 1
            pos = pos2 if pos2 > pos else pos + 1
            continue
        key, pos = _parse_name(data, pos, n)
        try:
            val, pos2 = _parse_obj(data, pos, n, True, depth + 1)
        except Exception:
            break
        if pos2 <= pos:
            break
        pos = pos2
        d[str(key)] = val
    return d, pos


# ---------------------------------------------------------------------------
# Stream filters + predictors
# ---------------------------------------------------------------------------


def _inflate(raw):
    try:
        return zlib.decompress(raw)
    except Exception:
        pass
    # tolerate trailing garbage / truncated streams
    try:
        d = zlib.decompressobj()
        out = d.decompress(raw)
        try:
            out += d.flush()
        except Exception:
            pass
        if out:
            return out
    except Exception:
        pass
    for wbits in (15, -15, 47):
        try:
            d = zlib.decompressobj(wbits)
            out = d.decompress(raw)
            if out:
                return out
        except Exception:
            continue
    raise ValueError("flate decode failed")


def _ascii_hex(raw):
    raw = raw.split(b">", 1)[0]
    raw = re.sub(rb"[^0-9A-Fa-f]", b"", raw)
    if len(raw) % 2:
        raw += b"0"
    return bytes.fromhex(raw.decode("ascii"))


def _ascii85(raw):
    import base64
    raw = re.sub(rb"\s", b"", raw)
    if raw.startswith(b"<~"):
        raw = raw[2:]
    raw = raw.split(b"~>", 1)[0]
    try:
        return base64.a85decode(raw)
    except Exception:
        return base64.a85decode(raw + b"~>", adobe=True) if raw else b""


def _run_length(raw):
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        b = raw[i]
        if b == 128:
            break
        if b < 128:
            out += raw[i + 1:i + 1 + b + 1]
            i += b + 2
        else:
            if i + 1 < n:
                out += bytes([raw[i + 1]]) * (257 - b)
            i += 2
    return bytes(out)


def _lzw(raw, early=1):
    out = bytearray()
    table = [bytes([i]) for i in range(256)] + [b"", b""]
    code_len = 9
    bitbuf = 0
    bitcnt = 0
    prev = None
    for byte in raw:
        bitbuf = (bitbuf << 8) | byte
        bitcnt += 8
        while bitcnt >= code_len:
            bitcnt -= code_len
            code = (bitbuf >> bitcnt) & ((1 << code_len) - 1)
            if code == 256:
                table = [bytes([i]) for i in range(256)] + [b"", b""]
                code_len = 9
                prev = None
                continue
            if code == 257:
                return bytes(out)
            if code < len(table):
                entry = table[code]
            elif prev is not None:
                entry = prev + prev[:1]
            else:
                continue
            out += entry
            if prev is not None:
                table.append(prev + entry[:1])
                if len(table) + early >= (1 << code_len) and code_len < 12:
                    code_len += 1
            prev = entry
    return bytes(out)


def _apply_predictor(data, parms):
    if not isinstance(parms, dict):
        return data
    pred = parms.get("Predictor", 1)
    try:
        pred = int(pred)
    except (TypeError, ValueError):
        return data
    if pred <= 1:
        return data
    colors = int(parms.get("Colors", 1) or 1)
    bpc = int(parms.get("BitsPerComponent", 8) or 8)
    columns = int(parms.get("Columns", 1) or 1)
    bpp = max(1, (colors * bpc + 7) // 8)
    rowlen = (columns * colors * bpc + 7) // 8
    if rowlen <= 0:
        return data
    if pred == 2:  # TIFF predictor
        out = bytearray(data)
        for r in range(0, len(out), rowlen):
            for i in range(r + bpp, min(r + rowlen, len(out))):
                out[i] = (out[i] + out[i - bpp]) & 0xFF
        return bytes(out)
    # PNG predictors (10-15): each row is [filter][data...]
    out = bytearray()
    prev = bytearray(rowlen)
    stride = rowlen + 1
    for r in range(0, len(data) - stride + 1, stride):
        ft = data[r]
        row = bytearray(data[r + 1:r + 1 + rowlen])
        if ft == 1:  # Sub
            for i in range(bpp, rowlen):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ft == 2:  # Up
            for i in range(rowlen):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ft == 3:  # Average
            for i in range(rowlen):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ft == 4:  # Paeth
            for i in range(rowlen):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        out += row
        prev = row
    return bytes(out)


def _decode_stream(sdict, raw, resolve):
    filters = resolve(sdict.get("Filter"))
    parms = resolve(sdict.get("DecodeParms"))
    if filters is None:
        return raw
    if not isinstance(filters, list):
        filters = [filters]
        parms = [parms]
    elif not isinstance(parms, list):
        parms = [parms] * len(filters)
    data = raw
    for i, f in enumerate(filters):
        f = resolve(f)
        p = resolve(parms[i]) if i < len(parms) else None
        if isinstance(p, dict):
            p = {k: resolve(v) for k, v in p.items()}
        name = str(f or "")
        if name in ("FlateDecode", "Fl"):
            data = _inflate(data)
            data = _apply_predictor(data, p)
        elif name in ("ASCIIHexDecode", "AHx"):
            data = _ascii_hex(data)
        elif name in ("ASCII85Decode", "A85"):
            data = _ascii85(data)
        elif name in ("RunLengthDecode", "RL"):
            data = _run_length(data)
        elif name in ("LZWDecode", "LZW"):
            early = 1
            if isinstance(p, dict):
                try:
                    early = int(p.get("EarlyChange", 1))
                except (TypeError, ValueError):
                    early = 1
            data = _lzw(data, early)
            data = _apply_predictor(data, p)
        else:
            # image codecs (DCT/JPX/CCITT/JBIG2) or unknown filters: no text
            raise ValueError("unsupported filter %s" % name)
    return data


# ---------------------------------------------------------------------------
# Document model: xref table / xref stream / object streams / scan fallback
# ---------------------------------------------------------------------------


class PdfDoc(object):
    def __init__(self, data):
        self.data = data
        self.objs = {}
        self.xref = {}
        self.compressed = {}
        self.trailer = {}
        self.encrypted = False
        self.version = ""
        self.warnings = []
        self._objstm_cache = {}
        self._scan_index = {}
        self._resolving = set()
        self._load()

    # -- loading -----------------------------------------------------------
    def _load(self):
        data = self.data
        head = data[:1024]
        if b"%PDF-" not in head:
            raise PdfError("SP-PDF-HEADER", "不是 PDF 文件（缺少 %PDF 文件头）")
        m = re.search(rb"%PDF-(\d\.\d)", head)
        self.version = m.group(1).decode("ascii") if m else ""
        try:
            self._read_xref_chain()
        except Exception as exc:
            self.warnings.append("xref chain unreadable: %s" % type(exc).__name__)
        if not self.xref:
            self._scan_xref()
        if "Root" not in self.trailer:
            self._find_trailer_fallback()
        if "Encrypt" in self.trailer or re.search(rb"/Encrypt\s+\d+\s+\d+\s+R", data):
            self.encrypted = True

    def _merge_trailer(self, tr):
        if not isinstance(tr, dict):
            return
        for k, v in tr.items():
            if k not in self.trailer:
                self.trailer[k] = v

    def _read_xref_chain(self):
        data = self.data
        pos = data.rfind(b"startxref")
        if pos < 0:
            return
        m = re.search(rb"startxref\s+(\d+)", data[pos:pos + 64])
        if not m:
            return
        offset = int(m.group(1))
        seen = set()
        n = len(data)
        while isinstance(offset, int) and offset not in seen and 0 <= offset < n:
            seen.add(offset)
            p = _skip_ws(data, offset, n)
            if data.startswith(b"xref", p):
                ok, trailer = self._parse_xref_table(p)
                if not ok:
                    break
                self._merge_trailer(trailer)
                xref_stm = trailer.get("XRefStm") if isinstance(trailer, dict) else None
                if isinstance(xref_stm, int):
                    self._parse_xref_stream(_skip_ws(data, xref_stm, n))
                offset = trailer.get("Prev") if isinstance(trailer, dict) else None
            else:
                tr = self._parse_xref_stream(p)
                if tr is None:
                    break
                self._merge_trailer(tr)
                offset = tr.get("Prev")

    def _parse_xref_table(self, p):
        data = self.data
        n = len(data)
        pos = p + 4
        while True:
            pos = _skip_ws(data, pos, n)
            if pos >= n:
                return False, {}
            if data.startswith(b"trailer", pos):
                try:
                    tr, _ = _parse_obj(data, pos + 7, n)
                except Exception:
                    tr = {}
                return True, tr if isinstance(tr, dict) else {}
            m = re.match(rb"(\d+)\s+(\d+)", data[pos:pos + 40])
            if not m:
                return False, {}
            start, count = int(m.group(1)), int(m.group(2))
            pos += m.end()
            for i in range(count):
                pos = _skip_ws(data, pos, n)
                m2 = re.match(rb"(\d{1,10})\s+(\d{1,6})\s+([nf])", data[pos:pos + 32])
                if not m2:
                    return False, {}
                off = int(m2.group(1))
                typ = m2.group(3)
                pos += m2.end()
                num = start + i
                if typ == b"n" and 0 < off < n and num not in self.xref:
                    self.xref[num] = off
                elif typ == b"n" and off == 0 and num not in self.xref:
                    self.xref[num] = 0

    def _parse_xref_stream(self, p):
        data = self.data
        n = len(data)
        m = re.match(rb"(\d+)\s+(\d+)\s+obj\b", data[p:p + 64])
        if not m:
            return None
        try:
            obj = self._parse_at(p, int(m.group(1)))
        except Exception:
            return None
        if isinstance(obj, Stream):
            sdict = obj.dict
        elif isinstance(obj, dict):
            sdict = obj
        else:
            return None
        if str(sdict.get("Type") or "") != "XRef":
            return None
        try:
            raw = self.stream_data(obj)
        except Exception:
            raw = None
        if raw is None:
            return None
        self.objs.setdefault(int(m.group(1)), obj)
        w = sdict.get("W")
        if not isinstance(w, list) or not w:
            return None
        widths = [int(x) if isinstance(x, (int, float)) else 0 for x in w]
        entry_len = sum(widths)
        if entry_len <= 0:
            return None
        index = sdict.get("Index")
        if not isinstance(index, list) or len(index) < 2:
            size = sdict.get("Size")
            index = [0, int(size) if isinstance(size, (int, float)) else 0]
        pos = 0
        for pair in range(0, len(index) - 1, 2):
            try:
                start = int(index[pair])
                count = int(index[pair + 1])
            except (TypeError, ValueError):
                break
            for i in range(count):
                if pos + entry_len > len(raw):
                    break
                fields = []
                for w in widths:
                    val = 0
                    for b in raw[pos:pos + w]:
                        val = (val << 8) | b
                    fields.append(val)
                    pos += w
                typ = fields[0] if widths[0] else 1
                num = start + i
                if typ == 1 and num not in self.xref:
                    self.xref[num] = fields[1]
                elif typ == 2 and num not in self.compressed:
                    self.compressed[num] = (fields[1], fields[2])
        return sdict

    def _scan_xref(self):
        data = self.data
        for m in re.finditer(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b", data):
            num = int(m.group(1))
            if num not in self._scan_index:
                self._scan_index[num] = m.start()
        for num, off in self._scan_index.items():
            if num not in self.xref and num not in self.compressed:
                self.xref[num] = off

    def _find_trailer_fallback(self):
        data = self.data
        best = None
        for m in re.finditer(rb"trailer\s*", data):
            try:
                obj, _ = _parse_obj(data, m.end(), len(data))
            except Exception:
                continue
            if isinstance(obj, dict) and "Root" in obj:
                best = obj
        if best:
            self._merge_trailer(best)
        if "Root" in self.trailer:
            return
        # last resort: find a /Type /Catalog object
        for num in sorted(self.xref):
            try:
                obj = self.get_object(num)
            except Exception:
                continue
            if isinstance(obj, dict) and str(obj.get("Type") or "") == "Catalog":
                self.trailer.setdefault("Root", Ref(num))
                return

    # -- object access -----------------------------------------------------
    def resolve(self, x, depth=0):
        while isinstance(x, Ref) and depth < 16:
            x = self.get_object(x.num)
            depth += 1
        return x

    def get_object(self, num):
        if num in self.objs:
            return self.objs[num]
        if num in self._resolving:
            return None
        self._resolving.add(num)
        try:
            obj = None
            if num in self.compressed:
                obj = self._get_from_objstm(num)
            else:
                off = self.xref.get(num)
                if off is not None:
                    try:
                        obj = self._parse_at(off, num)
                    except Exception as exc:
                        self.warnings.append("object %d unreadable: %s" % (num, type(exc).__name__))
            self.objs[num] = obj
            return obj
        finally:
            self._resolving.discard(num)

    def _parse_at(self, off, expected_num):
        data = self.data
        n = len(data)
        p = _skip_ws(data, off, n)
        m = re.match(rb"(\d+)\s+(\d+)\s+obj\b", data[p:p + 64])
        if not m:
            raise ValueError("no obj header at offset")
        pos = p + m.end()
        obj, pos = _parse_obj(data, pos, n)
        pos2 = _skip_ws(data, pos, n)
        if not data.startswith(b"stream", pos2):
            return obj
        start = pos2 + 6
        if data[start:start + 2] == b"\r\n":
            start += 2
        elif data[start:start + 1] in (b"\n", b"\r"):
            start += 1
        sdict = obj if isinstance(obj, dict) else {}
        length = sdict.get("Length")
        if isinstance(length, Ref):
            try:
                length = self.resolve(length)
            except Exception:
                length = None
        raw = None
        if isinstance(length, (int, float)) and not isinstance(length, bool):
            length = int(length)
            if 0 <= length <= n - start:
                raw = data[start:start + length]
        if raw is None:
            end = data.find(b"endstream", start)
            if end < 0:
                end = n
            raw = data[start:end]
            if raw.endswith(b"\r\n"):
                raw = raw[:-2]
            elif raw.endswith(b"\n") or raw.endswith(b"\r"):
                raw = raw[:-1]
        return Stream(sdict, raw)

    def stream_data(self, obj):
        if isinstance(obj, Stream):
            sdict, raw = obj.dict, obj.raw
        elif isinstance(obj, dict):
            sdict, raw = obj, obj.get("_raw")
        else:
            return None
        if raw is None:
            return None
        return _decode_stream(sdict, raw, self.resolve)

    def _get_from_objstm(self, num):
        pair = self.compressed.get(num)
        if not pair:
            return None
        stm_num, idx = pair
        if stm_num == num or stm_num in self.compressed:
            return None
        if stm_num not in self._objstm_cache:
            entries = []
            raw = None
            sobj = self.get_object(stm_num)
            if isinstance(sobj, Stream):
                try:
                    raw = self.stream_data(sobj)
                except Exception:
                    raw = None
                if raw is not None:
                    n_count = sobj.dict.get("N")
                    first = sobj.dict.get("First")
                    if isinstance(n_count, (int, float)) and isinstance(first, (int, float)):
                        pos = 0
                        for _ in range(int(n_count)):
                            m = re.match(rb"\s*(\d+)\s+(\d+)", raw[pos:pos + 48])
                            if not m:
                                break
                            entries.append((int(m.group(1)), int(first) + int(m.group(2))))
                            pos += m.end()
            self._objstm_cache[stm_num] = (entries, raw)
        entries, raw = self._objstm_cache[stm_num]
        if raw is None:
            return None
        for onum, off in entries:
            if onum == num:
                try:
                    obj, _ = _parse_obj(raw, off, len(raw))
                    return obj
                except Exception:
                    return None
        if 0 <= idx < len(entries):
            onum, off = entries[idx]
            try:
                obj, _ = _parse_obj(raw, off, len(raw))
                return obj
            except Exception:
                return None
        return None

    # -- pages -------------------------------------------------------------
    def pages(self):
        out = self._collect_pages()
        if out:
            return out
        # Recovery: stale offsets or a stale /Root; rescan object headers once.
        before = dict(self.xref)
        self._scan_index = {}
        self._scan_xref()
        if any(self._scan_index.get(num) != before.get(num) for num in self._scan_index):
            self.xref.update(self._scan_index)
            self.objs.clear()
            self._objstm_cache.clear()
            root = self.resolve(self.trailer.get("Root"))
            if not isinstance(root, dict) and "Root" in self.trailer:
                del self.trailer["Root"]
            if "Root" not in self.trailer:
                self._find_trailer_fallback()
            self.warnings.append("xref offsets stale; rebuilt from object scan")
            out = self._collect_pages()
        return out

    def _collect_pages(self):
        root = self.resolve(self.trailer.get("Root"))
        out = []
        visited = set()
        nodes = [0]

        def walk(node, inherited, depth):
            if nodes[0] > 20000 or depth > 32:
                return
            nodes[0] += 1
            node_obj = self.resolve(node)
            if not isinstance(node_obj, dict):
                return
            key = id(node_obj)
            if key in visited:
                return
            visited.add(key)
            inh = dict(inherited)
            for k in ("Resources", "MediaBox", "Rotate"):
                if k in node_obj:
                    inh[k] = node_obj[k]
            typ = str(node_obj.get("Type") or "")
            kids = self.resolve(node_obj.get("Kids"))
            if typ == "Page" or (typ != "Pages" and "Contents" in node_obj and not isinstance(kids, list)):
                out.append((node_obj, inh))
                return
            if isinstance(kids, list):
                for kid in kids:
                    walk(kid, inh, depth + 1)

        if isinstance(root, dict):
            walk(root.get("Pages"), {}, 0)
        if not out:
            # recovery: scan for page objects directly
            for num in sorted(self.xref):
                try:
                    obj = self.get_object(num)
                except Exception:
                    continue
                if isinstance(obj, dict) and str(obj.get("Type") or "") == "Page":
                    out.append((obj, {"Resources": obj.get("Resources")}))
        return out

    def page_content(self, page):
        contents = self.resolve(page.get("Contents"))
        streams = []
        if isinstance(contents, Stream):
            streams = [contents]
        elif isinstance(contents, list):
            for c in contents:
                c = self.resolve(c)
                if isinstance(c, Stream):
                    streams.append(c)
        parts = []
        for s in streams:
            try:
                raw = self.stream_data(s)
            except Exception:
                raw = None
            if raw:
                parts.append(raw)
        return b"\n".join(parts)


# ---------------------------------------------------------------------------
# Fonts: ToUnicode CMaps + /Differences glyph names + cp1252 fallback
# ---------------------------------------------------------------------------


def _cp1252_char(byte_val):
    try:
        ch = bytes([byte_val]).decode("cp1252")
    except UnicodeDecodeError:
        return "?"
    if ord(ch) < 32 and ch not in "\t\n\r":
        return " "
    return ch


def _cp1252(raw):
    out = []
    for b in raw:
        try:
            ch = bytes([b]).decode("cp1252")
        except UnicodeDecodeError:
            ch = "?"
        if ord(ch) < 32 and ch not in "\t\n\r":
            ch = " "
        out.append(ch)
    return "".join(out)


_CTRL_MAP = {9: " ", 10: " ", 13: " "}


def _hex_to_bytes(tok):
    h = re.sub(r"[^0-9A-Fa-f]", "", tok)
    if len(h) % 2:
        h += "0"
    try:
        return bytes.fromhex(h)
    except ValueError:
        return b""


def _utf16(b):
    try:
        return b.decode("utf-16-be")
    except Exception:
        return b.decode("latin-1", "replace")


def _parse_tounicode(data):
    text = data.decode("latin-1", "replace")
    cmap = {}
    lengths = set()

    def put(src, dst):
        if src:
            cmap[src] = dst
            lengths.add(len(src))

    for m in re.finditer(r"beginbfchar(.*?)endbfchar", text, re.S):
        for pair in re.finditer(r"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]*)>", m.group(1)):
            put(_hex_to_bytes(pair.group(1)), _utf16(_hex_to_bytes(pair.group(2))))
    for m in re.finditer(r"beginbfrange(.*?)endbfrange", text, re.S):
        body = m.group(1)
        pat = r"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]+)>\s*(?:<([0-9A-Fa-f\s]*)>|\[([^\]]*)\])"
        for mm in re.finditer(pat, body, re.S):
            lo_b = _hex_to_bytes(mm.group(1))
            hi_b = _hex_to_bytes(mm.group(2))
            if not lo_b or not hi_b:
                continue
            width = len(lo_b)
            lo = int.from_bytes(lo_b, "big")
            hi = int.from_bytes(hi_b, "big")
            if hi < lo or hi - lo > 65535:
                continue
            if mm.group(3) is not None:
                base = _utf16(_hex_to_bytes(mm.group(3)))
                for k in range(hi - lo + 1):
                    if not base:
                        val = ""
                    elif len(base) == 1:
                        cp = ord(base) + k
                        val = chr(cp) if cp <= 0x10FFFF else base
                    else:
                        cp = ord(base[-1]) + k
                        val = base[:-1] + chr(cp) if cp <= 0x10FFFF else base
                    put((lo + k).to_bytes(width, "big"), val)
            else:
                items = re.findall(r"<([0-9A-Fa-f\s]*)>", mm.group(4) or "")
                for k, item in enumerate(items[:hi - lo + 1]):
                    put((lo + k).to_bytes(width, "big"), _utf16(_hex_to_bytes(item)))
    return cmap, (sorted(lengths) if lengths else [1])


# Adobe glyph names commonly used inside /Differences arrays.
_GLYPH_TABLE = {
    "space": " ", "exclam": "!", "quotedbl": '"', "numbersign": "#",
    "dollar": "$", "percent": "%", "ampersand": "&", "quotesingle": "'",
    "quoteright": "\u2019", "quoteleft": "\u2018", "parenleft": "(",
    "parenright": ")", "asterisk": "*", "plus": "+", "comma": ",",
    "hyphen": "-", "minus": "-", "period": ".", "slash": "/",
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "colon": ":", "semicolon": ";", "less": "<", "equal": "=", "greater": ">",
    "question": "?", "at": "@", "bracketleft": "[", "backslash": "\\",
    "bracketright": "]", "asciicircum": "^", "underscore": "_", "grave": "`",
    "braceleft": "{", "bar": "|", "braceright": "}", "asciitilde": "~",
    "bullet": "\u2022", "endash": "\u2013", "emdash": "\u2014",
    "ellipsis": "\u2026", "quotedblleft": "\u201c", "quotedblright": "\u201d",
    "quotesinglbase": "\u201a", "quotedblbase": "\u201e", "dagger": "\u2020",
    "daggerdbl": "\u2021", "perthousand": "\u2030", "trademark": "\u2122",
    "fi": "fi", "fl": "fl", "ff": "ff", "ffi": "ffi", "ffl": "ffl",
    "copyright": "\u00a9", "registered": "\u00ae", "degree": "\u00b0",
    "plusminus": "\u00b1", "multiply": "\u00d7", "divide": "\u00f7",
    "mu": "\u00b5", "paragraph": "\u00b6", "section": "\u00a7",
    "germandbls": "\u00df", "AE": "\u00c6", "ae": "\u00e6", "OE": "\u0152",
    "oe": "\u0153", "Oslash": "\u00d8", "oslash": "\u00f8",
    "Aring": "\u00c5", "aring": "\u00e5", "Ccedilla": "\u00c7",
    "ccedilla": "\u00e7", "Eacute": "\u00c9", "eacute": "\u00e9",
    "Egrave": "\u00c8", "egrave": "\u00e8", "Euro": "\u20ac",
    "sterling": "\u00a3", "yen": "\u00a5", "cent": "\u00a2",
    "guillemotleft": "\u00ab", "guillemotright": "\u00bb",
    "questiondown": "\u00bf", "exclamdown": "\u00a1",
    "nbspace": " ", "nonbreakingspace": " ", "sfthyphen": "-",
    "dotlessi": "\u0131", "Lslash": "\u0141", "lslash": "\u0142",
}


def _glyph_to_char(name):
    if not name:
        return None
    if name in _GLYPH_TABLE:
        return _GLYPH_TABLE[name]
    if len(name) == 1 and name.isalpha():
        return name
    m = re.match(r"^uni([0-9A-Fa-f]{4})$", name)
    if m:
        return chr(int(m.group(1), 16))
    m = re.match(r"^u([0-9A-Fa-f]{4,6})$", name)
    if m:
        try:
            cp = int(m.group(1), 16)
            if cp <= 0x10FFFF:
                return chr(cp)
        except ValueError:
            return None
    m = re.match(r"^g(\d{1,3})$", name)
    if m:
        return None
    return None


class Font(object):
    __slots__ = ("cmap", "lengths", "differences")

    def __init__(self, cmap=None, lengths=None, differences=None):
        self.cmap = cmap
        self.lengths = lengths or ([1] if not cmap else sorted({len(k) for k in cmap}, reverse=True))
        self.differences = differences or {}

    def decode(self, raw):
        if not raw:
            return ""
        if self.cmap:
            out = []
            i = 0
            n = len(raw)
            lens = self.lengths
            while i < n:
                matched = False
                for length in lens:
                    if i + length <= n:
                        chunk = raw[i:i + length]
                        if chunk in self.cmap:
                            out.append(self.cmap[chunk])
                            i += length
                            matched = True
                            break
                if not matched:
                    b = raw[i]
                    ch = self.differences.get(b)
                    out.append(ch if ch is not None else _cp1252_char(b))
                    i += 1
            return "".join(out)
        if self.differences:
            out = []
            for b in raw:
                ch = self.differences.get(b)
                out.append(ch if ch is not None else _cp1252_char(b))
            return "".join(out)
        return _cp1252(raw)


def _parse_differences(enc):
    diffs = {}
    if not isinstance(enc, dict):
        return diffs
    arr = enc.get("Differences")
    if not isinstance(arr, list):
        return diffs
    code = 0
    for item in arr:
        if isinstance(item, bool):
            continue
        if isinstance(item, (int, float)):
            code = int(item)
        elif isinstance(item, Name):
            ch = _glyph_to_char(str(item))
            if ch is not None:
                diffs[code] = ch
            code += 1
    return diffs


def _fonts_from_resources(resources, doc):
    out = {}
    res = doc.resolve(resources)
    if not isinstance(res, dict):
        return out
    fdict = doc.resolve(res.get("Font"))
    if not isinstance(fdict, dict):
        return out
    for name, ref in fdict.items():
        try:
            fobj = doc.resolve(ref)
            if not isinstance(fobj, dict):
                continue
            cmap = None
            lengths = None
            tu = doc.resolve(fobj.get("ToUnicode"))
            if isinstance(tu, Stream):
                raw = None
                try:
                    raw = doc.stream_data(tu)
                except Exception:
                    raw = None
                if raw:
                    cmap, lengths = _parse_tounicode(raw)
            enc = doc.resolve(fobj.get("Encoding"))
            diffs = _parse_differences(enc)
            subtype = str(fobj.get("Subtype") or "")
            if not cmap and subtype == "Type0":
                lengths = [2]
            if cmap or diffs or subtype == "Type0":
                out[str(name)] = Font(cmap, lengths, diffs)
            else:
                out[str(name)] = Font(None, None, None)
        except Exception:
            continue
    return out


def _xobjects_from_resources(resources, doc):
    out = {}
    res = doc.resolve(resources)
    if not isinstance(res, dict):
        return out
    xdict = doc.resolve(res.get("XObject"))
    if not isinstance(xdict, dict):
        return out
    for name, ref in xdict.items():
        try:
            xobj = doc.resolve(ref)
            if isinstance(xobj, Stream):
                out[str(name)] = xobj
        except Exception:
            continue
    return out


# ---------------------------------------------------------------------------
# Content stream text extraction
# ---------------------------------------------------------------------------

_TEXT_WS = re.compile(r"[ \t\u00a0]+")


def _clean_line(text):
    text = text.replace("\u0000", "")
    text = _TEXT_WS.sub(" ", text)
    text = "".join(ch for ch in text if ch == " " or ord(ch) >= 32)
    return text.strip()


def _advance(text, size):
    return len(text) * max(size, 1.0) * 0.5


def _content_tokens(data):
    pos = 0
    n = len(data)
    while pos < n:
        pos = _skip_ws(data, pos, n)
        if pos >= n:
            break
        try:
            obj, pos2 = _parse_obj(data, pos, n, refs=False)
        except Exception:
            pos += 1
            continue
        if pos2 <= pos:
            pos += 1
            continue
        pos = pos2
        if isinstance(obj, Op) and str(obj) == "BI":
            # inline image: skip binary data up to whitespace + EI + whitespace
            m = re.search(rb"\sID[\s]", data[pos:pos + 64])
            if m:
                start = pos + m.end()
                m2 = re.search(rb"[\s]EI(?=[\s]|$)", data[start:])
                pos = start + m2.end() if m2 else n
            else:
                pos = n
            continue
        yield obj


def _extract_text(content, resources, doc, depth=0, stats=None):
    if depth > MAX_FORM_DEPTH:
        return []
    if stats is None:
        stats = {"images": 0}
    fonts = _fonts_from_resources(resources, doc)
    xobjects = _xobjects_from_resources(resources, doc)
    lines = []
    cur = []
    state = {"x": 0.0, "y": 0.0, "size": 12.0, "leading": 0.0, "font": None,
             "space": False}

    def flush():
        if cur:
            txt = _clean_line("".join(cur))
            if txt:
                lines.append(txt)
            del cur[:]
        state["space"] = False

    def emit(text):
        if not text:
            return
        if state["space"] and cur:
            cur.append(" ")
        cur.append(text)
        state["space"] = False

    operands = []

    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    for tok in _content_tokens(content):
        if not isinstance(tok, Op):
            operands.append(tok)
            if len(operands) > 24:
                del operands[0]
            continue
        op = str(tok)
        try:
            if op == "BT":
                flush()
                state["x"] = 0.0
                state["y"] = 0.0
            elif op == "ET":
                flush()
            elif op == "Tf":
                if len(operands) >= 2:
                    state["font"] = fonts.get(str(operands[-2]))
                    if num(operands[-1]) and operands[-1]:
                        state["size"] = abs(float(operands[-1]))
            elif op in ("Td", "TD"):
                if len(operands) >= 2 and num(operands[-2]) and num(operands[-1]):
                    tx, ty = float(operands[-2]), float(operands[-1])
                    if op == "TD":
                        state["leading"] = -ty
                    threshold = max(0.5, state["size"] * 0.4)
                    if abs(ty) > threshold:
                        flush()
                        state["x"] += tx
                        state["y"] += ty
                    else:
                        if tx > max(0.5, state["size"] * 0.18):
                            state["space"] = True
                        state["x"] += tx
                        state["y"] += ty
            elif op == "Tm":
                if len(operands) >= 6 and all(num(v) for v in operands[-6:]):
                    e, f = float(operands[-2]), float(operands[-1])
                    if abs(f - state["y"]) > max(0.5, state["size"] * 0.4):
                        flush()
                    elif e - state["x"] > max(0.5, state["size"] * 0.18):
                        state["space"] = True
                    state["x"], state["y"] = e, f
            elif op == "T*":
                flush()
                state["y"] -= state["leading"] or state["size"] * 1.2
                state["x"] = 0.0
            elif op == "TL":
                if operands and num(operands[-1]):
                    state["leading"] = float(operands[-1])
            elif op in ("Tj", "'", '"'):
                if op != "Tj":
                    flush()
                    state["y"] -= state["leading"] or state["size"] * 1.2
                    state["x"] = 0.0
                if operands:
                    s = operands[-1]
                    if isinstance(s, bytes):
                        txt = _decode_bytes(s, state["font"])
                        if txt:
                            emit(txt)
                            state["x"] += _advance(txt, state["size"])
            elif op == "TJ":
                if operands and isinstance(operands[-1], list):
                    for item in operands[-1]:
                        if isinstance(item, bytes):
                            txt = _decode_bytes(item, state["font"])
                            if txt:
                                emit(txt)
                                state["x"] += _advance(txt, state["size"])
                        elif num(item):
                            shift = -float(item) / 1000.0 * state["size"]
                            state["x"] += shift
                            if shift > max(0.5, state["size"] * 0.15):
                                state["space"] = True
            elif op == "Do":
                if operands and isinstance(operands[-1], Name):
                    xobj = xobjects.get(str(operands[-1]))
                    if isinstance(xobj, Stream):
                        subtype = str(xobj.dict.get("Subtype") or "")
                        if subtype == "Image":
                            stats["images"] = stats.get("images", 0) + 1
                        elif subtype == "Form" and depth < MAX_FORM_DEPTH:
                            raw = None
                            try:
                                raw = doc.stream_data(xobj)
                            except Exception:
                                raw = None
                            if raw:
                                flush()
                                sub_res = xobj.dict.get("Resources")
                                if sub_res is None:
                                    sub_res = resources
                                sub = _extract_text(raw, sub_res, doc, depth + 1, stats)
                                if sub:
                                    lines.extend(sub)
        except Exception:
            pass
        operands = []
    flush()
    return lines


def _decode_bytes(raw, font):
    if font is None:
        return _cp1252(raw)
    try:
        return font.decode(raw)
    except Exception:
        return _cp1252(raw)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def looks_like_pdf(path):
    """True when the file starts with a PDF header (within the first 1 KiB)."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(1024)
    except OSError:
        return False
    return b"%PDF-" in head


def locate(pdf_name, page, line):
    """Build a page/line locator such as ``facsimile.pdf#p2-L14``."""
    name = str(pdf_name or "document.pdf")
    return "%s#p%d-L%d" % (name, int(page), int(line))


def _extract(path, page_limit=None, page_number=None):
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_INPUT_BYTES + 1)
    except OSError:
        raise PdfError("SP-PDF-READ", "无法读取 PDF 文件（路径不存在或不可读）")
    if not data:
        raise PdfError("SP-PDF-EMPTY", "PDF 文件为空")
    truncated_input = len(data) > MAX_INPUT_BYTES
    if truncated_input:
        data = data[:MAX_INPUT_BYTES]
    try:
        doc = PdfDoc(data)
    except PdfError:
        raise
    except Exception as exc:
        raise PdfError("SP-PDF-PARSE", "PDF 结构解析失败：%s" % type(exc).__name__)
    warnings = list(doc.warnings)
    if truncated_input:
        warnings.append("输入超过 64MB 上限，已截断解析；请分页处理大文件")
    result = {
        "ok": True,
        "path": str(path),
        "version": doc.version,
        "pages_total": 0,
        "encrypted": bool(doc.encrypted),
        "text_layer": False,
        "ocr_required": False,
        "likely_scanned": False,
        "image_xobjects": 0,
        "total_chars": 0,
        "pages_extracted": 0,
        "page_limit_applied": False,
        "page_selected": None,
        "pages": [],
        "warnings": warnings,
        "note": "",
    }
    if doc.encrypted:
        warnings.append("PDF 为加密文档：未解密、未提取文本，也未补造内容；请改用已授权的可读副本")
        result["note"] = "encrypted: 未解密，未提取文本；需提供已授权/已解密的副本"
        return result
    all_pages = doc.pages()
    result["pages_total"] = len(all_pages)
    selected = [(i, page, inh) for i, (page, inh) in enumerate(all_pages, 1)]
    if page_limit is not None and page_limit > 0 and len(selected) > page_limit:
        result["page_limit_applied"] = True
        selected = selected[:page_limit]
    if page_number is not None:
        try:
            pn = int(page_number)
        except (TypeError, ValueError):
            pn = 0
        result["page_selected"] = pn
        selected = [item for item in selected if item[0] == pn]
    total_images = 0
    for pno, page, inh in selected:
        stats = {"images": 0}
        lines = []
        try:
            content = doc.page_content(page)
            if content:
                lines = _extract_text(content, inh.get("Resources"), doc, 0, stats)
        except Exception as exc:
            warnings.append("第 %d 页提取失败：%s" % (pno, type(exc).__name__))
        total_images += stats.get("images", 0)
        chars = sum(len(x) for x in lines)
        result["pages"].append({
            "page": pno,
            "line_count": len(lines),
            "char_count": chars,
            "first_line": (lines[0][:120] if lines else ""),
            "lines": lines,
        })
    result["pages_extracted"] = len(result["pages"])
    result["image_xobjects"] = total_images
    result["total_chars"] = sum(p["char_count"] for p in result["pages"])
    result["text_layer"] = result["total_chars"] > 0
    n_pages = len(result["pages"])
    result["likely_scanned"] = bool(n_pages and total_images > 0 and result["total_chars"] < 20 * n_pages)
    result["ocr_required"] = (not result["text_layer"]) and n_pages > 0
    for w in doc.warnings:
        if w not in warnings:
            warnings.append(w)
    if result["pages_total"] == 0 and not result["pages"]:
        result["note"] = "no_pages: 未发现任何页面对象（文件可能损坏或被裁剪）；未猜测内容"
    elif result["ocr_required"]:
        result["note"] = "no_text_layer: 未发现可提取文本层，可能为扫描件，需 OCR 或人工录入；本工具不生成/不猜测内容"
    elif result["likely_scanned"]:
        result["note"] = "sparse_text: 文本很少且含图片对象，可能仅部分页面有文本层；缺页需 OCR"
    else:
        result["note"] = "text_layer: 已按页/行提取嵌入文本层，可用 file.pdf#pN-Ln 定位"
    return result


def extract_pdf(path, page_limit=None, page_number=None):
    """Extract a PDF text layer; on error returns ``ok: False`` with a code."""
    try:
        return _extract(path, page_limit, page_number)
    except PdfError as exc:
        res = _error_payload(path, {"code": exc.code, "message": exc.message}, exc.message)
        return res
    except Exception as exc:
        msg = "PDF 解析异常：%s" % type(exc).__name__
        return _error_payload(path, {"code": "SP-PDF-UNEXPECTED", "message": msg}, msg)


def _error_payload(path, error, note):
    return {
        "ok": False,
        "path": str(path),
        "error": error,
        "pages_total": 0,
        "pages_extracted": 0,
        "page_selected": None,
        "pages": [],
        "text_layer": False,
        "ocr_required": False,
        "likely_scanned": False,
        "encrypted": False,
        "image_xobjects": 0,
        "total_chars": 0,
        "page_limit_applied": False,
        "warnings": [note],
        "note": note,
    }


def format_text(pages, max_chars=None):
    """Render extracted pages as ``[pN Ln] line`` rows (deterministic)."""
    out = []
    used = 0
    for page in pages or []:
        pno = page.get("page", 0)
        for lno, line in enumerate(page.get("lines", []), 1):
            row = "[p%d L%d] %s" % (pno, lno, line)
            if max_chars is not None and used + len(row) + 1 > max_chars:
                return "\n".join(out)
            out.append(row)
            used += len(row) + 1
    return "\n".join(out)


def extract_text(path, page_limit=None, max_chars=None, page_number=None):
    """Plain-text version with ``[pN Ln]`` line markers (deterministic)."""
    res = extract_pdf(path, page_limit=page_limit, page_number=page_number)
    if not res.get("ok"):
        return ""
    return format_text(res.get("pages"), max_chars=max_chars)
