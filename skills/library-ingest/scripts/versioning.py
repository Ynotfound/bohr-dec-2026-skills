"""Version/alias detection: filename tokens, evidence-based grouping, admin notes, chains, diffs."""
import re
from difflib import SequenceMatcher
from common import decode_text, nfkc, norm_key, sha256_bytes, split_ext

NUM_PATTERNS = [
    r'(?<![a-z0-9])v(?:er)?[._-]?(\d+)(?:[._](\d+))?(?![0-9])',
    r'(?<![a-z0-9])rev(?:ision)?[._-]?(\d+)(?![0-9])',
    r'第(\d+)版',
    r'第([零〇一二三四五六七八九十]+)版',
    r'版本[._-]?(\d+)',
    r'版本[._-]?([零〇一二三四五六七八九十]+)',
    r'(?<![0-9])(\d+)版',
]
MARKER_PATTERNS = [
    ('final', r'(?<![a-z])final(?![a-z])|终稿|定稿|最终版|最终'),
    ('new', r'(?<![a-z])new(?![a-z])|新版|最新版|最新|更新版'),
    ('revised', r'(?<![a-z])revised(?![a-z])|修订版|修订稿|修订'),
    ('draft', r'(?<![a-z])draft(?![a-z])|草稿'),
    ('old', r'(?<![a-z])old(?![a-z])|旧版|旧稿'),
    ('copy', r'(?<![a-z])copy(?![a-z])|副本|拷贝|备份|(?<![a-z])backup(?![a-z])|(?<![a-z])bak(?![a-z])'),
]

def _merge_spans(spans):
    out = []
    for a, b in sorted(set(spans)):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out

_CN_DIGITS = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}

def _cn_int(text):
    if not text:
        return None
    if all(ch in '零〇一二三四五六七八九' for ch in text):
        n = 0
        for ch in text:
            d = 0 if ch in '零〇' else _CN_DIGITS[ch]
            n = n * 10 + d
        return n
    if '十' in text:
        left, _, right = text.partition('十')
        tens = _CN_DIGITS.get(left, 1) if left else 1
        ones = _CN_DIGITS.get(right, 0) if right else 0
        if left and left not in _CN_DIGITS:
            return None
        if right and right not in _CN_DIGITS:
            return None
        return tens * 10 + ones
    return None

def parse_version_tokens(stem):
    s = nfkc(stem or '')
    spans, nums = [], []
    for pat in NUM_PATTERNS:
        for m in re.finditer(pat, s, flags=re.I):
            major = m.group(1)
            if major is None:
                continue
            if major.isdigit():
                n = int(major)
            else:
                n = _cn_int(major)
                if n is None:
                    continue
            minor = m.group(2) if m.lastindex and m.lastindex >= 2 else None
            if 1900 <= n <= 2100 and not minor:
                continue
            val = float('%d.%s' % (n, minor)) if minor else float(n)
            label = str(n) if not minor else '%d.%s' % (n, minor)
            if any(a <= m.start() < b for a, b in spans):
                continue
            nums.append((val, label))
            spans.append(m.span())
    marker, marker_text = None, None
    for name, pat in MARKER_PATTERNS:
        for m in re.finditer(pat, s, flags=re.I):
            if any(not (m.end() <= a or m.start() >= b) for a, b in spans):
                continue
            marker, marker_text = name, m.group(0)
            spans.append(m.span())
            break
        if marker:
            break
    base_chars, pos = [], 0
    for a, b in _merge_spans(spans):
        base_chars.append(s[pos:a])
        pos = b
    base_chars.append(s[pos:])
    base_key = norm_key(''.join(base_chars))
    if len(base_key) < 2:
        base_key = None
    version_num = max(v for v, _ in nums) if nums else None
    version_raw = None
    if nums:
        version_raw = 'v' + str(max(nums)[1])
    if marker == 'final':
        rank = 10 ** 9
    elif marker == 'new':
        rank = 10 ** 6
    elif marker == 'old':
        rank = -1.0
    elif marker == 'draft':
        rank = -2.0
    elif marker == 'revised':
        rank = (version_num if version_num is not None else 0.5) + 0.25
    elif marker == 'copy':
        rank = version_num if version_num is not None else 0.5
    elif version_num is not None:
        rank = version_num
    else:
        rank = 0.5
    return {'base_key': base_key, 'version_num': version_num, 'version_raw': version_raw, 'marker': marker,
            'marker_text': marker_text, 'rank': rank,
            'version_signal': bool(nums) or marker in ('final', 'new', 'old', 'draft', 'revised')}

