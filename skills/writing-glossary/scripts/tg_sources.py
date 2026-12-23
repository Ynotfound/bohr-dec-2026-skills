"""Load source index and source cards, normalize access scope, split sections and merge duplicate routes of one work."""
from __future__ import annotations
import re
from pathlib import Path
import tg_util as U

ACCESS_ENUM = ['full_text', 'abstract_only', 'metadata_only', 'unread', 'access_failed', 'missing']
ACCESS_RANK = {'full_text': 0, 'abstract_only': 1, 'metadata_only': 2, 'unread': 3, 'missing': 4, 'access_failed': 5}
ACADEMIC_KINDS = {'journal', 'review', 'article', 'research_article', 'preprint', 'book', 'chapter', 'conference',
                  'proceedings', 'thesis', 'report', 'standard', 'monograph', 'dataset'}
NONACADEMIC_KINDS = {'note', 'reading_note', 'webpage', 'blog', 'news', 'slides', 'forum', 'wiki', 'manual_note'}

_ACCESS_MAP = {
    'full': 'full_text', 'fulltext': 'full_text', 'full_text': 'full_text', 'read': 'full_text', 'open': 'full_text',
    'abstract': 'abstract_only', 'abstract_only': 'abstract_only', 'only_abstract': 'abstract_only',
    'metadata': 'metadata_only', 'metadata_only': 'metadata_only', 'title_only': 'metadata_only', 'toc': 'metadata_only',
    'failed': 'access_failed', 'access_failed': 'access_failed', 'error': 'access_failed', 'blocked': 'access_failed',
    'paywalled': 'access_failed', 'missing': 'missing', 'absent': 'missing', 'not_provided': 'missing',
    'unread': 'unread', 'not_read': 'unread', 'to_read': 'unread',
}


def norm_access(value, has_text=False):
    raw = str(value or '').strip().lower().replace('-', '_').replace(' ', '_')
    inferred = False
    if raw in _ACCESS_MAP:
        access = _ACCESS_MAP[raw]
    else:
        inferred = True
        access = 'full_text' if has_text else 'metadata_only'
    return access, inferred


def _cards_dirs(base):
    dirs = []
    for name in ('source-cards', 'source_cards', 'cards', 'sources'):
        d = base / name
        if d.is_dir():
            dirs.append(d)
    dirs.append(base)
    return dirs


def _load_card(base, sid, card_ref, diagnostics):
    cands = []
    if isinstance(card_ref, str) and card_ref:
        for d in _cards_dirs(base):
            cands.append(d / card_ref)
    for d in _cards_dirs(base):
        for ext in ('.json', '.md', '.txt'):
            cands.append(d / (sid + ext))
    for cand in cands:
        if cand.is_file():
            if cand.suffix.lower() == '.json':
                try:
                    obj = U.read_json(cand, 'source_card')
                except U.GlossaryError as e:
                    diagnostics.append('source %s: %s' % (sid, e.message))
                    return {}
                return obj if isinstance(obj, dict) else {}
            try:
                return {'text': cand.read_text(encoding='utf-8-sig')}
            except UnicodeDecodeError:
                diagnostics.append('source %s: card is not UTF-8 (%s)' % (sid, cand.name))
                return {}
    if isinstance(card_ref, str) and card_ref:
        diagnostics.append('source %s: card file not found: %s' % (sid, Path(card_ref).name))
    return {}


def _load_sources_index(case, base, diagnostics):
    v = U.first(case, ['sources', 'source_index', 'source_cards', 'source-list'])
    raw = None
    if isinstance(v, (dict, list)):
        raw = v
    elif isinstance(v, str):
        p = base / v
        if p.is_file():
            raw = U.read_json(p, 'sources')
        else:
            diagnostics.append('sources: referenced file not found: %s' % Path(v).name)
    else:
        for fn in ('sources.json', 'source-index.json', 'sources/index.json'):
            p = base / fn
            if p.is_file():
                raw = U.read_json(p, 'sources')
                break
    if raw is None:
        diagnostics.append('sources: not provided; treated as empty')
        return []
    if isinstance(raw, dict):
        items = []
        for k, val in raw.items():
            if isinstance(val, dict):
                vv = dict(val)
                vv.setdefault('id', k)
                items.append(vv)
            else:
                items.append({'id': k, 'title': str(val)})
        raw = items
    out = []
    for i, item in enumerate(U.as_list(raw)):
        if isinstance(item, str):
            entry = {'id': item}
        elif isinstance(item, dict):
            entry = dict(item)
        else:
            diagnostics.append('sources[%d]: unrecognized entry ignored' % i)
            continue
        sid = str(U.first(entry, ['id', 'source_id', 'sid', 'key']) or ('S%d' % (i + 1)))
        card_ref = U.first(entry, ['card', 'card_path', 'card_file', 'file', 'path'])
        card = _load_card(base, sid, card_ref, diagnostics)
        merged = dict(card)
        for k, val in entry.items():
            if val not in (None, ''):
                merged[k] = val
        merged['id'] = sid
        out.append(merged)
    return out


