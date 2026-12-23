'''Pure-standard-library PDF reader: objects, streams, pages, fonts (part 1).'''
from __future__ import annotations
import re
import zlib
import base64
import rpp_io
from rpp_io import RppError

WS = bytes([0, 9, 10, 12, 13, 32])
OBJ_RE = re.compile(rb'([0-9]+)[ \t\r\n]+([0-9]+)[ \t\r\n]+obj(?![A-Za-z])')
NUM_RE = re.compile(rb'[+-]?(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)')
KEYWORD_RE = re.compile(b'[^]' + WS + b'()<>{}/%]+')

class PdfName(str):
    pass

class PdfOp(str):
    pass

class PdfString(bytes):
    pass

class PdfRef(tuple):
    def __new__(cls, num, gen=0):
        return tuple.__new__(cls, (int(num), int(gen)))

GLYPH_MAP = {
    'space': ' ', 'exclam': '!', 'quotedbl': chr(34), 'numbersign': '#', 'dollar': '$', 'percent': '%',
    'ampersand': '&', 'quoteright': chr(0x2019), 'quotesingle': chr(39), 'parenleft': '(',
    'parenright': ')', 'asterisk': '*', 'plus': '+', 'comma': ',', 'hyphen': '-', 'minus': chr(0x2212),
    'period': '.', 'slash': '/', 'zero': '0', 'one': '1', 'two': '2', 'three': '3', 'four': '4',
    'five': '5', 'six': '6', 'seven': '7', 'eight': '8', 'nine': '9', 'colon': ':', 'semicolon': ';',
    'less': '<', 'equal': '=', 'greater': '>', 'question': '?', 'at': '@', 'bracketleft': '[',
    'backslash': chr(92), 'bracketright': ']', 'asciicircum': '^', 'underscore': '_',
    'quoteleft': chr(0x2018), 'braceleft': '{', 'bar': '|', 'braceright': '}', 'asciitilde': '~',
    'endash': chr(0x2013), 'emdash': chr(0x2014), 'bullet': chr(0x2022), 'periodcentered': chr(0xb7),
    'ellipsis': chr(0x2026), 'dagger': chr(0x2020), 'daggerdbl': chr(0x2021), 'section': chr(0xa7),
    'paragraph': chr(0xb6), 'degree': chr(0xb0), 'plusminus': chr(0xb1), 'multiply': chr(0xd7),
    'divide': chr(0xf7), 'mu': chr(0x3bc), 'alpha': chr(0x3b1), 'beta': chr(0x3b2), 'gamma': chr(0x3b3),
    'delta': chr(0x3b4), 'pi': chr(0x3c0), 'sigma': chr(0x3c3), 'omega': chr(0x3c9), 'Alpha': chr(0x391),
    'Beta': chr(0x392), 'Delta': chr(0x394), 'Sigma': chr(0x3a3), 'Omega': chr(0x3a9), 'fi': 'fi',
    'fl': 'fl', 'ff': 'ff', 'ffi': 'ffi', 'ffl': 'ffl', 'nbspace': ' ', 'Euro': chr(0x20ac),
    'copyright': chr(0xa9), 'registered': chr(0xae), 'trademark': chr(0x2122),
    'quotedblleft': chr(0x201c), 'quotedblright': chr(0x201d),
    'quotesinglbase': chr(0x201a), 'quotedblbase': chr(0x201e), 'guillemotleft': chr(0xab),
    'guillemotright': chr(0xbb), 'guilsinglleft': chr(0x2039), 'guilsinglright': chr(0x203a),
    'exclamdown': chr(0xa1), 'questiondown': chr(0xbf), 'cent': chr(0xa2), 'sterling': chr(0xa3),
    'yen': chr(0xa5), 'fraction': chr(0x2044), 'onehalf': chr(0xbd), 'onequarter': chr(0xbc),
    'threequarters': chr(0xbe), 'florin': chr(0x192), 'circumflex': chr(0x2c6), 'tilde': chr(0x2dc),
    'macron': chr(0xaf), 'breve': chr(0x2d8), 'dotaccent': chr(0x2d9), 'dieresis': chr(0xa8),
    'ring': chr(0x2da), 'cedilla': chr(0xb8), 'hungarumlaut': chr(0x2dd), 'ogonek': chr(0x2db),
    'caron': chr(0x2c7), 'perthousand': chr(0x2030), 'minute': chr(0x2032), 'second': chr(0x2033),
    'dotlessi': chr(0x131), 'germandbls': chr(0xdf), 'AE': chr(0xc6), 'ae': chr(0xe6), 'OE': chr(0x152),
    'oe': chr(0x153), 'Oslash': chr(0xd8), 'oslash': chr(0xf8), 'Lslash': chr(0x141), 'lslash': chr(0x142),
    'ordfeminine': chr(0xaa), 'ordmasculine': chr(0xba), 'logicalnot': chr(0xac), 'brokenbar': chr(0xa6),
    'currency': chr(0xa4), 'twosuperior': chr(0xb2), 'threesuperior': chr(0xb3), 'onesuperior': chr(0xb9),
    'sfthyphen': '-',
    'aacute': chr(0xe1), 'agrave': chr(0xe0), 'acircumflex': chr(0xe2), 'adieresis': chr(0xe4),
    'atilde': chr(0xe3), 'aring': chr(0xe5), 'ccedilla': chr(0xe7), 'eacute': chr(0xe9), 'egrave': chr(0xe8),
    'ecircumflex': chr(0xea), 'edieresis': chr(0xeb), 'iacute': chr(0xed), 'igrave': chr(0xec),
    'icircumflex': chr(0xee), 'idieresis': chr(0xef), 'ntilde': chr(0xf1), 'oacute': chr(0xf3),
    'ograve': chr(0xf2), 'ocircumflex': chr(0xf4), 'odieresis': chr(0xf6), 'otilde': chr(0xf5),
    'uacute': chr(0xfa), 'ugrave': chr(0xf9), 'ucircumflex': chr(0xfb), 'udieresis': chr(0xfc),
    'yacute': chr(0xfd), 'ydieresis': chr(0xff), 'Aacute': chr(0xc1), 'Agrave': chr(0xc0),
    'Acircumflex': chr(0xc2), 'Adieresis': chr(0xc4), 'Atilde': chr(0xc3), 'Aring': chr(0xc5),
    'Ccedilla': chr(0xc7), 'Eacute': chr(0xc9), 'Egrave': chr(0xc8), 'Ecircumflex': chr(0xca),
    'Edieresis': chr(0xcb), 'Iacute': chr(0xcd), 'Ntilde': chr(0xd1), 'Oacute': chr(0xd3),
    'Odieresis': chr(0xd6), 'Otilde': chr(0xd5), 'Uacute': chr(0xda), 'Udieresis': chr(0xdc),
    'arrowright': chr(0x2192), 'arrowleft': chr(0x2190), 'arrowup': chr(0x2191), 'arrowdown': chr(0x2193),
    'lessequal': chr(0x2264), 'greaterequal': chr(0x2265), 'notequal': chr(0x2260),
    'approxequal': chr(0x2248), 'infinity': chr(0x221e), 'proportional': chr(0x221d),
    'element': chr(0x2208), 'summation': chr(0x2211), 'product': chr(0x220f), 'integral': chr(0x222b),
    'radical': chr(0x221a), 'partialdiff': chr(0x2202), 'nabla': chr(0x2207), 'therefore': chr(0x2234),
    'epsilon': chr(0x3b5), 'zeta': chr(0x3b6), 'eta': chr(0x3b7), 'theta': chr(0x3b8), 'iota': chr(0x3b9),
    'kappa': chr(0x3ba), 'lambda': chr(0x3bb), 'nu': chr(0x3bd), 'xi': chr(0x3be), 'rho': chr(0x3c1),
    'tau': chr(0x3c4), 'upsilon': chr(0x3c5), 'phi': chr(0x3c6), 'chi': chr(0x3c7), 'psi': chr(0x3c8),
    'Gamma': chr(0x393), 'Theta': chr(0x398), 'Lambda': chr(0x39b), 'Xi': chr(0x39e), 'Pi': chr(0x3a0),
    'Upsilon': chr(0x3a5), 'Phi': chr(0x3a6), 'Psi': chr(0x3a8), 'phi1': chr(0x3d5), 'theta1': chr(0x3d1),
    'sigma1': chr(0x3c2), 'omega1': chr(0x3d6), 'epsilon1': chr(0x3f5), 'Upsilon1': chr(0x3d2),
}