def build_resolver(files):
    index = {}
    def add(kind, key, fid):
        key = str(key).strip().lower()
        if key:
            index.setdefault((kind, key), set()).add(fid)
    for f in files:
        fid = f['file_id']
        for k in (f.get('file_id'), f.get('id_hint'), f.get('doc_group_id')):
            if k:
                add('id', k, fid)
        p = (f.get('path') or '').replace('\\', '/')
        if p:
            add('path', p, fid)
            base = p.split('/')[-1]
            add('name', base, fid)
            stem, ext = split_ext(base)
            if stem:
                add('stem', stem, fid)
    return index

def resolve_ref(index, files, token):
    if token is None:
        return []
    t = str(token).strip().strip('"\'`“”‘’《》()[]<>,.;:，。；：')
    if not t:
        return []
    tl = t.lower().replace('\\', '/')
    cands = []
    for key in (('id', tl), ('path', tl), ('name', tl.split('/')[-1]), ('name', tl), ('stem', tl.split('/')[-1])):
        if key in index:
            cands.extend(index[key])
    if not cands:
        nk = norm_key(t)
        if nk:
            for f in files:
                if norm_key(f.get('path') or '') == nk or norm_key(f.get('id_hint') or '') == nk or norm_key(f.get('file_id') or '') == nk:
                    cands.append(f['file_id'])
    return sorted(set(cands))

def build_needles(files):
    needles = {}
    for f in files:
        fid = f['file_id']
        items = []
        if f.get('file_id'):
            items.append(str(f['file_id']))
        if f.get('id_hint'):
            items.append(str(f['id_hint']))
        p = (f.get('path') or '').replace('\\', '/')
        base = p.split('/')[-1] if p else ''
        stem, ext = split_ext(base)
        if base:
            items.append(base)
        if stem and len(stem) >= 4:
            items.append(stem)
        if p and '/' in p:
            items.append(p)
        for it in items:
            it = it.strip()
            if len(it) < 2:
                continue
            low = it.lower()
            needles.setdefault(low, set()).add(fid)
    return sorted(needles.items(), key=lambda kv: (-len(kv[0]), kv[0]))

def _boundary_ok(text, start, end):
    def okch(ch):
        return not (ch.isascii() and (ch.isalnum() or ch in '_-'))
    if start > 0 and not okch(text[start - 1]):
        return False
    if end < len(text) and not okch(text[end]):
        return False
    return True

def spot_mentions(text, needles):
    low = (text or '').lower()
    claimed, mentions = [], []
    for needle, ids in needles:
        pos = 0
        while True:
            i = low.find(needle, pos)
            if i < 0:
                break
            j = i + len(needle)
            pos = i + 1
            if not _boundary_ok(low, i, j):
                continue
            if any(not (j <= a or i >= b) for a, b in claimed):
                continue
            claimed.append((i, j))
            mentions.append({'start': i, 'end': j, 'text': text[i:j], 'ids': sorted(ids)})
    mentions.sort(key=lambda m: m['start'])
    return mentions

SUPERSEDE = re.compile(r'supersed|replac|override|obsolet|deprecat|替代|取代|覆盖|替换|淘汰|更新了|更新为', re.I)
ALIAS = re.compile(r'alias|identical|same content|same as|duplicate|copy of|副本|拷贝|备份|别名|内容相同|完全相同|内容一致|重复', re.I)
RENAME = re.compile(r'renam|改名|重命名', re.I)
PASSIVE = re.compile(r'被|superseded by|replaced by|obsoleted by', re.I)
NEWER = re.compile(r'新版本|最新版本|更新版本|更新版|更新稿|新版|新稿|最新版|new version|newer|later version|updated version|latest version', re.I)
OLDER = re.compile(r'旧版本|旧版|旧稿|早期版本|早期版|之前版本|之前版|原版|先前版本|older version|earlier version|previous version|prior version', re.I)
FINAL = re.compile(r'终稿|定稿|最终版|最终稿|定本|final(?:ized)?(?:\s+(?:version|draft|report|copy))?(?![a-z])', re.I)
DRAFT = re.compile(r'草稿|初稿|draft(?![a-z])|preliminary', re.I)
REVISED = re.compile(r'修订版|修订稿|修订|修改版|revised|corrected', re.I)
VERSIONISH = re.compile(r'version|版本|替代|取代|supersed|replac|alias|副本|deprecat|obsolet', re.I)

