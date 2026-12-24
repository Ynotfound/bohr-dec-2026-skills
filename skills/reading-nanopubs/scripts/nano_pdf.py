"""Deterministic stdlib-only PDF text extraction for reading-nanopubs.

Pipeline: object scan (including /ObjStm streams) -> stream filters
(Flate/ASCIIHex/ASCII85/RunLength, PNG/TIFF predictors) -> page tree and
Form XObject traversal -> font decoding (/ToUnicode CMap, /Encoding
/Differences glyph names, base encodings, glyph widths) -> content
interpretation (Tm/Td/TD/T*/Tj/TJ with advances) -> line and paragraph
assembly (spacing, dehyphenation, repeated header/footer removal) ->
form-feed separated pages consumed by nano_io.split_text_blocks.
No third-party libraries, no clocks, no randomness.
"""
import re
import unicodedata
import zlib

MAX_OBJ = 20000
MAX_PAGES = 300
MAX_STREAMS = 3000
MAX_STREAM_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024

_WS = b"\x00\t\n\x0c\r "
_DELIM = b"()<>[]{}/%"
_NUM = re.compile(rb"[+-]?(?:\d+\.\d*|\.\d+|\d+)")
_OBJ = re.compile(rb"(?<![0-9A-Za-z])(\d+)\s+(\d+)\s+obj\b")


class PdfName(str):
    __slots__ = ()


class Ref(object):
    __slots__ = ("num", "gen")

    def __init__(self, num, gen=0):
        self.num = num
        self.gen = gen


class Stream(object):
    __slots__ = ("dict", "raw")

    def __init__(self, d, raw):
        self.dict = d
        self.raw = raw


def _name(v):
    if isinstance(v, PdfName):
        return str(v)
    return ""


def _skip_ws(data, i, n):
    while i < n:
        c = data[i]
        if c in _WS:
            i += 1
        elif c == 37:
            j = data.find(b"\n", i)
            jr = data.find(b"\r", i)
            if j < 0 or (0 <= jr < j):
                j = jr
            if j < 0:
                return n
            i = j + 1
        else:
            break
    return i


def _read_name(data, i, n):
    i += 1
    out = bytearray()
    while i < n:
        c = data[i]
        if c in _WS or c in _DELIM:
            break
        if c == 35 and i + 2 < n:
            try:
                out.append(int(data[i + 1:i + 3], 16))
                i += 3
                continue
            except ValueError:
                pass
        out.append(c)
        i += 1
    return PdfName(out.decode("latin-1")), i


def _read_literal(data, i, n):
    i += 1
    depth = 1
    out = bytearray()
    mp = {110: 10, 114: 13, 116: 9, 98: 8, 102: 12}
    while i < n:
        c = data[i]
        if c == 92:
            i += 1
            if i >= n:
                break
            e = data[i]
            if 48 <= e <= 55:
                oct_digits = bytes([e])
                i += 1
                for _ in range(2):
                    if i < n and 48 <= data[i] <= 55:
                        oct_digits += bytes([data[i]])
                        i += 1
                    else:
                        break
                out.append(int(oct_digits, 8) & 255)
                continue
            if e in mp:
                out.append(mp[e])
            elif e in (10, 13):
                if e == 13 and i + 1 < n and data[i + 1] == 10:
                    i += 1
            else:
                out.append(e)
            i += 1
            continue
        if c == 40:
            depth += 1
            out.append(c)
            i += 1
            continue
        if c == 41:
            depth -= 1
            if depth == 0:
                i += 1
                break
            out.append(c)
            i += 1
            continue
        out.append(c)
        i += 1
    return bytes(out), i


def _read_hex(data, i, n):
    j = data.find(b">", i + 1)
    if j < 0:
        j = n
    hx = re.sub(rb"[^0-9A-Fa-f]", b"", data[i + 1:j])
    if len(hx) % 2:
        hx += b"0"
    try:
        out = bytes.fromhex(hx.decode("ascii"))
    except ValueError:
        out = b""
    return out, min(j + 1, n)


def _parse_value(data, i, n, depth=0):
    i = _skip_ws(data, i, n)
    if i >= n:
        return None, i
    c = data[i]
    if c == 40:
        return _read_literal(data, i, n)
    if c == 60:
        if data[i:i + 2] == b"<<":
            i += 2
            d = {}
            if depth > 40:
                return d, i
            while True:
                i = _skip_ws(data, i, n)
                if i >= n:
                    break
                if data[i:i + 2] == b">>":
                    i += 2
                    break
                k, i = _parse_value(data, i, n, depth + 1)
                if not isinstance(k, PdfName):
                    if i < n:
                        i += 1
                    continue
                v, i = _parse_value(data, i, n, depth + 1)
                d[str(k)] = v
            return d, i
        return _read_hex(data, i, n)
    if c == 91:
        i += 1
        arr = []
        if depth > 40:
            j = data.find(b"]", i)
            return arr, (j + 1 if j >= 0 else n)
        while True:
            i = _skip_ws(data, i, n)
            if i >= n:
                break
            if data[i] == 93:
                i += 1
                break
            v, i2 = _parse_value(data, i, n, depth + 1)
            if i2 == i:
                i += 1
                continue
            arr.append(v)
            i = i2
        return arr, i
    if c == 47:
        return _read_name(data, i, n)
    if c == 41:
        return None, i + 1
    m = _NUM.match(data, i)
    if m and (m.end() >= n or data[m.end()] in _WS or data[m.end()] in _DELIM):
        s = m.group(0)
        i2 = m.end()
        try:
            if b"." in s:
                return float(s), i2
            val = int(s)
        except ValueError:
            return 0, i2
        if val >= 0:
            m2 = re.match(rb"\s+(\d+)\s+R(?![A-Za-z0-9])", data[i2:i2 + 32])
            if m2:
                return Ref(val, int(m2.group(1))), i2 + m2.end()
        return val, i2
    j = i
    while j < n and data[j] not in _WS and data[j] not in _DELIM:
        j += 1
    if j == i:
        j = i + 1
    kw = data[i:j].decode("latin-1")
    if kw == "true":
        return True, j
    if kw == "false":
        return False, j
    if kw == "null":
        return None, j
    return ("kw", kw), j