_GREEK_LO = [0x3b1, 0x3b2, 0x3c7, 0x3b4, 0x3b5, 0x3c6, 0x3b3, 0x3b7, 0x3b9, 0x3d5, 0x3ba, 0x3bb,
             0x3bc, 0x3bd, 0x3bf, 0x3c0, 0x3b8, 0x3c1, 0x3c3, 0x3c4, 0x3c5, 0x3d6, 0x3c9, 0x3be, 0x3c8, 0x3b6]
_GREEK_UP = [0x391, 0x392, 0x3a7, 0x394, 0x395, 0x3a6, 0x393, 0x397, 0x399, 0x3d1, 0x39a, 0x39b,
             0x39c, 0x39d, 0x39f, 0x3a0, 0x398, 0x3a1, 0x3a3, 0x3a4, 0x3a5, 0x3d2, 0x3a9, 0x39e, 0x3a8, 0x396]
SYMBOL_MAP = dict([(0x61 + i, chr(c)) for i, c in enumerate(_GREEK_LO)] +
                  [(0x41 + i, chr(c)) for i, c in enumerate(_GREEK_UP)] +
                  [(0x30, chr(0x2208)), (0xb1, chr(0xb1)), (0xb4, chr(0xd7)), (0xb8, chr(0xf7)),
                   (0xa3, chr(0x2264)), (0xb3, chr(0x2265)), (0x2d, chr(0x2212))])


def glyph_unicode(name):
    '''Map a PDF glyph name (Differences array) to unicode text; None when unrecognized.'''
    if not isinstance(name, str) or not name:
        return None
    if name in GLYPH_MAP:
        return GLYPH_MAP[name]
    n = name.split('.', 1)[0]
    if n in GLYPH_MAP:
        return GLYPH_MAP[n]
    if len(n) == 1:
        return n
    m = re.fullmatch(r'uni([0-9A-Fa-f]{4,6})', n) or re.fullmatch(r'u([0-9A-Fa-f]{4,6})', n)
    if m:
        cp = int(m.group(1), 16)
        if 0 < cp <= 0x10ffff and not (0xd800 <= cp <= 0xdfff):
            return chr(cp)
    return None