_AFTER_IS = r'[^。;；,，]*(?:是|为|is)\s*$'

def _pair_relation(gap, after2):
    g, a2 = gap or '', after2 or ''
    adj = g + ' || ' + a2
    if re.fullmatch(r'\s*(?:->|→|=>|⇒|>)\s*', g):
        return 'superseded_by_right'
    if re.fullmatch(r'\s*(?:<-|←|<=|<)\s*', g):
        return 'supersedes'
    if RENAME.search(adj):
        return 'rename'
    if PASSIVE.search(g) and (SUPERSEDE.search(g) or SUPERSEDE.search(a2)):
        return 'superseded_by_right'
    if SUPERSEDE.search(g):
        return 'supersedes'
    if NEWER.search(adj):
        return 'supersedes'
    if OLDER.search(adj):
        return 'superseded_by_right'
    if ALIAS.search(adj):
        return 'alias'
    if FINAL.search(adj):
        return 'superseded_by_right' if re.search(r'(?:终稿|定稿|最终版|最终稿|定本|final)' + _AFTER_IS, g, re.I) else 'supersedes'
    if DRAFT.search(adj):
        return 'supersedes' if re.search(r'(?:草稿|初稿|draft)' + _AFTER_IS, g, re.I) else 'superseded_by_right'
    if REVISED.search(adj):
        return 'superseded_by_right' if re.search(r'(?:修订|修改|revised|corrected)' + _AFTER_IS, g, re.I) else 'supersedes'
    return None

def _pair_edges(m1, m2, relation, text, source):
    if len(m1['ids']) != 1 or len(m2['ids']) != 1:
        return [], [{'detail': 'ambiguous reference in note: %r vs %r' % (m1['text'], m2['text']), 'severity': 'warn'}]
    a, b = m1['ids'][0], m2['ids'][0]
    if a == b:
        return [], []
    ev = ' '.join(text.split())[:240]
    if relation == 'supersedes':
        return [{'type': 'supersedes', 'newer': a, 'older': b, 'source': source, 'evidence': ev, 'confidence': 0.9}], []
    if relation == 'superseded_by_right':
        return [{'type': 'supersedes', 'newer': b, 'older': a, 'source': source, 'evidence': ev, 'confidence': 0.9}], []
    if relation == 'alias':
        return [{'type': 'alias', 'newer': a, 'older': b, 'source': source, 'evidence': ev, 'confidence': 0.85}], []
    return [{'type': 'rename', 'newer': b, 'older': a, 'source': source, 'evidence': ev, 'confidence': 0.8}], []

def parse_text_note(text, needles, source):
    clauses = [c.strip() for c in re.split(r'[;；。\n]+|(?<=[.!?])\s+', text or '') if c.strip()]
    if len(clauses) > 1:
        edges, issues = [], []
        for c in clauses:
            e, iss = parse_text_note(c, needles, source)
            edges.extend(e)
            issues.extend(iss)
        return edges, issues
    mentions = spot_mentions(text, needles)
    edges, issues = [], []
    if len(mentions) >= 2:
        for i in range(len(mentions) - 1):
            m1, m2 = mentions[i], mentions[i + 1]
            gap = text[m1['end']:m2['start']]
            after2 = text[m2['end']:m2['end'] + 24]
            rel = _pair_relation(gap, after2)
            if rel is None:
                continue
            e, iss = _pair_edges(m1, m2, rel, text, source)
            edges.extend(e)
            issues.extend(iss)
    if not edges:
        snippet = ' '.join(text.split())[:140]
        if len(mentions) >= 1 and VERSIONISH.search(text):
            issues.append({'detail': 'note unresolved (relation or second file missing): ' + snippet, 'severity': 'warn'})
        elif len(mentions) >= 2:
            issues.append({'detail': 'note mentions files without a recognized relation: ' + snippet, 'severity': 'info'})
        elif len(mentions) == 0 and VERSIONISH.search(text):
            issues.append({'detail': 'version-related note without file reference: ' + snippet, 'severity': 'info'})
    return edges, issues