def _scan_objects(data):
    objs = {}
    pos = 0
    n = len(data)
    count = 0
    while count < MAX_OBJ:
        m = _OBJ.search(data, pos)
        if not m:
            break
        num = int(m.group(1))
        count += 1
        i = m.end()
        try:
            val, i = _parse_value(data, i, n)
        except Exception:
            pos = m.end()
            continue
        i = _skip_ws(data, i, n)
        if data[i:i + 6] == b"stream" and isinstance(val, dict):
            i += 6
            if data[i:i + 2] == b"\r\n":
                i += 2
            elif data[i:i + 1] in (b"\n", b"\r"):
                i += 1
            ln = val.get("Length")
            raw = None
            if isinstance(ln, int) and 0 <= ln <= n - i:
                tail = data[i + ln:i + ln + 24]
                if b"endstream" in tail:
                    raw = data[i:i + ln]
                    i = i + ln
            if raw is None:
                j = data.find(b"endstream", i)
                if j < 0:
                    j = n
                raw = data[i:j]
                if raw.endswith(b"\r\n"):
                    raw = raw[:-2]
                elif raw.endswith(b"\n") or raw.endswith(b"\r"):
                    raw = raw[:-1]
                i = j
            val = Stream(val, raw)
        if isinstance(val, tuple) and val[:1] == ("kw",):
            pos = m.end()
            continue
        objs[num] = val
        j = data.find(b"endobj", i)
        pos = j if j > i else i + 1
    return objs


def _flate(data):
    try:
        return zlib.decompress(data)
    except zlib.error:
        try:
            return zlib.decompressobj().decompress(data, MAX_STREAM_BYTES)
        except Exception:
            return None


def _runlength(data):
    out = bytearray()
    i = 0
    n = len(data)
    while i < n and len(out) < MAX_STREAM_BYTES:
        L = data[i]
        i += 1
        if L == 128:
            break
        if L < 128:
            out += data[i:i + L + 1]
            i += L + 1
        else:
            if i < n:
                out += bytes([data[i]]) * (257 - L)
                i += 1
    return bytes(out)


def _asciihex(data):
    hx = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0])
    if len(hx) % 2:
        hx += b"0"
    try:
        return bytes.fromhex(hx.decode("ascii"))
    except Exception:
        return None


def _ascii85(data):
    import base64
    s = data.strip()
    try:
        if s.startswith(b"<~"):
            return base64.a85decode(s, adobe=True)
        return base64.a85decode(re.sub(rb"\s+", b"", s))
    except Exception:
        return None