class Parser:
    '''Recursive-descent parser for PDF object syntax and content-stream operands.'''
    def __init__(self, data, pos=0):
        self.d = data
        self.p = pos

    def skip_ws(self):
        d = self.d
        n = len(d)
        while self.p < n:
            c = d[self.p]
            if c in WS:
                self.p += 1
            elif c == 0x25:
                while self.p < n and d[self.p] not in (10, 13):
                    self.p += 1
            else:
                break

    def parse(self):
        self.skip_ws()
        if self.p >= len(self.d):
            return None
        c = self.d[self.p]
        if c == 0x2f:
            return self.parse_name()
        if c == 0x28:
            return self.parse_lit_string()
        if c == 0x3c:
            if self.d[self.p:self.p + 2] == b'<<':
                return self.parse_dict()
            return self.parse_hex()
        if c == 0x5b:
            return self.parse_array()
        if c in b'+-.0123456789':
            return self.parse_number_or_ref()
        return self.parse_keyword()

    def parse_name(self):
        self.p += 1
        out = bytearray()
        d = self.d
        n = len(d)
        stops = WS + b'()<>[]{}/%'
        while self.p < n:
            ch = d[self.p]
            if ch in stops:
                break
            if ch == 0x23 and self.p + 2 < n:
                try:
                    out.append(int(d[self.p + 1:self.p + 3], 16))
                    self.p += 3
                    continue
                except ValueError:
                    pass
            out.append(ch)
            self.p += 1
        return PdfName(out.decode('latin-1'))

    def parse_lit_string(self):
        self.p += 1
        out = bytearray()
        depth = 1
        d = self.d
        n = len(d)
        mp = {110: 10, 114: 13, 116: 9, 98: 8, 102: 12, 40: 40, 41: 41, 92: 92}
        while self.p < n:
            ch = d[self.p]
            self.p += 1
            if ch == 0x5c:
                if self.p >= n:
                    break
                e = d[self.p]
                self.p += 1
                if e in mp:
                    out.append(mp[e])
                elif 48 <= e <= 55:
                    oc = e - 48
                    cnt = 1
                    while cnt < 3 and self.p < n and 48 <= d[self.p] <= 55:
                        oc = oc * 8 + d[self.p] - 48
                        self.p += 1
                        cnt += 1
                    out.append(oc & 255)
                elif e in (10, 13):
                    if e == 13 and self.p < n and d[self.p] == 10:
                        self.p += 1
                else:
                    out.append(e)
            elif ch == 0x28:
                depth += 1
                out.append(ch)
            elif ch == 0x29:
                depth -= 1
                if depth == 0:
                    break
                out.append(ch)
            else:
                out.append(ch)
        return PdfString(bytes(out))

    def parse_hex(self):
        self.p += 1
        d = self.d
        n = len(d)
        digits = []
        while self.p < n and d[self.p] != 0x3e:
            c = d[self.p]
            self.p += 1
            if c in b'0123456789abcdefABCDEF':
                digits.append(chr(c))
        if self.p < n:
            self.p += 1
        if len(digits) % 2:
            digits.append('0')
        try:
            return PdfString(bytes.fromhex(''.join(digits)))
        except ValueError:
            return PdfString(b'')

    def parse_array(self):
        self.p += 1
        arr = []
        while True:
            self.skip_ws()
            if self.p >= len(self.d):
                break
            if self.d[self.p] == 0x5d:
                self.p += 1
                break
            before = self.p
            v = self.parse()
            if v is None and self.p == before:
                self.p += 1
                continue
            arr.append(v)
        return arr

    def parse_dict(self):
        self.p += 2
        dct = {}
        while True:
            self.skip_ws()
            if self.p >= len(self.d):
                break
            if self.d[self.p:self.p + 2] == b'>>':
                self.p += 2
                break
            k = self.parse()
            if not isinstance(k, PdfName):
                if k is None and self.p >= len(self.d):
                    break
                continue
            dct[str(k)] = self.parse()
        return dct

    def parse_number_or_ref(self):
        m = NUM_RE.match(self.d, self.p)
        if not m:
            self.p += 1
            return 0
        tok = m.group(0)
        self.p = m.end()
        if b'.' in tok:
            return float(tok)
        num = int(tok)
        m2 = re.match(rb'[ \t\r\n]+([0-9]+)[ \t\r\n]+R(?![A-Za-z0-9])', self.d[self.p:self.p + 24])
        if m2:
            self.p += m2.end()
            return PdfRef(num, int(m2.group(1)))
        return num

    def parse_keyword(self):
        m = KEYWORD_RE.match(self.d, self.p)
        if not m:
            self.p += 1
            return None
        self.p = m.end()
        tok = m.group(0).decode('latin-1')
        if tok == 'true':
            return True
        if tok == 'false':
            return False
        if tok == 'null':
            return None
        return PdfOp(tok)

def decode_stream(dct, raw, resolve=None):
    filters = dct.get('Filter')
    if resolve is not None:
        filters = resolve(filters)
    if filters is None:
        return raw
    if not isinstance(filters, list):
        filters = [filters]
    data = raw
    for f in filters:
        if resolve is not None:
            f = resolve(f)
        name = str(f) if f is not None else ''
        if name in ('FlateDecode', 'Fl'):
            try:
                data = zlib.decompress(data)
            except zlib.error:
                try:
                    data = zlib.decompress(data, -15)
                except zlib.error as e:
                    raise RppError('cannot inflate stream: ' + str(e))
        elif name in ('ASCIIHexDecode', 'AHx'):
            h = re.sub(rb'[^0-9A-Fa-f]', b'', data.split(b'>')[0])
            if len(h) % 2:
                h += b'0'
            data = bytes.fromhex(h.decode('ascii'))
        elif name in ('ASCII85Decode', 'A85'):
            s = data.strip()
            if s.startswith(b'<~'):
                s = s[2:]
            s = s.split(b'~>')[0]
            try:
                data = base64.a85decode(re.sub(rb'[ \t\r\n]+', b'', s))
            except Exception as e:
                raise RppError('bad ASCII85 stream: ' + str(e))
        else:
            raise RppError('unsupported stream filter: ' + name)
    return data