def _scalar_items(d):
    out = []
    for k, v in d.items():
        if str(k).startswith('__'):
            continue
        if isinstance(v, (str, int, float)) and not isinstance(v, bool):
            out.append((str(k), str(v)))
        elif isinstance(v, list):
            for it in v:
                if isinstance(it, (str, int, float)) and not isinstance(it, bool):
                    out.append((str(k), str(it)))
    return out

def parse_structured_note(item, resolver_index, files, needles, source):
    pairs = _scalar_items(item)
    text = ' ; '.join('%s=%s' % (k, v) for k, v in pairs)
    low = text.lower()
    rel_hint = None
    if re.search(r'rename|改名|重命名', low):
        rel_hint = 'rename'
    elif re.search(r'alias|copy|duplicate|same|相同|副本', low):
        rel_hint = 'alias'
    elif SUPERSEDE.search(text) or re.search(r'newer|new_version|latest|supersede|取代|替代', low):
        rel_hint = 'supersedes'
    issues, resolved = [], []
    for k, v in pairs:
        if re.search(r'status|note|comment|date|reason|source$', k, re.I):
            continue
        r = resolve_ref(resolver_index, files, v)
        if len(r) == 1:
            resolved.append((k.lower(), r[0]))
        elif len(r) > 1:
            issues.append({'detail': 'structured note reference ambiguous: ' + v[:80], 'severity': 'warn'})
    uniq = {}
    for k, fid in resolved:
        uniq.setdefault(fid, []).append(k)
    fids = list(uniq.keys())
    if len(fids) < 2:
        e, iss = parse_text_note(text.replace(' ; ', '. '), needles, source)
        if not e and not iss and len(fids) == 1 and rel_hint:
            issues.append({'detail': 'structured note has only one resolvable file: ' + text[:120], 'severity': 'warn'})
        return e, issues + iss
    if rel_hint is None:
        e, iss = parse_text_note(text.replace(' ; ', '. '), needles, source)
        return e, issues + iss
    a, b = fids[0], fids[1]
    if rel_hint == 'supersedes':
        newer_pat = re.compile(r'new|from|replacement|replacer|later|current|after|supersed|winner|^a$', re.I)
        older_pat = re.compile(r'old|original|previous|prior|before|replaced|superseded|loser|^b$|target', re.I)
        a_new = any(newer_pat.search(k) for k in uniq[a])
        b_new = any(newer_pat.search(k) for k in uniq[b])
        a_old = any(older_pat.search(k) for k in uniq[a])
        b_old = any(older_pat.search(k) for k in uniq[b])
        if (b_new and not a_new) or (a_old and not b_old):
            newer, older = b, a
        else:
            newer, older = a, b
        return [{'type': 'supersedes', 'newer': newer, 'older': older, 'source': source, 'evidence': text[:240], 'confidence': 0.85}], issues
    if rel_hint == 'alias':
        return [{'type': 'alias', 'newer': a, 'older': b, 'source': source, 'evidence': text[:240], 'confidence': 0.85}], issues
    return [{'type': 'rename', 'newer': b, 'older': a, 'source': source, 'evidence': text[:240], 'confidence': 0.8}], issues

NOTE_FILE_RE = re.compile(r'(admin|administrat|version.?notes?|version.?history|rename|alias|relation|changelog|change.?log|audit|备注|行政|版本记录|版本说明|版本历史|变更|改名|重命名)', re.I)
NOTE_FILE_EXTS = ('txt', 'md', 'log', 'tsv', 'text')