def _sections(entry):
    secs = U.first(entry, ['sections', 'segments', 'paragraphs'])
    out = []
    if isinstance(secs, list) and secs:
        for i, s in enumerate(secs):
            if isinstance(s, dict):
                loc = str(U.first(s, ['locator', 'id', 'label', 'heading', 'section']) or ('sec%d' % (i + 1)))
                txt = str(U.first(s, ['text', 'content', 'body', 'paragraph']) or '')
            else:
                loc = 'sec%d' % (i + 1)
                txt = str(s or '')
            if txt.strip():
                out.append((loc, txt))
        return out
    txt = U.first(entry, ['text', 'content', 'body', 'fulltext', 'full_text'])
    if not txt:
        ab = U.first(entry, ['abstract', 'summary'])
        if ab:
            return [('Abstract', str(ab))]
        return []
    txt = str(txt).replace('\r\n', '\n')
    lines = txt.split('\n')
    if any(re.match(r'^#{1,4}\s+\S', ln.strip()) for ln in lines):
        label = 'Body'
        buf = []
        for ln in lines:
            m = re.match(r'^#{1,4}\s+(.+?)\s*$', ln.strip())
            if m:
                if buf:
                    out.append((label, '\n'.join(buf).strip()))
                label = m.group(1)
                buf = []
            elif ln.strip():
                buf.append(ln)
        if buf:
            out.append((label, '\n'.join(buf).strip()))
        return [(l, t) for l, t in out if t]
    blocks = [b.strip() for b in re.split(r'\n\s*\n', txt) if b.strip()]
    for i, b in enumerate(blocks):
        out.append(('para%d' % (i + 1), re.sub(r'\s*\n\s*', ' ', b)))
    return out


def _kind(entry):
    raw = str(U.first(entry, ['kind', 'type', 'doc_type', 'category']) or '').strip().lower().replace('-', '_').replace(' ', '_')
    if raw in ACADEMIC_KINDS or raw in NONACADEMIC_KINDS:
        return raw
    prov = str(U.first(entry, ['provenance', 'source_kind', 'origin']) or '').strip().lower()
    if prov in ('note', 'reading_note', 'blog', 'webpage', '旧笔记', '笔记'):
        return 'note'
    if U.first(entry, ['doi', 'journal', 'venue']):
        return 'journal'
    return 'article'


def _lang(entry, sections):
    raw = str(U.first(entry, ['language', 'lang']) or '').strip().lower()
    if raw.startswith('zh') or raw in ('cn', 'chinese', '中文'):
        return 'zh'
    if raw.startswith('en') or raw in ('english', '英文'):
        return 'en'
    blob = str(U.first(entry, ['title']) or '') + ' ' + ' '.join(t for _, t in sections)
    han = len(re.findall('[' + U.HAN + ']', blob))
    return 'zh' if han > max(4, len(blob) * 0.05) else ('en' if blob.strip() else 'unknown')


def _work_key(entry, sid):
    doi = str(U.first(entry, ['doi']) or '').strip().lower()
    doi = re.sub(r'^https?://(dx\.)?doi\.org/', '', doi)
    if doi:
        return 'doi:' + doi
    title = str(U.first(entry, ['title']) or '').strip().lower()
    if title:
        norm = re.sub('[^0-9a-z' + U.HAN + ']+', '', title)
        if len(norm) >= 8:
            return 'title:' + norm
    return 'id:' + sid


def canonical_source(ref, srcinfo):
    rid = srcinfo['route_to_work'].get(ref)
    if rid is None:
        return None, None
    return rid, srcinfo['by_id'][rid]


def normalize_sources(case, base, diagnostics):
    raw = _load_sources_index(case, base, diagnostics)
    entries = []
    seen = set()
    for e in raw:
        sid = str(e['id'])
        if sid in seen:
            diagnostics.append('sources: duplicate entry id %s ignored' % sid)
            continue
        seen.add(sid)
        sections = _sections(e)
        has_text = bool(sections)
        access, inferred = norm_access(U.first(e, ['access', 'access_status', 'status', 'read_status']), has_text)
        if access == 'full_text' and not has_text:
            access = 'unread'
            inferred = True
            diagnostics.append('source %s: marked full_text but no readable text; treated as unread' % sid)
        if access == 'abstract_only' and not has_text:
            ab = U.first(e, ['abstract'])
            if ab:
                sections = [('Abstract', str(ab))]
                has_text = True
            else:
                access = 'metadata_only'
                inferred = True
        kind = _kind(e)
        academic = kind in ACADEMIC_KINDS
        entries.append({
            'id': sid,
            'title': str(U.first(e, ['title', 'name']) or '').strip(),
            'authors': U.as_list(U.first(e, ['authors', 'author'])),
            'year': U.first(e, ['year', 'date']),
            'language': _lang(e, sections),
            'kind': kind,
            'academic': academic,
            'doi': str(U.first(e, ['doi']) or '').strip(),
            'url': str(U.first(e, ['url', 'link']) or '').strip(),
            'provenance': str(U.first(e, ['provenance', 'source_note', 'origin']) or '').strip(),
            'access': access,
            'access_inferred': inferred,
            'sections': sections,
            'text_all': '\n'.join(t for _, t in sections),
            'work_key': _work_key(e, sid),
        })
    groups = {}
    order = []
    for e in entries:
        k = e['work_key']
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(e)
    sources = []
    route_to_work = {}
    for k in order:
        grp = sorted(groups[k], key=lambda x: (ACCESS_RANK[x['access']], x['id']))
        primary = dict(grp[0])
        primary['routes'] = [{'id': o['id'], 'access': o['access'], 'url': o['url']} for o in grp[1:]]
        primary['raw_ids'] = [x['id'] for x in grp]
        sources.append(primary)
        for x in grp:
            route_to_work[x['id']] = primary['id']
    sources.sort(key=lambda s: s['id'])
    by_id = {s['id']: s for s in sources}
    for s in sources:
        if s['routes']:
            diagnostics.append('merged routes of %s: %s' % (s['id'], ', '.join(r['id'] for r in s['routes'])))
    return {
        'sources': sources,
        'by_id': by_id,
        'route_to_work': route_to_work,
        'raw_count': len(entries),
        'merged_routes': len(entries) - len(sources),
    }