def parse_tounicode(raw):
    '''Parse a ToUnicode CMap (bfchar + bfrange) into code -> str.'''
    text = raw.decode('latin-1')
    mp = {}
    def hexval(h):
        h = h.strip()
        if len(h) % 2:
            h = '0' + h
        try:
            b = bytes.fromhex(h)
        except ValueError:
            return ''
        try:
            return b.decode('utf-16-be') if len(b) >= 2 else b.decode('latin-1')
        except Exception:
            return ''
    for m in re.finditer('beginbfchar(.*?)endbfchar', text, re.S):
        for a, b in re.findall('<([0-9A-Fa-f]+)>[ \t\r\n]*<([0-9A-Fa-f]+)>', m.group(1)):
            v = hexval(b)
            if v:
                mp[int(a, 16)] = v
    for m in re.finditer('beginbfrange(.*?)endbfrange', text, re.S):
        for lo, hi, rest in re.findall('<([0-9A-Fa-f]+)>[ \t\r\n]*<([0-9A-Fa-f]+)>[ \t\r\n]*(\[[^\]]*\]|<[0-9A-Fa-f]+>)', m.group(1)):
            lo_i = int(lo, 16)
            hi_i = int(hi, 16)
            if rest.startswith('['):
                for i, v in enumerate(re.findall('<([0-9A-Fa-f]+)>', rest)):
                    if lo_i + i <= hi_i:
                        hv = hexval(v)
                        if hv:
                            mp[lo_i + i] = hv
            else:
                start = hexval(rest[1:-1])
                if not start:
                    continue
                base = ord(start[-1])
                for i in range(0, min(hi_i - lo_i + 1, 65535)):
                    mp[lo_i + i] = start[:-1] + chr(base + i)
    mp = {k: v for k, v in mp.items() if v}
    return mp