def _note_file_text(f, cap=131072):
    txt = f.get('content_text')
    if txt is not None:
        return txt[:cap]
    if f.get('bytes_data') is not None:
        return decode_text(f['bytes_data'], cap)[0]
    ap = f.get('abs_path')
    if ap:
        try:
            with open(ap, 'rb') as fh:
                data = fh.read(cap)
            return decode_text(data, cap)[0]
        except OSError:
            return None
    return None

def collect_edges(model):
    files = model['files']
    index = build_resolver(files)
    needles = build_needles(files)
    edges, issues = [], []
    for note in model.get('notes', []):
        e, iss = parse_text_note(note['text'], needles, 'note:' + note.get('source', ''))
        edges.extend(e)
        issues.extend(iss)
        if isinstance(note.get('structured'), dict):
            e2, iss2 = parse_structured_note(note['structured'], index, files, needles, 'note:' + note.get('source', ''))
            edges.extend(e2)
            issues.extend(iss2)
    for item in model.get('structured_notes', []):
        e, iss = parse_structured_note(item, index, files, needles, 'structured:' + str(item.get('__source__', '')))
        edges.extend(e)
        issues.extend(iss)
    for f in files:
        if f.get('status') != 'verified':
            continue
        base = (f.get('path') or f.get('id_hint') or '').replace('\\', '/').split('/')[-1]
        stem, ext = split_ext(base)
        if ext not in NOTE_FILE_EXTS or not NOTE_FILE_RE.search(stem):
            continue
        text = _note_file_text(f)
        if not text:
            continue
        src = 'note_file:' + (base or f['file_id'])
        for raw_line in text.splitlines()[:200]:
            line = raw_line.strip().lstrip('-*\u2022').strip()
            if len(line) < 8:
                continue
            e, iss = parse_text_note(line, needles, src)
            if e:
                edges.extend(e)
                issues.extend(iss)
    for pair in model.get('alias_pairs', []):
        ra = resolve_ref(index, files, pair.get('a'))
        rb = resolve_ref(index, files, pair.get('b'))
        src = 'alias_map:' + str(pair.get('source', ''))
        if len(ra) == 1 and len(rb) == 1 and ra[0] != rb[0]:
            edges.append({'type': 'alias', 'newer': ra[0], 'older': rb[0], 'source': src, 'evidence': '%s ~ %s' % (pair.get('a'), pair.get('b')), 'confidence': 0.9})
        elif len(ra) > 1 or len(rb) > 1:
            issues.append({'detail': 'alias map entry ambiguous: %s ~ %s' % (pair.get('a'), pair.get('b')), 'severity': 'warn'})
        else:
            issues.append({'detail': 'alias map entry unresolved: %s ~ %s' % (pair.get('a'), pair.get('b')), 'severity': 'warn'})
    hint_map = {'supersedes': 'supersedes', 'replaces': 'supersedes', 'previousversion': 'supersedes', 'previous': 'supersedes', 'prev': 'supersedes', 'newversionof': 'supersedes', 'isversionof': 'supersedes', 'aliasof': 'alias', 'duplicateof': 'alias', 'sameas': 'alias', 'copyof': 'alias', 'original': 'alias', 'renamedfrom': 'rename'}
    for f in files:
        for hk, hv in (f.get('relation_hints') or {}).items():
            kind = hint_map.get(hk)
            if kind is None:
                continue
            vals = hv if isinstance(hv, list) else [hv]
            for v in vals:
                r = resolve_ref(index, files, v)
                if len(r) != 1 or r[0] == f['file_id']:
                    if len(r) != 1:
                        issues.append({'detail': 'entry relation hint %s=%s of %s did not resolve uniquely' % (hk, v, f['file_id']), 'severity': 'warn'})
                    continue
                src = 'entry_hint:' + hk
                if kind == 'supersedes':
                    edges.append({'type': 'supersedes', 'newer': f['file_id'], 'older': r[0], 'source': src, 'evidence': '%s=%s' % (hk, v), 'confidence': 0.95})
                elif kind == 'alias':
                    edges.append({'type': 'alias', 'newer': f['file_id'], 'older': r[0], 'source': src, 'evidence': '%s=%s' % (hk, v), 'confidence': 0.95})
                else:
                    edges.append({'type': 'rename', 'newer': f['file_id'], 'older': r[0], 'source': src, 'evidence': '%s=%s' % (hk, v), 'confidence': 0.9})
    uniq, seen = [], set()
    for e in edges:
        key = (e['type'], e['newer'], e['older'])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(e)
    return uniq, issues