def _apply_predictor(data, parms, resolve):
    if not isinstance(parms, dict):
        return data
    try:
        pred = int(resolve(parms.get("Predictor")) or 1)
    except Exception:
        return data
    if pred <= 1:
        return data
    try:
        cols = int(resolve(parms.get("Columns")) or 1)
        colors = int(resolve(parms.get("Colors")) or 1)
        bpc = int(resolve(parms.get("BitsPerComponent")) or 8)
    except Exception:
        return data
    bpp = max(1, (colors * bpc + 7) // 8)
    rowlen = (cols * colors * bpc + 7) // 8
    if rowlen <= 0 or rowlen > 4096:
        return data
    if pred == 2:
        out = bytearray(data)
        for r in range(0, len(out), rowlen):
            for k in range(bpp, min(rowlen, len(out) - r)):
                out[r + k] = (out[r + k] + out[r + k - bpp]) & 255
        return bytes(out)
    if 10 <= pred <= 15:
        out = bytearray()
        prev = bytearray(rowlen)
        i = 0
        n = len(data)
        while i < n:
            ft = data[i]
            i += 1
            row = bytearray(data[i:i + rowlen])
            i += rowlen
            if len(row) < rowlen:
                row += bytearray(rowlen - len(row))
            if ft == 1:
                for k in range(bpp, rowlen):
                    row[k] = (row[k] + row[k - bpp]) & 255
            elif ft == 2:
                for k in range(rowlen):
                    row[k] = (row[k] + prev[k]) & 255
            elif ft == 3:
                for k in range(rowlen):
                    left = row[k - bpp] if k >= bpp else 0
                    row[k] = (row[k] + ((left + prev[k]) >> 1)) & 255
            elif ft == 4:
                for k in range(rowlen):
                    a = row[k - bpp] if k >= bpp else 0
                    b = prev[k]
                    c = prev[k - bpp] if k >= bpp else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    row[k] = (row[k] + pr) & 255
            out += row
            prev = row
        return bytes(out)
    return data


_ACCENT_WORDS = [
    ("ACUTE", "acute"), ("GRAVE", "grave"), ("CIRCUMFLEX", "circumflex"),
    ("DIAERESIS", "dieresis"), ("TILDE", "tilde"), ("RING ABOVE", "ring"),
    ("CEDILLA", "cedilla"), ("CARON", "caron"), ("MACRON", "macron"),
    ("BREVE", "breve"), ("OGONEK", "ogonek"), ("DOT ABOVE", "dotaccent"),
    ("DOUBLE ACUTE", "hungarumlaut"),
]


def _build_glyphs():
    g = {}
    for i, nm in enumerate("space exclam quotedbl numbersign dollar percent ampersand quotesingle parenleft parenright asterisk plus comma hyphen period slash zero one two three four five six seven eight nine colon semicolon less equal greater question at".split()):
        g[nm] = chr(32 + i)
    for i, nm in enumerate("A B C D E F G H I J K L M N O P Q R S T U V W X Y Z".split()):
        g[nm] = chr(65 + i)
    for i, nm in enumerate("a b c d e f g h i j k l m n o p q r s t u v w x y z".split()):
        g[nm] = chr(97 + i)
    for i, nm in enumerate("bracketleft backslash bracketright asciicircum underscore grave braceleft bar braceright asciitilde".split()):
        g[nm] = chr(91 + i)
    pairs = (
        ("\u2018", "quoteleft"), ("\u2019", "quoteright"), ("\u201a", "quotesinglbase"),
        ("\u201c", "quotedblleft"), ("\u201d", "quotedblright"), ("\u201e", "quotedblbase"),
        ("\u2020", "dagger"), ("\u2021", "daggerdbl"), ("\u2022", "bullet"),
        ("\u2026", "ellipsis"), ("\u2030", "perthousand"), ("\u2039", "guilsinglleft"),
        ("\u203a", "guilsinglright"), ("\u2013", "endash"), ("\u2014", "emdash"),
        ("\u2212", "minus"), ("\u2010", "hyphen"), ("\u00ad", "sfthyphen"),
        (" ", "nbspace"), (" ", "nonbreakingspace"), ("\u00b7", "periodcentered"),
        ("\u00b7", "middot"), ("\u00b0", "degree"), ("\u00b1", "plusminus"),
        ("\u00d7", "multiply"), ("\u00f7", "divide"), ("\u03bc", "mu"),
        ("\u00a7", "section"), ("\u00b6", "paragraph"), ("\u00a2", "cent"),
        ("\u00a3", "sterling"), ("\u00a5", "yen"), ("\u20ac", "Euro"),
        ("\u2122", "trademark"), ("\u00a9", "copyright"), ("\u00ae", "registered"),
        ("\u00aa", "ordfeminine"), ("\u00ba", "ordmasculine"), ("\u00ac", "logicalnot"),
        ("\u00af", "macron"), ("\u00b4", "acute"), ("\u00b8", "cedilla"),
        ("\u00bc", "onequarter"), ("\u00bd", "onehalf"), ("\u00be", "threequarters"),
        ("\u00bf", "questiondown"), ("\u00a1", "exclamdown"),
        ("\u00ab", "guillemotleft"), ("\u00bb", "guillemotright"),
        ("\u00a6", "brokenbar"), ("\u00a4", "currency"), ("\u00b5", "micro"),
        ("ff", "ff"), ("fi", "fi"), ("fl", "fl"), ("ffi", "ffi"), ("ffl", "ffl"),
        ("\u2260", "notequal"), ("\u2264", "lessequal"), ("\u2265", "greaterequal"),
        ("\u2248", "approxequal"), ("\u221e", "infinity"), ("\u2202", "partialdiff"),
        ("\u2211", "summation"), ("\u220f", "product"), ("\u222b", "integral"),
        ("\u221a", "radical"), ("\u2208", "element"), ("\u2192", "arrowright"),
        ("\u2190", "arrowleft"), ("\u2191", "arrowup"), ("\u2193", "arrowdown"),
        ("\u2194", "arrowboth"), ("\u21d2", "arrowdblright"), ("\u221d", "proportional"),
        ("\u2220", "angle"), ("\u22a5", "perpendicular"), ("\u223c", "similar"),
        ("\u2245", "congruent"), ("\u2261", "equivalence"),
    )
    for ch, nm in pairs:
        g.setdefault(nm, ch)
    for nm in "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda nu xi omicron pi rho sigma tau upsilon phi chi psi omega".split():
        try:
            g[nm] = unicodedata.lookup("GREEK SMALL LETTER " + nm.upper())
            g[nm.capitalize()] = unicodedata.lookup("GREEK CAPITAL LETTER " + nm.upper())
        except KeyError:
            pass
    for base in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ":
        kind = "SMALL" if base.islower() else "CAPITAL"
        for word, short in _ACCENT_WORDS:
            nm = base + short
            if nm in g:
                continue
            try:
                g[nm] = unicodedata.lookup("LATIN %s LETTER %s WITH %s" % (kind, base.upper(), word))
            except KeyError:
                pass
    for nm, uname in (
        ("germandbls", "LATIN SMALL LETTER SHARP S"), ("dotlessi", "LATIN SMALL LETTER DOTLESS I"),
        ("ae", "LATIN SMALL LETTER AE"), ("AE", "LATIN CAPITAL LETTER AE"),
        ("oe", "LATIN SMALL LIGATURE OE"), ("OE", "LATIN CAPITAL LIGATURE OE"),
        ("oslash", "LATIN SMALL LETTER O WITH STROKE"), ("Oslash", "LATIN CAPITAL LETTER O WITH STROKE"),
        ("lslash", "LATIN SMALL LETTER L WITH STROKE"), ("Lslash", "LATIN CAPITAL LETTER L WITH STROKE"),
        ("eth", "LATIN SMALL LETTER ETH"), ("ETH", "LATIN CAPITAL LETTER ETH"),
        ("thorn", "LATIN SMALL LETTER THORN"), ("THORN", "LATIN CAPITAL LETTER THORN"),
    ):
        try:
            g.setdefault(nm, unicodedata.lookup(uname))
        except KeyError:
            pass
    return g


_GLYPHS = _build_glyphs()


def glyph_char(name):
    if not name:
        return None
    if name in _GLYPHS:
        return _GLYPHS[name]
    if re.fullmatch(r"(?:uni[0-9A-Fa-f]{4})+", name):
        hx = name.replace("uni", "")
        try:
            return "".join(chr(int(hx[i:i + 4], 16)) for i in range(0, len(hx), 4))
        except ValueError:
            return None
    m = re.fullmatch(r"u([0-9A-Fa-f]{4,6})", name)
    if m:
        try:
            cp = int(m.group(1), 16)
            if 0 < cp <= 0x10FFFF:
                return chr(cp)
        except ValueError:
            pass
    base = re.split(r"[._]", name)[0]
    if base and base != name:
        return glyph_char(base)
    return None


def _simple_encoding(base_name):
    codec = {"MacRomanEncoding": "mac_roman", "WinAnsiEncoding": "cp1252"}.get(base_name or "", "latin-1")
    table = []
    for b in range(256):
        try:
            table.append(bytes([b]).decode(codec))
        except UnicodeDecodeError:
            table.append(chr(b) if b >= 160 else "")
    if base_name == "StandardEncoding":
        table[0x27] = "\u2019"
        table[0x60] = "\u2018"
    return table


def _hex_to_text(hx):
    hx = re.sub(r"\s+", "", hx)
    if len(hx) % 2:
        hx += "0"
    try:
        raw = bytes.fromhex(hx)
    except ValueError:
        return ""
    if not raw:
        return ""
    if len(raw) == 1:
        return chr(raw[0])
    if len(raw) == 2:
        v = raw[0] * 256 + raw[1]
        if v == 0:
            return ""
        if 0xD800 <= v <= 0xDFFF:
            return ""
        return chr(v)
    try:
        return raw.decode("utf-16-be", "ignore").replace("\x00", "")
    except Exception:
        return ""


def _parse_tounicode(text):
    cmap = {}
    code_len = None
    m = re.search(r"begincodespacerange(.*?)endcodespacerange", text, re.S)
    if m:
        mc = re.search(r"<([0-9A-Fa-f]+)>", m.group(1))
        if mc:
            code_len = max(1, len(mc.group(1)) // 2)
    for m in re.finditer(r"beginbfchar(.*?)endbfchar", text, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", m.group(1)):
            try:
                cmap[int(src, 16)] = _hex_to_text(dst)
            except ValueError:
                pass
    for m in re.finditer(r"beginbfrange(.*?)endbfrange", text, re.S):
        body = m.group(1)
        for mm in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[([^\]]*)\])", body, re.S):
            try:
                lo, hi = int(mm.group(1), 16), int(mm.group(2), 16)
            except ValueError:
                continue
            if hi < lo or hi - lo > 4096:
                continue
            if mm.group(3) is not None:
                start = _hex_to_text(mm.group(3))
                if not start:
                    continue
                for k in range(hi - lo + 1):
                    if len(start) == 1:
                        cp = ord(start) + k
                        if cp <= 0x10FFFF:
                            cmap[lo + k] = chr(cp)
                    elif k == 0:
                        cmap[lo] = start
            else:
                for k, item in enumerate(re.findall(r"<([0-9A-Fa-f]+)>", mm.group(4) or "")):
                    if lo + k > hi:
                        break
                    cmap[lo + k] = _hex_to_text(item)
    return cmap, code_len


class PDFDoc(object):
    def __init__(self, data):
        self.data = data
        self.objs = _scan_objects(data)
        self.cache = {}
        self.spent = 0
        self.streams = 0
        try:
            self._expand_objstm()
        except Exception:
            pass

    def resolve(self, v, depth=0):
        while isinstance(v, Ref) and depth < 20:
            v = self.objs.get(v.num)
            depth += 1
        return v

    def _expand_objstm(self):
        for num in sorted(self.objs):
            st = self.objs.get(num)
            if not isinstance(st, Stream) or _name(st.dict.get("Type")) != "ObjStm":
                continue
            data = self.decode(st)
            if not data:
                continue
            try:
                n = int(self.resolve(st.dict.get("N")) or 0)
                first = int(self.resolve(st.dict.get("First")) or 0)
            except Exception:
                continue
            if n <= 0 or first > len(data) or n > 5000:
                continue
            nums = re.findall(rb"\d+", data[:first])
            pairs = []
            for i in range(min(n, len(nums) // 2)):
                try:
                    pairs.append((int(nums[2 * i]), int(nums[2 * i + 1])))
                except ValueError:
                    break
            for idx, (onum, off) in enumerate(pairs):
                if onum in self.objs or onum <= 0:
                    continue
                start = first + off
                end = first + pairs[idx + 1][1] if idx + 1 < len(pairs) else len(data)
                if start >= len(data):
                    continue
                try:
                    v, _ = _parse_value(data, start, min(end, len(data)))
                except Exception:
                    continue
                if isinstance(v, tuple) and v[:1] == ("kw",):
                    continue
                self.objs[onum] = v

    def decode(self, stream):
        key = id(stream)
        if key in self.cache:
            return self.cache[key]
        self.cache[key] = None
        if isinstance(stream, Ref):
            stream = self.resolve(stream)
        if not isinstance(stream, Stream):
            return None
        if self.streams >= MAX_STREAMS:
            return None
        self.streams += 1
        d = stream.dict
        flt = self.resolve(d.get("Filter"))
        if isinstance(flt, (PdfName, str)):
            filters = [str(flt)]
        elif isinstance(flt, list):
            filters = [str(self.resolve(x)) for x in flt]
        else:
            filters = []
        parms = self.resolve(d.get("DecodeParms"))
        plist = parms if isinstance(parms, list) else None
        data = stream.raw
        for idx, f in enumerate(filters):
            f = f.lstrip("/")
            if f in ("FlateDecode", "Fl"):
                data = _flate(data)
            elif f in ("ASCIIHexDecode", "AHx"):
                data = _asciihex(data)
            elif f in ("ASCII85Decode", "A85"):
                data = _ascii85(data)
            elif f in ("RunLengthDecode", "RL"):
                data = _runlength(data)
            else:
                data = None
            if data is None or len(data) > MAX_STREAM_BYTES:
                data = None
                break
            if f in ("FlateDecode", "Fl"):
                p = self.resolve(plist[idx] if plist is not None and idx < len(plist) else parms)
                if isinstance(p, dict):
                    try:
                        data = _apply_predictor(data, p, self.resolve)
                    except Exception:
                        data = None
                    if data is None:
                        break
        if data is not None:
            self.spent += len(data)
            if self.spent > MAX_TOTAL_BYTES:
                data = None
        self.cache[key] = data
        return data

    def _walk_pages(self, node, inherited, out, seen, depth=0):
        if depth > 30 or len(out) >= MAX_PAGES:
            return
        if isinstance(node, Ref):
            if node.num in seen:
                return
            seen.add(node.num)
            node = self.objs.get(node.num)
        if not isinstance(node, dict):
            return
        t = _name(node.get("Type"))
        res = node.get("Resources", inherited)
        if t == "Pages" or ("Kids" in node and t != "Page"):
            kids = self.resolve(node.get("Kids"))
            if isinstance(kids, list):
                for k in kids:
                    self._walk_pages(k, res, out, seen, depth + 1)
        elif t == "Page":
            out.append((node, res))

    def pages(self):
        out = []
        cat = None
        for num in sorted(self.objs):
            o = self.objs[num]
            if isinstance(o, dict) and _name(o.get("Type")) == "Catalog":
                cat = o
        if cat is not None:
            self._walk_pages(cat.get("Pages"), cat.get("Resources"), out, set())
        if not out:
            for num in sorted(self.objs):
                o = self.objs[num]
                if isinstance(o, dict) and _name(o.get("Type")) == "Page":
                    out.append((o, o.get("Resources")))
        return out[:MAX_PAGES]


def _build_font(font, doc):
    fo = doc.resolve(font)
    info = {"cid": False, "code_len": 1, "cmap": {}, "enc": None, "widths": {}, "wranges": [], "dw": 500.0}
    if not isinstance(fo, dict):
        return info
    subtype = _name(fo.get("Subtype"))
    tu = doc.resolve(fo.get("ToUnicode"))
    if isinstance(tu, Stream):
        raw = doc.decode(tu)
        if raw:
            try:
                cmap, clen = _parse_tounicode(raw.decode("latin-1", "ignore"))
            except Exception:
                cmap, clen = {}, None
            info["cmap"] = cmap
            if clen:
                info["code_len"] = clen
    if subtype == "Type0":
        info["cid"] = True
        if info["code_len"] == 1:
            info["code_len"] = 2
        desc = doc.resolve(fo.get("DescendantFonts"))
        if isinstance(desc, list) and desc:
            df = doc.resolve(desc[0])
            if isinstance(df, dict):
                try:
                    dw = doc.resolve(df.get("DW"))
                    info["dw"] = float(dw) if isinstance(dw, (int, float)) and dw > 0 else 1000.0
                except Exception:
                    info["dw"] = 1000.0
                W = doc.resolve(df.get("W"))
                if isinstance(W, list):
                    i = 0
                    while i < len(W):
                        a = doc.resolve(W[i])
                        if i + 1 >= len(W):
                            break
                        b = doc.resolve(W[i + 1])
                        if isinstance(b, list):
                            try:
                                c0 = int(a)
                            except Exception:
                                break
                            for k, w in enumerate(b):
                                try:
                                    info["widths"][c0 + k] = float(doc.resolve(w))
                                except Exception:
                                    pass
                            i += 2
                        else:
                            if i + 2 >= len(W):
                                break
                            try:
                                c0, c1, w = int(a), int(b), float(doc.resolve(W[i + 2]))
                                if 0 <= c1 - c0 <= 65536:
                                    info["wranges"].append((c0, c1, w))
                            except Exception:
                                pass
                            i += 3
        return info
    enc = fo.get("Encoding")
    base_name = None
    diffs = None
    if isinstance(enc, (PdfName, str)):
        base_name = str(enc)
    elif isinstance(enc, dict):
        base_name = _name(enc.get("BaseEncoding")) or None
        diffs = doc.resolve(enc.get("Differences"))
    table = _simple_encoding(base_name or "WinAnsiEncoding")
    if isinstance(diffs, list):
        code = 0
        for item in diffs:
            item = doc.resolve(item)
            if isinstance(item, (int, float)):
                code = int(item)
            elif isinstance(item, (PdfName, str)):
                ch = glyph_char(str(item))
                if 0 <= code < 256 and ch is not None:
                    table[code] = ch
                code += 1
    info["enc"] = table
    first = doc.resolve(fo.get("FirstChar"))
    widths = doc.resolve(fo.get("Widths"))
    if isinstance(first, int) and isinstance(widths, list):
        for k, w in enumerate(widths):
            try:
                info["widths"][first + k] = float(doc.resolve(w))
            except Exception:
                pass
    fd = doc.resolve(fo.get("FontDescriptor"))
    if isinstance(fd, dict):
        mw = doc.resolve(fd.get("MissingWidth"))
        if isinstance(mw, (int, float)) and mw > 0:
            info["dw"] = float(mw)
    return info


def _width_of(font, code):
    w = font["widths"].get(code)
    if w is not None:
        return w
    for a, b, ww in font["wranges"]:
        if a <= code <= b:
            return ww
    return font["dw"]


def _decode_text(raw, font):
    cmap = font["cmap"]
    enc = font["enc"]
    texts = []
    widths = []
    if font["cid"]:
        clen = font["code_len"] or 2
        for i in range(0, len(raw) - clen + 1, clen):
            code = 0
            for b in raw[i:i + clen]:
                code = (code << 8) | b
            txt = cmap.get(code)
            if txt is None:
                if 32 <= code < 0xFFFD and not (0xD800 <= code <= 0xDFFF):
                    txt = chr(code)
                else:
                    txt = ""
            texts.append(txt)
            widths.append(_width_of(font, code))
    else:
        for b in raw:
            txt = cmap.get(b)
            if txt is None:
                txt = enc[b] if enc is not None else chr(b)
            texts.append(txt)
            widths.append(_width_of(font, b))
    return texts, widths


_DEFAULT_FONT = {"cid": False, "code_len": 1, "cmap": {}, "enc": _simple_encoding("WinAnsiEncoding"), "widths": {}, "wranges": [], "dw": 500.0}


def _content_tokens(data):
    i = 0
    n = len(data)
    while i < n:
        c = data[i]
        if c in _WS:
            i += 1
            continue
        if c == 37:
            j = data.find(b"\n", i)
            i = n if j < 0 else j + 1
            continue
        if c == 40:
            s, i = _read_literal(data, i, n)
            yield ("str", s)
            continue
        if c == 60:
            if data[i:i + 2] == b"<<":
                i += 2
                depth = 1
                while i < n and depth:
                    if data[i:i + 2] == b"<<":
                        depth += 1
                        i += 2
                    elif data[i:i + 2] == b">>":
                        depth -= 1
                        i += 2
                    else:
                        i += 1
                continue
            s, i = _read_hex(data, i, n)
            yield ("str", s)
            continue
        if c == 91:
            i += 1
            yield ("[", None)
            continue
        if c == 93:
            i += 1
            yield ("]", None)
            continue
        if c == 47:
            nm, i = _read_name(data, i, n)
            yield ("name", str(nm))
            continue
        m = _NUM.match(data, i)
        if m:
            s = m.group(0)
            i = m.end()
            try:
                yield ("num", float(s) if b"." in s else int(s))
            except ValueError:
                pass
            continue
        j = i
        while j < n and data[j] not in _WS and data[j] not in _DELIM:
            j += 1
        if j == i:
            i += 1
            continue
        op = data[i:j].decode("latin-1")
        i = j
        if op in ("true", "false", "null"):
            continue
        yield ("op", op)


def _page_fonts(res, doc):
    fonts = {}
    r = doc.resolve(res)
    if not isinstance(r, dict):
        return fonts
    f = doc.resolve(r.get("Font"))
    if not isinstance(f, dict):
        return fonts
    for name, ref in f.items():
        try:
            fonts[str(name)] = _build_font(ref, doc)
        except Exception:
            continue
    return fonts


def _page_text(content, fonts, doc, resources=None, depth=0):
    chunks = []
    stack = []
    arr = None
    tm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    tlm = list(tm)
    font = None
    fsize = 12.0
    tc = 0.0
    tw = 0.0
    tz = 1.0
    tl = 0.0
    xobjects = {}
    if isinstance(resources, dict):
        xo = doc.resolve(resources.get("XObject"))
        if isinstance(xo, dict):
            xobjects = xo

    def move_line(tx, ty):
        nonlocal tm, tlm
        tlm = [tlm[0], tlm[1], tlm[2], tlm[3],
               tlm[4] + tx * tlm[0] + ty * tlm[2],
               tlm[5] + tx * tlm[1] + ty * tlm[3]]
        tm = list(tlm)

    def show(raw):
        nonlocal tm
        f = font if font is not None else _DEFAULT_FONT
        try:
            parts, widths = _decode_text(raw, f)
        except Exception:
            return
        adv = 0.0
        clean = []
        for part, w in zip(parts, widths):
            if part:
                clean.append(part)
            adv += (w / 1000.0 * fsize + tc) * tz
            if part.isspace():
                adv += tw * tz
        text = "".join(clean)
        if text.strip():
            chunks.append((tm[5], tm[4], max(0.1, abs(fsize)), text, tm[4] + adv * tm[0]))
        tm = [tm[0], tm[1], tm[2], tm[3], tm[4] + adv * tm[0], tm[5] + adv * tm[1]]

    for kind, val in _content_tokens(content):
        if kind == "[":
            arr = []
            continue
        if kind == "]":
            stack.append(arr if arr is not None else [])
            arr = None
            continue
        if arr is not None:
            arr.append(val)
            continue
        if kind in ("str", "name", "num"):
            stack.append(val)
            continue
        op = val
        try:
            if op == "BT":
                tm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
                tlm = list(tm)
            elif op == "Tf" and len(stack) >= 2 and isinstance(stack[-2], str):
                font = fonts.get(stack[-2]) or fonts.get(stack[-2].lstrip("/"))
                fsize = float(stack[-1])
            elif op == "Tm" and len(stack) >= 6:
                vals = [float(x) for x in stack[-6:]]
                tm = vals
                tlm = list(vals)
            elif op == "Td" and len(stack) >= 2:
                move_line(float(stack[-2]), float(stack[-1]))
            elif op == "TD" and len(stack) >= 2:
                tx, ty = float(stack[-2]), float(stack[-1])
                tl = -ty
                move_line(tx, ty)
            elif op == "T*":
                move_line(0.0, -tl if tl else -fsize * 1.2)
            elif op == "TL" and stack:
                tl = float(stack[-1])
            elif op == "Tc" and stack:
                tc = float(stack[-1])
            elif op == "Tw" and stack:
                tw = float(stack[-1])
            elif op == "Tz" and stack:
                tz = float(stack[-1]) / 100.0
            elif op == "Tj" and stack and isinstance(stack[-1], bytes):
                show(stack[-1])
            elif op == "'" and stack and isinstance(stack[-1], bytes):
                move_line(0.0, -tl if tl else -fsize * 1.2)
                show(stack[-1])
            elif op == '"' and len(stack) >= 3 and isinstance(stack[-1], bytes):
                tw = float(stack[-3])
                tc = float(stack[-2])
                move_line(0.0, -tl if tl else -fsize * 1.2)
                show(stack[-1])
            elif op == "TJ" and stack and isinstance(stack[-1], list):
                for item in stack[-1]:
                    if isinstance(item, bytes):
                        show(item)
                    elif isinstance(item, (int, float)):
                        dx = (-item / 1000.0) * fsize * tz
                        tm = [tm[0], tm[1], tm[2], tm[3], tm[4] + dx * tm[0], tm[5] + dx * tm[1]]
            elif op == "Do" and depth < 3 and stack and isinstance(stack[-1], str):
                ref = xobjects.get(stack[-1])
                st = doc.resolve(ref) if ref is not None else None
                if isinstance(st, Stream) and _name(st.dict.get("Subtype")) == "Form":
                    sub = doc.decode(st)
                    if sub:
                        subres = doc.resolve(st.dict.get("Resources"))
                        f2 = dict(fonts)
                        for k, v in _page_fonts(subres, doc).items():
                            f2.setdefault(k, v)
                        chunks.extend(_page_text(sub, f2, doc, subres if isinstance(subres, dict) else None, depth + 1))
        except Exception:
            pass
        stack = []
    return chunks


_LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st"}


def _clean_chunk_text(text):
    text = text.replace("\x00", " ")
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = text.replace("\u00ad", "-")
    for k, v in _LIGATURES.items():
        if k in text:
            text = text.replace(k, v)
    return re.sub(r"[ \t]+", " ", text)


def _assemble_page(chunks):
    lines = []
    for y, x, size, text, xend in chunks:
        text = _clean_chunk_text(text)
        if not text.strip():
            continue
        if lines:
            L = lines[-1]
            tol = max(1.2, 0.32 * max(size, L["size"]))
            if abs(y - L["y"]) <= tol and x >= L["x"] - 0.4 * size:
                gap = x - L["end"]
                cur = L["text"]
                if gap > max(0.16 * size, 0.4) and cur and not cur.endswith(" ") and not text.startswith((" ", ",", ".", ";", ":", "!", "?", ")", "]", "%", "\u00b0", "\u2032", "\u2033")):
                    cur = cur + " "
                L["text"] = cur + text
                if xend > L["end"]:
                    L["end"] = xend
                continue
        lines.append({"y": y, "x": x, "size": size, "text": text, "end": xend})
    out = []
    for L in lines:
        t = re.sub(r" {2,}", " ", L["text"]).strip()
        if t:
            L["text"] = t
            out.append(L)
    return out


def _strip_repeated_lines(page_lines):
    npages = len(page_lines)
    if npages < 3:
        return page_lines

    def sig(t):
        return re.sub(r"\d+", "#", re.sub(r"\s+", " ", t).strip().lower())[:80]

    count = {}
    for lines in page_lines:
        seen = set()
        for L in lines[:2] + lines[-2:]:
            s = sig(L["text"])
            if len(s) >= 4 and s not in seen:
                seen.add(s)
                count[s] = count.get(s, 0) + 1
    thresh = max(3, int(npages * 0.6 + 0.5))
    drop = set(s for s, c in count.items() if c >= thresh)
    if not drop:
        return page_lines
    cleaned = []
    for lines in page_lines:
        edge = set(id(L) for L in lines[:2] + lines[-2:])
        cleaned.append([L for L in lines if not (id(L) in edge and sig(L["text"]) in drop)])
    return cleaned


def _lines_to_paragraphs(lines):
    if not lines:
        return []
    left = min(L["x"] for L in lines)
    sizes = sorted(L["size"] for L in lines)
    body = sizes[len(sizes) // 2] if sizes else 12.0
    gaps = []
    for i in range(1, len(lines)):
        d = lines[i - 1]["y"] - lines[i]["y"]
        if 0 < d <= body * 4:
            gaps.append(d)
    gaps.sort()
    base = gaps[len(gaps) // 2] if gaps else body * 1.2
    if base <= 0:
        base = body * 1.2
    paras = []
    cur = ""
    prev = None
    for L in lines:
        t = L["text"]
        if prev is None:
            cur = t
        else:
            d = prev["y"] - L["y"]
            newsize = max(L["size"], prev["size"])
            gap_big = d > max(base * 1.45, newsize * 1.55)
            indented = (L["x"] > left + max(0.7 * L["size"], 6.0)) and cur.rstrip().endswith((".", "!", "?", "\u3002", "\uff01", "\uff1f", ":"))
            heading = newsize > body * 1.25 and abs(L["size"] - prev["size"]) > body * 0.15
            if gap_big or indented or heading or d < -newsize:
                if cur.strip():
                    paras.append(cur.strip())
                cur = t
            else:
                p = cur.rstrip()
                frag = p.rsplit(" ", 1)[-1]
                if p.endswith("-") and len(p) >= 2 and p[-2].isalpha() and "-" not in frag[:-1]:
                    nxt = t.lstrip()
                    if nxt[:1].islower() or nxt[:1].isdigit():
                        cur = p[:-1] + nxt
                    else:
                        cur = p + nxt
                elif p.endswith(("\u2014", "\u2013", "/")) or t.startswith((",", ".", ";", ":", "!", "?", ")", "%")):
                    cur = p + t.lstrip()
                else:
                    cur = p + " " + t.lstrip()
        prev = L
    if cur.strip():
        paras.append(cur.strip())
    out = []
    for p in paras:
        p = re.sub(r"\s+", " ", p).strip()
        if p:
            out.append(p)
    return out


def _page_content(page, doc):
    c = doc.resolve(page.get("Contents"))
    parts = []
    if isinstance(c, Stream):
        raw = doc.decode(c)
        if raw:
            parts.append(raw)
    elif isinstance(c, list):
        for item in c:
            st = doc.resolve(item)
            if isinstance(st, Stream):
                raw = doc.decode(st)
                if raw:
                    parts.append(raw)
    if not parts:
        return None
    return b"\n".join(parts)


def extract_pages_text(data):
    """Return form-feed separated per-page text reconstructed from a PDF byte string."""
    try:
        doc = PDFDoc(data)
        pages = doc.pages()
        if not pages:
            return ""
        page_lines = []
        for page, res in pages[:MAX_PAGES]:
            try:
                content = _page_content(page, doc)
                if content is None:
                    page_lines.append([])
                    continue
                r = doc.resolve(res)
                fonts = _page_fonts(r, doc)
                chunks = _page_text(content, fonts, doc, r if isinstance(r, dict) else None)
                page_lines.append(_assemble_page(chunks))
            except Exception:
                page_lines.append([])
        page_lines = _strip_repeated_lines(page_lines)
        out_pages = []
        for lines in page_lines:
            out_pages.append("\n\n".join(_lines_to_paragraphs(lines)))
        return "\f".join(out_pages)
    except Exception:
        return ""