class NativePdf:
    '''Object scanner + page tree + font loader for pure-stdlib extraction.'''
    def __init__(self, data):
        if b'%PDF-' not in data[:1024]:
            raise RppError('not a PDF: missing %PDF- header')
        m = re.search(rb'%PDF-([0-9]\.[0-9])', data[:1024])
        self.version = m.group(1).decode('ascii') if m else '?'
        self.data = data
        self.objects = {}
        self.warnings = []
        self.encrypted = False
        self.pages = []
        self._scan_objects()
        self._expand_object_streams()
        self._check_encrypt()
        if not self.encrypted:
            self._load_pages()

    def _scan_objects(self):
        data = self.data
        for m in OBJ_RE.finditer(data):
            num = int(m.group(1))
            p = Parser(data, m.end())
            try:
                val = p.parse()
            except Exception as e:
                self.warnings.append('object %d unparsable: %s' % (num, e))
                continue
            p.skip_ws()
            pos = p.p
            if isinstance(val, dict) and data[pos:pos + 6] == b'stream':
                try:
                    raw, _end = self._read_stream(pos, val)
                except Exception as e:
                    self.warnings.append('object %d stream unreadable: %s' % (num, e))
                    continue
                self.objects[num] = ('stream', val, raw)
            else:
                self.objects[num] = val

    def _read_stream(self, start, dct):
        data = self.data
        p = Parser(data, start)
        p.skip_ws()
        pos = p.p
        if data[pos:pos + 6] != b'stream':
            return None, pos
        pos += 6
        if data[pos:pos + 2] == b'\r\n':
            pos += 2
        elif data[pos:pos + 1] in (b'\n', b'\r'):
            pos += 1
        s0 = pos
        ln = dct.get('Length')
        if isinstance(ln, int) and 0 <= ln <= len(data) - s0:
            raw = data[s0:s0 + ln]
            ep = data.find(b'endstream', s0 + ln)
            return raw, (ep + 9 if ep != -1 else s0 + ln)
        ep = data.find(b'endstream', s0)
        if ep == -1:
            return data[s0:], len(data)
        raw = data[s0:ep]
        if raw.endswith(b'\r\n'):
            raw = raw[:-2]
        elif raw.endswith(b'\n') or raw.endswith(b'\r'):
            raw = raw[:-1]
        return raw, ep + 9

    def resolve(self, v, depth=0):
        while isinstance(v, PdfRef) and depth < 32:
            v = self.objects.get(v[0])
            depth += 1
        return v

    def _name(self, v):
        v = self.resolve(v)
        return str(v) if isinstance(v, str) else None

    def stream_data(self, v):
        v = self.resolve(v)
        if isinstance(v, tuple) and len(v) == 3 and v[0] == 'stream':
            return decode_stream(v[1], v[2], self.resolve)
        return None

    def _expand_object_streams(self):
        for num, val in sorted(self.objects.items()):
            if isinstance(val, tuple) and len(val) == 3 and val[0] == 'stream':
                dct = val[1]
                if self._name(dct.get('Type')) != 'ObjStm':
                    continue
                try:
                    raw = decode_stream(dct, val[2], self.resolve)
                    n = int(self.resolve(dct.get('N', 0)) or 0)
                    first = int(self.resolve(dct.get('First', 0)) or 0)
                    header = raw[:first].split()
                    pairs = [(int(header[i]), int(header[i + 1])) for i in range(0, min(len(header) - 1, 2 * n), 2)]
                    for onum, off in pairs:
                        if onum in self.objects:
                            continue
                        self.objects[onum] = Parser(raw, first + off).parse()
                except Exception as e:
                    self.warnings.append('object stream %d unreadable: %s' % (num, e))

    def _check_encrypt(self):
        m = re.search(rb'trailer[ \t\r\n]*<<(.{0,800}?)>>', self.data, re.S)
        if m and b'/Encrypt' in m.group(1):
            self.encrypted = True
        elif re.search(rb'/Encrypt[ \t\r\n]+([0-9]+[ \t\r\n]+[0-9]+[ \t\r\n]+R|<<)', self.data):
            self.encrypted = True

    def _load_pages(self):
        catalog = None
        for num, val in sorted(self.objects.items()):
            if isinstance(val, dict) and self._name(val.get('Type')) == 'Catalog':
                catalog = val
                break
        if catalog is None:
            for num, val in sorted(self.objects.items()):
                if isinstance(val, dict) and self._name(val.get('Type')) == 'Pages':
                    self._walk(val, {}, set())
                    break
        else:
            self._walk(catalog.get('Pages'), {}, set())
        if not self.pages and not self.encrypted:
            raise RppError('no pages found in PDF page tree')

    def _walk(self, node, inh, seen):
        node = self.resolve(node)
        if not isinstance(node, dict):
            return
        key = id(node)
        if key in seen or len(self.pages) > 5000:
            return
        seen.add(key)
        cur = dict(inh)
        for k in ('MediaBox', 'CropBox', 'Resources', 'Rotate'):
            if k in node:
                cur[k] = self.resolve(node[k])
        typ = self._name(node.get('Type'))
        if typ == 'Pages' or 'Kids' in node:
            kids = self.resolve(node.get('Kids')) or []
            if isinstance(kids, list):
                for kid in kids:
                    self._walk(kid, cur, seen)
        elif typ == 'Page':
            self.pages.append((node, cur))

    def page_box(self, node, inh):
        box = inh.get('MediaBox') or self.resolve(node.get('MediaBox'))
        if not isinstance(box, list) or len(box) < 4:
            return [0.0, 0.0, 612.0, 792.0]
        try:
            vals = [float(self.resolve(x)) for x in box[:4]]
        except Exception:
            return [0.0, 0.0, 612.0, 792.0]
        x0, y0, x1, y1 = vals
        if x1 - x0 < 2 or y1 - y0 < 2:
            return [0.0, 0.0, 612.0, 792.0]
        return [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]

    def page_content(self, node):
        c = self.resolve(node.get('Contents'))
        streams = []
        if isinstance(c, tuple) and len(c) == 3 and c[0] == 'stream':
            streams.append(c)
        elif isinstance(c, list):
            for item in c:
                it = self.resolve(item)
                if isinstance(it, tuple) and len(it) == 3 and it[0] == 'stream':
                    streams.append(it)
        out = []
        for ch in streams:
            try:
                out.append(decode_stream(ch[1], ch[2], self.resolve))
            except RppError as e:
                self.warnings.append('content stream skipped: ' + str(e))
        return b'\n'.join(out)

    def page_fonts(self, resources):
        res = self.resolve(resources)
        fonts = {}
        image_count = 0
        if not isinstance(res, dict):
            return fonts, image_count
        fres = self.resolve(res.get('Font'))
        if isinstance(fres, dict):
            for name, ref in fres.items():
                try:
                    fd = self._load_font(ref)
                    if fd:
                        fonts[str(name)] = fd
                except Exception as e:
                    self.warnings.append('font %s unreadable: %s' % (name, e))
        xobjs = self.resolve(res.get('XObject'))
        if isinstance(xobjs, dict):
            for _, ref in xobjs.items():
                xo = self.resolve(ref)
                if isinstance(xo, tuple) and len(xo) == 3 and self._name(xo[1].get('Subtype')) == 'Image':
                    image_count += 1
        return fonts, image_count

    def page_xobjects(self, resources, depth=0, seen=None):
        '''Collect Form XObjects (with decoded streams, fonts and nested forms) for text interpretation.'''
        out = {}
        if depth > 3:
            return out
        seen = set(seen or ())
        res = self.resolve(resources)
        if not isinstance(res, dict):
            return out
        xobjs = self.resolve(res.get('XObject'))
        if not isinstance(xobjs, dict):
            return out
        for name, ref in xobjs.items():
            key = ref[0] if isinstance(ref, PdfRef) else id(ref)
            if key in seen:
                continue
            xo = self.resolve(ref)
            if not (isinstance(xo, tuple) and len(xo) == 3 and xo[0] == 'stream'):
                continue
            dct = xo[1]
            if self._name(dct.get('Subtype')) != 'Form':
                continue
            try:
                raw = decode_stream(dct, xo[2], self.resolve)
                ffonts, _cnt = self.page_fonts(dct.get('Resources'))
                fx = self.page_xobjects(dct.get('Resources'), depth + 1, seen | {key})
                out[str(name)] = (dct, raw, ffonts, fx)
            except RppError as e:
                self.warnings.append('form xobject %s unreadable: %s' % (name, e))
        return out

    def _parse_cid_widths(self, font, cid):
        w = self.resolve(cid.get('W'))
        if not isinstance(w, list):
            return
        i = 0
        while i < len(w):
            c1 = self.resolve(w[i])
            if not isinstance(c1, (int, float)):
                break
            nxt = self.resolve(w[i + 1]) if i + 1 < len(w) else None
            if isinstance(nxt, list):
                for j, wv in enumerate(nxt):
                    wv = self.resolve(wv)
                    if isinstance(wv, (int, float)):
                        font['widths'][int(c1) + j] = float(wv)
                i += 2
            elif i + 2 < len(w):
                wv = self.resolve(w[i + 2])
                if isinstance(nxt, (int, float)) and isinstance(wv, (int, float)):
                    for c in range(int(c1), min(int(nxt), int(c1) + 65535) + 1):
                        font['widths'][c] = float(wv)
                i += 3
            else:
                break

    def _load_font(self, ref):
        fd = self.resolve(ref)
        if isinstance(fd, tuple) and len(fd) == 3 and fd[0] == 'stream':
            fd = fd[1]
        if not isinstance(fd, dict):
            return None
        sub = self._name(fd.get('Subtype')) or ''
        font = {'raw_subtype': sub, 'type0': sub == 'Type0', 'tounicode': None, 'widths': {},
                'default_width': 500.0, 'base_enc': 'cp1252', 'diff': {}, 'name': self._name(fd.get('BaseFont')) or '',
                'bold': False, 'garbled': False, 'ucs2': False}
        bf = font['name'].lower()
        font['bold'] = ('bold' in bf or 'black' in bf or 'heavy' in bf)
        try:
            tu = fd.get('ToUnicode')
            if tu is not None:
                raw = self.stream_data(tu)
                if raw:
                    font['tounicode'] = parse_tounicode(raw)
        except Exception as e:
            self.warnings.append('ToUnicode unreadable in font %s: %s' % (font['name'], e))
        if font['type0']:
            desc = self.resolve(fd.get('DescendantFonts')) or []
            cid = self.resolve(desc[0]) if isinstance(desc, list) and desc else {}
            if isinstance(cid, dict):
                dw = self.resolve(cid.get('DW'))
                if isinstance(dw, (int, float)):
                    font['default_width'] = float(dw)
                self._parse_cid_widths(font, cid)
                bf2 = (self._name(cid.get('BaseFont')) or '').lower()
                if 'bold' in bf2:
                    font['bold'] = True
            enc_name = (self._name(fd.get('Encoding')) or '').upper()
            if (not font['tounicode']) and ('UCS2' in enc_name or 'UTF16' in enc_name):
                font['ucs2'] = True
            if not font['tounicode'] and not font['ucs2']:
                font['garbled'] = True
        else:
            enc = self.resolve(fd.get('Encoding'))
            if isinstance(enc, str):
                if str(enc) == 'MacRomanEncoding':
                    font['base_enc'] = 'mac_roman'
                elif str(enc) == 'StandardEncoding':
                    font['base_enc'] = 'latin-1'
            elif isinstance(enc, dict):
                be = self._name(enc.get('BaseEncoding'))
                if be == 'MacRomanEncoding':
                    font['base_enc'] = 'mac_roman'
                diffs = self.resolve(enc.get('Differences')) or []
                code = 0
                if isinstance(diffs, list):
                    for item in diffs:
                        item = self.resolve(item)
                        if isinstance(item, (int, float)):
                            code = int(item)
                        elif isinstance(item, str):
                            g = glyph_unicode(str(item))
                            if g is not None:
                                font['diff'][code] = g
                            elif re.fullmatch(r'[A-Za-z][A-Za-z0-9_.]{1,40}', str(item)):
                                font['diff'][code] = None
                            code += 1
            if not font['diff'] and 'symbol' in font['name'].lower() and font['base_enc'] == 'cp1252':
                font['diff'].update(SYMBOL_MAP)
            fc = self.resolve(fd.get('FirstChar'))
            ws = self.resolve(fd.get('Widths'))
            if isinstance(fc, (int, float)) and isinstance(ws, list):
                for i, w in enumerate(ws):
                    w = self.resolve(w)
                    if isinstance(w, (int, float)):
                        font['widths'][int(fc) + i] = float(w)
            fdesc = self.resolve(fd.get('FontDescriptor'))
            if isinstance(fdesc, dict):
                mw = self.resolve(fdesc.get('MissingWidth'))
                if isinstance(mw, (int, float)) and mw > 0:
                    font['default_width'] = float(mw)
                fname = (self._name(fdesc.get('FontName')) or '').lower()
                if 'bold' in fname or 'black' in fname:
                    font['bold'] = True
        return font