class UnionFind:
    def __init__(self, ids):
        self.p = {i: i for i in ids}
    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x
    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.p[rb] = ra
            else:
                self.p[ra] = rb

def _meta_version_rank(f):
    vals = f.get('values') or {}
    mv = vals.get('version')
    if mv is None or isinstance(mv, bool):
        return None
    if isinstance(mv, (int, float)):
        return float(mv)
    s = str(mv).lower()
    m = re.search(r'v?(?:er)?[._-]?(\d+(?:\.\d+)?)', s)
    if m:
        return float(m.group(1))
    if re.search(r'final|终稿|定稿', s):
        return 10 ** 9
    return None

def group_documents(model, edges):
    files = model['files']
    by_id = {f['file_id']: f for f in files}
    uf = UnionFind([f['file_id'] for f in files])
    link_log = []
    def link(a, b, basis):
        if a not in by_id or b not in by_id or a == b:
            return
        if uf.find(a) != uf.find(b):
            uf.union(a, b)
            link_log.append({'a': a, 'b': b, 'basis': basis})
    for e in edges:
        link(e['newer'], e['older'], '%s:%s' % (e['type'], e['source']))
    groups = {}
    for f in files:
        vals = f.get('values') or {}
        if f.get('doc_group_id'):
            groups.setdefault('doc_group:' + norm_key(f['doc_group_id']), []).append(f['file_id'])
        for mk in ('series', 'document_id'):
            v = vals.get(mk)
            if v:
                groups.setdefault('meta_' + mk + ':' + norm_key(v), []).append(f['file_id'])
    for g, ids in sorted(groups.items()):
        ids = sorted(set(ids))
        for i in range(1, len(ids)):
            link(ids[0], ids[i], 'explicit_group:' + g)
    tokens = {}
    for f in files:
        base = (f.get('path') or '').replace('\\', '/').split('/')[-1]
        stem, _ext = split_ext(base)
        tokens[f['file_id']] = parse_version_tokens(stem or (f.get('file_id') or ''))
    buckets = {}
    for f in files:
        bk = tokens[f['file_id']]['base_key']
        if bk and (len(bk) >= 3 or (len(bk) == 2 and any('\u4e00' <= ch <= '\u9fff' for ch in bk))):
            buckets.setdefault(bk, []).append(f['file_id'])
    medium_links = []
    for bk, ids in sorted(buckets.items()):
        if len(ids) < 2:
            continue
        ids = sorted(ids)
        vid = [i for i in ids if by_id[i].get('status') == 'verified']
        hashes = {by_id[i]['sha256'] for i in vid if by_id[i].get('sha256')}
        if len(hashes) < 2:
            if len(vid) >= 2:
                for i in range(1, len(vid)):
                    link(vid[0], vid[i], 'identical_hash')
            continue
        signals = []
        if any(tokens[i]['version_signal'] for i in ids):
            signals.append('filename_version_token')
        if any(_meta_version_rank(by_id[i]) is not None for i in ids):
            signals.append('metadata_version')
        explicit_titles = {}
        for i in ids:
            prov = (by_id[i].get('provenance') or {}).get('title')
            val = (by_id[i].get('values') or {}).get('title')
            if prov and prov.get('source') not in ('filename_stem', 'filename_pattern') and val:
                explicit_titles[i] = norm_key(val)
        if len(set(explicit_titles.values())) == 1 and len(explicit_titles) >= 2 and list(explicit_titles.values())[0]:
            signals.append('shared_explicit_title')
        if signals:
            for i in range(1, len(ids)):
                link(ids[0], ids[i], 'medium:' + '+'.join(signals) + ':' + bk)
            medium_links.append({'base_key': bk, 'files': ids, 'basis': signals})
    hgroup = {}
    for f in files:
        if f.get('sha256') and f.get('status') == 'verified':
            hgroup.setdefault(f['sha256'], []).append(f['file_id'])
    for h, ids in sorted(hgroup.items()):
        ids = sorted(ids)
        for i in range(1, len(ids)):
            link(ids[0], ids[i], 'identical_hash')
    comps = {}
    for f in files:
        comps.setdefault(uf.find(f['file_id']), []).append(f['file_id'])
    return comps, tokens, link_log, medium_links