def _mul(m, n):
    a1, b1, c1, d1, e1, f1 = m
    a2, b2, c2, d2, e2, f2 = n
    return [a1 * a2 + b1 * c2, a1 * b2 + b1 * d2, c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
            e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2]

def content_tokens(data):
    p = Parser(data, 0)
    n = len(data)
    while p.p < n:
        p.skip_ws()
        if p.p >= n:
            break
        c = data[p.p]
        if c == 0x25:
            while p.p < n and data[p.p] not in (10, 13):
                p.p += 1
            continue
        start = p.p
        try:
            v = p.parse()
        except Exception:
            p.p = start + 1
            continue
        if p.p == start:
            p.p += 1
            continue
        if isinstance(v, PdfOp):
            if v == 'BI':
                idx = data.find(b'EI', p.p)
                p.p = (idx + 2) if idx != -1 else n
            yield ('op', str(v))
        else:
            yield ('val', v)

def interpret_content(data, fonts, box, state0=None, xobjects=None, depth=0):
    '''Walk one page content stream, returning positioned text runs and a shape counter.'''
    counts = {'drawings': 0, 'garbled': 0}
    runs = []
    def blank_state():
        return {'ctm': [1, 0, 0, 1, 0, 0], 'font': '', 'size': 12.0, 'tc': 0.0, 'tw': 0.0,
                'tz': 1.0, 'tl': 0.0, 'ts': 0.0}
    st = blank_state()
    if state0:
        for k in st:
            if k in state0:
                st[k] = list(state0[k]) if k == 'ctm' else state0[k]
    stack = []
    tm = [1, 0, 0, 1, 0, 0]
    tlm = [1, 0, 0, 1, 0, 0]
    def tf_point(x_t, y_t):
        ux = tm[0] * x_t + tm[2] * y_t + tm[4]
        uy = tm[1] * x_t + tm[3] * y_t + tm[5]
        ctm = st['ctm']
        return (ctm[0] * ux + ctm[2] * uy + ctm[4], ctm[1] * ux + ctm[3] * uy + ctm[5])
    def show(sbytes):
        nonlocal tm
        font = fonts.get(st['font']) or {}
        type0 = bool(font.get('type0'))
        tounicode = font.get('tounicode')
        base_enc = font.get('base_enc', 'cp1252')
        diff = font.get('diff') or {}
        widths = font.get('widths') or {}
        dw = font.get('default_width', 500.0)
        tz = st['tz'] or 1.0
        fsize = abs(st['size'])
        if type0:
            codes = [int.from_bytes(sbytes[i:i + 2], 'big') for i in range(0, len(sbytes) - 1, 2)]
        else:
            codes = list(sbytes)
        if not codes:
            return
        chars = []
        garbled = False
        x_adv = 0.0
        for code in codes:
            ch = None
            if tounicode is not None:
                ch = tounicode.get(code)
            if ch is None:
                if type0 and tounicode is None and font.get('ucs2'):
                    ch = chr(code) if (0 <= code < 0xd800 or 0xe000 <= code <= 0xfffd) else chr(0xfffd)
                    if ch == chr(0xfffd):
                        garbled = True
                elif type0:
                    ch = chr(0xfffd)
                    garbled = True
                elif code in diff:
                    ch = diff[code]
                    if ch is None:
                        ch = chr(0xfffd)
                        garbled = True
                else:
                    try:
                        ch = bytes([code & 255]).decode(base_enc)
                    except Exception:
                        ch = chr(0xfffd)
                        garbled = True
            chars.append(ch)
            w = widths.get(code, dw)
            x_adv += ((w / 1000.0) * fsize + st['tc']) * tz
            if code == 32 and not type0:
                x_adv += st['tw'] * tz
        x0, y0 = tf_point(0.0, st['ts'])
        x1, _y1 = tf_point(x_adv, st['ts'])
        tm_scale = (tm[0] ** 2 + tm[1] ** 2) ** 0.5 or 1.0
        ctm = st['ctm']
        ctm_scale = (ctm[0] ** 2 + ctm[1] ** 2) ** 0.5 or 1.0
        sz = fsize * tz * tm_scale * ctm_scale
        tm = _mul([1, 0, 0, 1, x_adv, 0], tm)
        text = rpp_io.clean_text(''.join(chars))
        if not text.strip():
            return
        tx0 = min(x0, x1) - box[0]
        tx1 = max(x0, x1) - box[0]
        ty = box[3] - y0
        if tx1 - tx0 <= 0.01:
            tx1 = tx0 + 0.5 * sz * max(1, len(text))
        runs.append({'x0': tx0, 'x1': tx1, 'yb': ty, 'size': sz, 'text': text,
                     'font': str(font.get('name') or ''), 'bold': bool(font.get('bold')), 'garbled': garbled})
        if garbled:
            counts['garbled'] += len(text)
    operands = []
    for kind, val in content_tokens(data):
        if kind == 'val':
            operands.append(val)
            continue
        op = val
        try:
            if op == 'BT':
                tm = [1, 0, 0, 1, 0, 0]
                tlm = list(tm)
            elif op == 'q':
                stack.append(dict(st, ctm=list(st['ctm'])))
            elif op == 'Q':
                if stack:
                    st = stack.pop()
            elif op == 'cm' and len(operands) >= 6:
                m = [float(x) for x in operands[-6:]]
                st['ctm'] = _mul(m, st['ctm'])
            elif op == 'Tf' and len(operands) >= 2:
                st['font'] = str(operands[-2])
                st['size'] = float(operands[-1])
            elif op == 'Tc' and operands:
                st['tc'] = float(operands[-1])
            elif op == 'Tw' and operands:
                st['tw'] = float(operands[-1])
            elif op == 'Tz' and operands:
                st['tz'] = float(operands[-1]) / 100.0
            elif op == 'TL' and operands:
                st['tl'] = float(operands[-1])
            elif op == 'Ts' and operands:
                st['ts'] = float(operands[-1])
            elif op == 'Tm' and len(operands) >= 6:
                tm = [float(x) for x in operands[-6:]]
                tlm = list(tm)
            elif op in ('Td', 'TD') and len(operands) >= 2:
                tx = float(operands[-2])
                ty = float(operands[-1])
                if op == 'TD':
                    st['tl'] = -ty
                tlm = _mul([1, 0, 0, 1, tx, ty], tlm)
                tm = list(tlm)
            elif op == 'T*':
                tlm = _mul([1, 0, 0, 1, 0, -st['tl']], tlm)
                tm = list(tlm)
            elif op == 'Tj' and operands:
                show(operands[-1])
            elif op == 'TJ' and operands and isinstance(operands[-1], list):
                for item in operands[-1]:
                    if isinstance(item, (bytes, PdfString)):
                        show(item)
                    elif isinstance(item, (int, float)):
                        shift = -(float(item) / 1000.0) * abs(st['size']) * (st['tz'] or 1.0)
                        tm = _mul([1, 0, 0, 1, shift, 0], tm)
            elif op == chr(39) and operands:
                tlm = _mul([1, 0, 0, 1, 0, -st['tl']], tlm)
                tm = list(tlm)
                show(operands[-1])
            elif op == chr(34) and len(operands) >= 3:
                st['tw'] = float(operands[-3])
                st['tc'] = float(operands[-2])
                tlm = _mul([1, 0, 0, 1, 0, -st['tl']], tlm)
                tm = list(tlm)
                show(operands[-1])
            elif op == 'Do' and operands:
                xo = (xobjects or {}).get(str(operands[-1]))
                if xo is not None and depth < 4:
                    fdict, fdata, ffonts, fxobjs = xo
                    mat = fdict.get('Matrix') or [1, 0, 0, 1, 0, 0]
                    try:
                        mat = [float(v) for v in mat[:6]]
                    except Exception:
                        mat = [1, 0, 0, 1, 0, 0]
                    sub_state = dict(st)
                    sub_state['ctm'] = _mul(mat, st['ctm'])
                    merged_fonts = dict(fonts)
                    merged_fonts.update(ffonts)
                    sub_runs, sub_counts = interpret_content(fdata, merged_fonts, box, state0=sub_state,
                                                             xobjects=fxobjs, depth=depth + 1)
                    runs.extend(sub_runs)
                    counts['garbled'] += sub_counts.get('garbled', 0)
            elif op in ('re', 'm', 'l', 'c', 'v', 'y', 'f', 'F', 'f*', 'S', 's', 'B', 'b', 'h'):
                counts['drawings'] += 1
        except Exception:
            pass
        operands = []
    return runs, counts