def bytes_of(f, cap=524288):
    if f.get('content_text') is not None:
        return f['content_text'].encode('utf8')[:cap]
    if f.get('bytes_data') is not None:
        return f['bytes_data'][:cap]
    ap = f.get('abs_path')
    if ap:
        try:
            with open(ap, 'rb') as fh:
                return fh.read(cap)
        except OSError:
            return None
    return None

def diff_summary(prev_b, cur_b):
    if prev_b is None or cur_b is None:
        return {'available': False, 'reason': 'content_unavailable'}
    d = {'available': True, 'size_before': len(prev_b), 'size_after': len(cur_b), 'size_delta': len(cur_b) - len(prev_b)}
    pt, pe = decode_text(prev_b, cap=524288)
    ct, ce = decode_text(cur_b, cap=524288)
    if pt is not None and ct is not None:
        pl, cl = pt.splitlines(), ct.splitlines()
        sm = SequenceMatcher(None, pl, cl, autojunk=False)
        added = removed = 0
        first = None
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == 'equal':
                continue
            if first is None:
                first = i1 + 1
            if tag == 'replace':
                added += j2 - j1
                removed += i2 - i1
            elif tag == 'insert':
                added += j2 - j1
            elif tag == 'delete':
                removed += i2 - i1
        tot = len(pl) + len(cl)
        d.update({'content_mode': 'text', 'lines_before': len(pl), 'lines_after': len(cl), 'lines_added': added,
                  'lines_removed': removed, 'first_diff_line': first,
                  'similarity': round(1.0 - (added + removed) / tot, 4) if tot else 1.0,
                  'changed': (added + removed) > 0})
    else:
        n = min(len(prev_b), len(cur_b))
        off = None
        for i in range(n):
            if prev_b[i] != cur_b[i]:
                off = i
                break
        if off is None and len(prev_b) != len(cur_b):
            off = n
        d.update({'content_mode': 'binary', 'first_diff_offset': off, 'changed': off is not None})
    return d

def build_documents(model, edges, issues):
    from common import parse_date
    files = model['files']
    by_id = {f['file_id']: f for f in files}
    comps, tokens, link_log, medium_links = group_documents(model, edges)
    docs = []
    for _root, ids in sorted(comps.items()):
        ids = sorted(ids)
        verified = [i for i in ids if by_id[i].get('status') == 'verified']
        unresolved = [{'file_id': i, 'status': by_id[i].get('status')} for i in ids if by_id[i].get('status') != 'verified']
        content_groups = {}
        for i in verified:
            content_groups.setdefault(by_id[i]['sha256'], []).append(i)
        nodes = []
        for sha, fids in sorted(content_groups.items()):
            fids_sorted = sorted(fids, key=lambda i: (1 if tokens[i].get('marker') == 'copy' else 0, len(by_id[i].get('path') or ''), i))
            nodes.append({'sha256': sha, 'primary': fids_sorted[0], 'files': fids_sorted, 'aliases': fids_sorted[1:]})
        node_of = {}
        for n in nodes:
            for i in n['files']:
                node_of[i] = n['primary']
        node_ids = [n['primary'] for n in nodes]
        node_map = {n['primary']: n for n in nodes}
        succ = {p: set() for p in node_ids}
        pred = {p: set() for p in node_ids}
        edge_ev = {}
        for e in edges:
            if e['type'] != 'supersedes':
                continue
            if e['newer'] in node_of and e['older'] in node_of:
                older, newer = node_of[e['older']], node_of[e['newer']]
                if older == newer:
                    continue
                succ[older].add(newer)
                pred[newer].add(older)
                edge_ev.setdefault((older, newer), []).append(e)
        def node_rank(p):
            f = by_id[p]
            tok = tokens[p]
            if tok.get('version_signal'):
                return tok['rank']
            mv = _meta_version_rank(f)
            if mv is not None:
                return mv
            return tok.get('rank', 0.5)
        def node_date(p):
            f = by_id[p]
            vals = f.get('values') or {}
            d = parse_date(vals.get('date')) or parse_date(vals.get('year')) or parse_date(f.get('mtime_iso'))
            return d['iso'] if d else '9999'
        rank_key = {p: (node_rank(p), node_date(p), p) for p in node_ids}
        indeg = {p: len(pred[p]) for p in node_ids}
        import heapq
        heap = [(rank_key[p], p) for p in node_ids if indeg[p] == 0]
        heapq.heapify(heap)
        order, remaining = [], set(node_ids)
        while remaining:
            if not heap:
                cyc = sorted(remaining)
                issues.append({'code': 'version_cycle', 'detail': 'supersede edges form a cycle among ' + ', '.join(cyc) + '; rank fallback applied', 'severity': 'warn', 'file_ids': cyc})
                for p in cyc:
                    indeg[p] = 0
                    heapq.heappush(heap, (rank_key[p], p))
            _rk, p = heapq.heappop(heap)
            if p not in remaining:
                continue
            remaining.discard(p)
            order.append(p)
            for q in sorted(succ[p]):
                indeg[q] -= 1
                if indeg[q] <= 0 and q in remaining:
                    heapq.heappush(heap, (rank_key[q], q))
        chain = []
        labels_used, labels = set(), {}
        for idx, p in enumerate(order, 1):
            n = node_map[p]
            f = by_id[p]
            tok = tokens[p]
            label = tok.get('version_raw')
            vals = f.get('values') or {}
            if not label and tok.get('marker') == 'final':
                label = 'final'
            if not label and vals.get('version') not in (None, ''):
                mv = str(vals.get('version')).strip()
                label = mv if re.search(r'final|终稿|定稿', mv, re.I) else 'v' + mv.lstrip('vV')
            if not label:
                label = 'v%d' % idx
            base_label, k = label, 2
            while label in labels_used:
                label = '%s-%d' % (base_label, k)
                k += 1
            labels_used.add(label)
            labels[p] = label
            prev_p = order[idx - 2] if idx > 1 else None
            next_p = order[idx] if idx < len(order) else None
            diff = diff_summary(bytes_of(by_id[prev_p]), bytes_of(f)) if prev_p is not None else None
            ev = []
            if prev_p is not None:
                for e in edge_ev.get((prev_p, p), []):
                    ev.append({'type': 'supersedes', 'source': e['source'], 'evidence': e['evidence']})
                if not ev:
                    ev.append({'type': 'supersedes', 'source': 'ranking', 'evidence': 'ordered by filename/metadata version rank'})
            chain.append({'version_index': idx, 'version_label': label, 'doc_id': None, 'primary_file': p,
                          'file_ids': [p] + n['aliases'], 'alias_files': n['aliases'], 'sha256': n['sha256'],
                          'size_bytes': f.get('size_bytes'), 'supersedes': prev_p, 'superseded_by': next_p,
                          'is_latest': next_p is None, 'diff_from_previous': diff, 'evidence': ev})
        newest_member = order[-1] if order else None
        link_ev = []
        for lg in link_log:
            if lg['a'] in ids and lg['b'] in ids:
                link_ev.append(lg)
        doc_id = 'doc-' + sha256_bytes(('|'.join(ids) + '|' + '|'.join(sorted((by_id[i].get('sha256') or by_id[i].get('status') or '') for i in ids))).encode('utf8'))[:8]
        for c in chain:
            c['doc_id'] = doc_id
        doc_title = None
        for i in ([newest_member] if newest_member else []) + order + ids:
            t = (by_id[i].get('values') or {}).get('title')
            if t:
                doc_title = t
                break
        docs.append({'doc_id': doc_id, 'title': doc_title, 'members': ids, 'chain': chain,
                     'unresolved_members': unresolved, 'version_count': len(chain),
                     'alias_count': sum(len(n['aliases']) for n in nodes), 'latest_file': newest_member,
                     'link_evidence': link_ev,
                     'base_keys': sorted({tokens[i]['base_key'] for i in ids if tokens[i].get('base_key')}),
                     'version_labels': labels})
    docs.sort(key=lambda d: d['doc_id'])
    return docs