def _is_eq_tag(t):
    t = (t or '').strip()
    if len(t) < 3 or t[0] != '(' or t[-1] != ')':
        return False
    body = t[1:-1]
    if '.' in body:
        a, b = body.split('.', 1)
        return a.isdigit() and b.isdigit()
    return body.isdigit()

def group_runs(runs):
    '''Cluster positioned runs into visual lines sorted top-to-bottom, left-to-right.'''
    if not runs:
        return []
    ordered = sorted(runs, key=lambda r: (r['yb'], r['x0']))
    rows = []
    for r in ordered:
        row = rows[-1] if rows else None
        if row is not None:
            size = max(row['max_size'], r['size'])
            if abs(r['yb'] - row['yb_ref']) <= max(1.2, 0.45 * size):
                row['runs'].append(r)
                if r['size'] > row['max_size']:
                    row['max_size'] = r['size']
                    row['yb_ref'] = r['yb']
                elif r['size'] == row['max_size']:
                    row['yb_ref'] = 0.5 * (row['yb_ref'] + r['yb'])
                continue
        rows.append({'runs': [r], 'yb_ref': r['yb'], 'max_size': r['size']})
    groups = []
    for row in rows:
        row_groups = []
        for r in sorted(row['runs'], key=lambda r: (r['x0'], r['yb'])):
            if row_groups:
                g = row_groups[-1]
                size = max(r['size'], g['_ref']['size'])
                gap = r['x0'] - g['x1']
                tol = 0.55 * size
                lim = max(1.7 * size, 16.0)
                if -tol <= gap <= lim or (r['x0'] >= g['x1'] - 0.5 and _is_eq_tag(r['text'])):
                    g['runs'].append(r)
                    g['x1'] = max(g['x1'], r['x1'])
                    g['x0'] = min(g['x0'], r['x0'])
                    continue
                if gap < -tol and r['x1'] >= g['x0'] - tol and r['x1'] <= g['x1']:
                    g['runs'].append(r)
                    g['x0'] = min(g['x0'], r['x0'])
                    continue
            row_groups.append({'runs': [r], '_ref': r, 'x0': r['x0'], 'x1': r['x1']})
        groups.extend(row_groups)
    out = []
    for g in groups:
        rs = sorted(g['runs'], key=lambda r: r['x0'])
        clean = []
        for r in rs:
            if clean and r['text'] == clean[-1]['text'] and abs(r['x0'] - clean[-1]['x0']) < 0.5 and abs(r['x1'] - clean[-1]['x1']) < 0.5:
                continue
            clean.append(r)
        parts = []
        truns = []
        prev = None
        for r in clean:
            if not r['text']:
                continue
            if prev is not None:
                gap = r['x0'] - prev['x1']
                if gap > 0.22 * max(r['size'], prev['size']) and not (parts and parts[-1].endswith(' ')):
                    parts.append(' ')
            parts.append(r['text'])
            truns.append([rpp_io.r4(r['x0']), rpp_io.r4(r['x1']), r['text']])
            prev = r
        text = rpp_io.norm_ws(''.join(parts))
        if not text:
            continue
        boxes = [[r['x0'], r['yb'] - 0.8 * r['size'], r['x1'], r['yb'] + 0.2 * r['size']] for r in clean if r['text']]
        size = rpp_io.median([r['size'] for r in clean if r['text']]) or 10.0
        bold = sum(1 for r in clean if r.get('bold')) * 2 >= max(1, len(clean))
        flags = []
        if any(r.get('garbled') for r in clean):
            flags.append('garbled')
        scripts = []
        base_size = max([r['size'] for r in clean if r['text']] or [0.0])
        big_rs = [r for r in clean if r['text'] and r['size'] >= 0.85 * base_size]
        ref_yb = rpp_io.median([r['yb'] for r in big_rs]) if big_rs else None
        if base_size > 0 and ref_yb is not None:
            for r in clean:
                stxt = rpp_io.norm_ws(r['text'])
                if not stxt or len(stxt) > 16 or r['size'] > 0.8 * base_size:
                    continue
                dy = r['yb'] - ref_yb
                kind = 'sup' if dy <= -0.145 * base_size else ('sub' if dy >= 0.115 * base_size else None)
                if kind:
                    scripts.append({'kind': kind, 'text': stxt,
                                    'bbox': [rpp_io.r4(r['x0']), rpp_io.r4(r['yb'] - 0.8 * r['size']),
                                             rpp_io.r4(r['x1']), rpp_io.r4(r['yb'] + 0.2 * r['size'])]})
        item = {'bbox': [rpp_io.r4(min(b[0] for b in boxes)), rpp_io.r4(min(b[1] for b in boxes)),
                         rpp_io.r4(max(b[2] for b in boxes)), rpp_io.r4(max(b[3] for b in boxes))],
                'text': text, 'size': rpp_io.r4(size), 'font': clean[0].get('font') or '',
                'bold': bold, 'runs': truns, 'flags': flags}
        if scripts:
            item['scripts'] = scripts
        out.append(item)
    out.sort(key=lambda ln: (ln['bbox'][1], ln['bbox'][0]))
    return out

def native_extract(path):
    '''Backend entry: extract normalized pages/lines from a PDF using only the stdlib.'''
    with open(path, 'rb') as f:
        data = f.read()
    doc = NativePdf(data)
    if doc.encrypted:
        raise RppError('encrypted PDF: password required, cannot extract text offline')
    pages = []
    garbled = 0
    for i, (node, inh) in enumerate(doc.pages):
        box = doc.page_box(node, inh)
        fonts, image_count = doc.page_fonts(inh.get('Resources'))
        xobjs = doc.page_xobjects(inh.get('Resources'))
        content = doc.page_content(node)
        runs, counts = interpret_content(content, fonts, box, xobjects=xobjs)
        lines = group_runs(runs)
        garbled += counts['garbled']
        pages.append({'page': i + 1, 'width': round(box[2] - box[0], 2), 'height': round(box[3] - box[1], 2),
                      'rotation': 0, 'lines': lines, 'images': [], 'image_count': image_count,
                      'drawings': counts['drawings'], 'tables': [],
                      'char_count': sum(len(ln['text']) for ln in lines)})
    return {'schema': rpp_io.SCHEMA_EXTRACT, 'backend': 'native', 'pdf_version': doc.version,
            'pages': pages, 'warnings': list(doc.warnings),
            'stats': {'pages': len(pages), 'garbled_chars': garbled}}
