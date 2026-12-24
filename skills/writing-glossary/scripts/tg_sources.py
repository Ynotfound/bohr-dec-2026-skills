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
    'full_text_read': 'full_text', 'complete': 'full_text', 'available': 'full_text',
    'abstract': 'abstract_only', 'abstract_only': 'abstract_only', 'only_abstract': 'abstract_only',
    'abstract_level': 'abstract_only', 'abstract_text': 'abstract_only',
    'metadata': 'metadata_only', 'metadata_only': 'metadata_only', 'title_only': 'metadata_only', 'toc': 'metadata_only',
    'catalog_only': 'metadata_only',
    'failed': 'access_failed', 'access_failed': 'access_failed', 'error': 'access_failed', 'blocked': 'access_failed',
    'paywalled': 'access_failed', 'fetch_failed': 'access_failed', 'unavailable': 'access_failed',
    'missing': 'missing', 'absent': 'missing', 'not_provided': 'missing', 'not_included': 'missing',
    'unread': 'unread', 'not_read': 'unread', 'to_read': 'unread', 'not_consumed': 'unread',
}
_ACCESS_ZH = {
    '全文': 'full_text', '已读全文': 'full_text', '读取全文': 'full_text', '可读全文': 'full_text',
    '仅摘要': 'abstract_only', '只有摘要': 'abstract_only', '摘要': 'abstract_only', '仅摘要可用': 'abstract_only',
    '仅元数据': 'metadata_only', '元数据': 'metadata_only', '仅有元数据': 'metadata_only',
    '未读': 'unread', '尚未读取': 'unread',
    '未提供': 'missing', '缺失': 'missing', '未收录': 'missing',
    '获取失败': 'access_failed', '访问失败': 'access_failed', '全文获取失败': 'access_failed',
}


def norm_access(value, has_body=False, has_abstract=False):
    raw = str(value or '').strip()
    key = raw.lower().replace('-', '_').replace(' ', '_')
    if key in _ACCESS_MAP:
        return _ACCESS_MAP[key], False
    if raw in _ACCESS_ZH:
        return _ACCESS_ZH[raw], False
    inferred = True
    if has_body:
        return 'full_text', inferred
    if has_abstract:
        return 'abstract_only', inferred
    return 'metadata_only', inferred


def _cards_dirs(base):
    dirs = []
    for name in ('source-cards', 'source_cards', 'cards', 'sources'):
        d = base / name
        if d.is_dir():
            dirs.append(d)
    dirs.append(base)
    return dirs


CARD_SUFFIXES = ('.json', '.md', '.markdown', '.txt')
CARD_SKIP = ('readme', 'index', '_')


def _parse_card_markdown(raw):
    text = raw.lstrip('\ufeff')
    meta = {}
    body = text
    lines = text.splitlines()
    if lines and lines[0].strip() == '---':
        end = None
        for i in range(1, len(lines)):
            if lines[i].strip() in ('---', '...'):
                end = i
                break
        if end is not None:
            for ln in lines[1:end]:
                if ':' in ln and not ln.lstrip().startswith('#'):
                    k, v = ln.split(':', 1)
                    k = k.strip().lower().replace('-', '_')
                    v = v.strip().strip('"').strip("'")
                    if k and v:
                        meta[k] = v
            body = '\n'.join(lines[end + 1:])
    title = meta.get('title')
    kept = []
    for ln in body.splitlines():
        if title is None and ln.lstrip().startswith('# '):
            title = ln.lstrip()[2:].strip()
            continue
        kept.append(ln)
    out = dict(meta)
    if title:
        out['title'] = title
    out['text'] = '\n'.join(kept).strip()
    return out


def _read_card_file(cand, diagnostics, label):
    if cand.suffix.lower() == '.json':
        try:
            obj = U.read_json(cand, 'source_card')
        except U.GlossaryError as e:
            diagnostics.append('%s: %s' % (label, e.message))
            return None
        return obj
    try:
        raw = cand.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        diagnostics.append('%s: card is not UTF-8 (%s)' % (label, cand.name))
        return None
    if cand.suffix.lower() in ('.md', '.markdown'):
        return _parse_card_markdown(raw)
    return {'text': raw}


def _load_cards_dir(directory, diagnostics):
    out = []
    if not directory.is_dir():
        return out
    for cand in sorted(directory.iterdir(), key=lambda x: x.name.lower()):
        if not cand.is_file():
            continue
        low = cand.name.lower()
        if low.startswith(('readme', 'index', '_', '.')):
            continue
        if cand.suffix.lower() not in CARD_SUFFIXES:
            continue
        obj = _read_card_file(cand, diagnostics, 'card %s' % cand.name)
        if obj is None:
            continue
        items = []
        if isinstance(obj, list):
            items = [x for x in obj if isinstance(x, dict)]
        elif isinstance(obj, dict) and isinstance(U.first(obj, ['cards', 'sources', 'items', 'entries']), list) and not U.first(obj, ['text', 'abstract']):
            items = [x for x in U.first(obj, ['cards', 'sources', 'items', 'entries']) if isinstance(x, dict)]
        elif isinstance(obj, dict):
            items = [obj]
        for it in items:
            row = dict(it)
            sid = U.first(row, ['id', 'source_id', 'sourceId', 'sid', 'card_id', 'cardId'])
            if not sid:
                sid = cand.stem
            row['id'] = str(sid)
            out.append(row)
    return out


def _load_card(base, sid, card_ref, diagnostics):
    cands = []
    if isinstance(card_ref, str) and card_ref:
        for d in _cards_dirs(base):
            cands.append(d / card_ref)
    for d in _cards_dirs(base):
        for ext in ('.json', '.md', '.markdown', '.txt'):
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
                raw = cand.read_text(encoding='utf-8-sig')
                if cand.suffix.lower() in ('.md', '.markdown'):
                    return _parse_card_markdown(raw)
                return {'text': raw}
            except UnicodeDecodeError:
                diagnostics.append('source %s: card is not UTF-8 (%s)' % (sid, cand.name))
                return {}
    if isinstance(card_ref, str) and card_ref:
        diagnostics.append('source %s: card file not found: %s' % (sid, Path(card_ref).name))
    return {}


INDEX_KEYS = ['sources', 'source_index', 'sourceIndex', 'source-index', 'source_cards', 'sourceCards',
              'source-list', 'sourceList', 'sources_index', 'sourceListPath', 'sourcesPath',
              'sources_file', 'sourcesFile', 'sources_file_path', 'sourcesFilePath', 'source_file',
              'sourceFile', 'source_index_file', 'sourceIndexFile', 'source_list_file', 'sourceListFile']
WRAP_KEYS = ('items', 'sources', 'entries', 'cards', 'list', 'data', 'records')
CARD_REF_KEYS = ['card', 'card_ref', 'cardRef', 'card_path', 'cardPath', 'card_file', 'cardFile', 'file', 'file_path',
                 'filePath', 'filename', 'path', 'href', 'ref', 'local_path', 'source']
DESC_REF_KEYS = ('index', 'sources_file', 'sources_path', 'sourcesFile', 'sourcesPath', 'catalog', 'sources', 'path', 'file')
DESC_DIR_KEYS = ('cards_dir', 'cardsDir', 'cards_path', 'cardsPath', 'directory', 'dir', 'folder')
DESC_META_KEYS = {'note', 'notes', 'description', 'label', 'type', 'kind', 'role', 'id', 'name', 'title', 'format',
                  'source', 'usage', 'count', 'count_expected', 'language'}


def _looks_like_card(v):
    low = v.strip().lower()
    return low.endswith(CARD_SUFFIXES)


def _load_sources_descriptor(v, base, diagnostics):
    """Resolve a wrapper dict like {index: 'sources.json', cards_dir: 'source-cards'} or {cards: ['S1.md']}."""
    keys = set(str(k) for k in v.keys())
    if not keys or not keys <= (set(DESC_REF_KEYS) | set(DESC_DIR_KEYS) | {'cards'} | DESC_META_KEYS):
        return None
    hit = False
    for k in DESC_REF_KEYS:
        val = v.get(k)
        if isinstance(val, str) and val.strip():
            hit = True
            p = base / val.strip()
            if p.is_file():
                return U.read_json(p, 'sources')
            if p.is_dir():
                return _load_cards_dir(p, diagnostics)
    for k in DESC_DIR_KEYS + ('cards',):
        val = v.get(k)
        if isinstance(val, str) and val.strip():
            hit = True
            p = base / val.strip()
            if p.is_dir():
                return _load_cards_dir(p, diagnostics)
        elif isinstance(val, list) and val and all(isinstance(x, str) and _looks_like_card(x) for x in val):
            hit = True
            items = []
            for ref in val:
                card = _load_card(base, Path(ref).stem, ref, diagnostics)
                row = dict(card)
                row.setdefault('id', Path(ref).stem)
                items.append(row)
            return items
    if hit:
        diagnostics.append('sources: wrapper descriptor refers to missing index file or card directory')
        return []
    return None


def _load_sources_index(case, base, diagnostics):
    v = U.lookup(case, INDEX_KEYS)
    if isinstance(v, dict):
        ref = U.unwrap_ref(v)
        if ref is not None:
            v = ref
        else:
            desc = _load_sources_descriptor(v, base, diagnostics)
            if desc is not None:
                v = desc
    raw = None
    if isinstance(v, (dict, list)):
        raw = v
    elif isinstance(v, str) and v.strip():
        rel = v.strip()
        p = base / rel
        if p.is_file():
            raw = U.read_json(p, 'sources')
        elif p.is_dir():
            raw = _load_cards_dir(p, diagnostics)
        else:
            diagnostics.append('sources: referenced file not found: %s' % Path(rel).name)
    else:
        for fn in ('sources.json', 'source-index.json', 'source_index.json', 'sources/index.json',
                   'source-cards/index.json', 'index.json'):
            p = base / fn
            if p.is_file():
                raw = U.read_json(p, 'sources')
                break
    if raw is None:
        for dirname in ('source-cards', 'source_cards', 'cards'):
            d = base / dirname
            if d.is_dir():
                for cand in sorted(d.iterdir(), key=lambda x: x.name.lower()):
                    if cand.is_file() and cand.suffix.lower() in CARD_SUFFIXES and not cand.name.lower().startswith(('readme', 'index', '_')):
                        raw = _load_cards_dir(d, diagnostics)
                        break
            if raw is not None:
                break
    if raw is None:
        diagnostics.append('sources: not provided; treated as empty')
        return []
    if isinstance(raw, dict):
        untag = False
        for wk in WRAP_KEYS:
            if wk in raw and isinstance(raw[wk], (list, dict)) and not U.first(raw, ['text', 'abstract', 'title']):
                raw = raw[wk]
                untag = True
                break
        if not untag:
            items = []
            for k, val in raw.items():
                if isinstance(val, dict):
                    vv = dict(val)
                    vv.setdefault('id', k)
                    items.append(vv)
                elif isinstance(val, str) and _looks_like_card(val):
                    ref = U.unwrap_ref({'path': val}) or val
                    card = _load_card(base, str(k), ref, diagnostics)
                    row = dict(card)
                    row['id'] = str(k)
                    items.append(row)
                else:
                    items.append({'id': k, 'title': str(val)})
            raw = items
    out = []
    if isinstance(raw, list):
        raw = list(raw)
    else:
        raw = U.as_list(raw)
    for i, item in enumerate(raw):
        if isinstance(item, str):
            if _looks_like_card(item):
                sid = Path(item).stem
                card = _load_card(base, sid, item, diagnostics)
                row = dict(card)
                row['id'] = sid
                out.append(row)
            else:
                entry = {'id': item}
                sid = str(item or ('S%d' % (i + 1)))
                card = _load_card(base, sid, None, diagnostics)
                merged = dict(card)
                merged['id'] = sid
                out.append(merged)
            continue
        if not isinstance(item, dict):
            diagnostics.append('sources[%d]: unrecognized entry ignored' % i)
            continue
        entry = dict(item)
        ref = U.unwrap_ref(entry)
        if ref is not None:
            base_name = Path(ref).stem
            sid = str(U.first(entry, ['id', 'source_id', 'sourceId', 'sid', 'key']) or base_name or ('S%d' % (i + 1)))
            card = _load_card(base, sid, ref, diagnostics)
            row = dict(card)
            row['id'] = sid
            out.append(row)
            continue
        sid = str(U.first(entry, ['id', 'source_id', 'sourceId', 'sid', 'sourceID', 'source-id', 'key']) or ('S%d' % (i + 1)))
        card_ref = U.first(entry, CARD_REF_KEYS)
        if isinstance(card_ref, dict):
            card_ref = U.unwrap_ref(card_ref)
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
    if isinstance(secs, dict):
        secs = [{'locator': k, 'text': v} for k, v in secs.items()]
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
    txt = U.first(entry, ['text', 'content', 'body', 'fulltext', 'fullText', 'full_text', 'markdown'])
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
    raw = str(U.first(entry, ['kind', 'type', 'doc_type', 'category', 'source_type', 'sourceType']) or '').strip()
    low = raw.lower().replace('-', '_').replace(' ', '_')
    if low in ACADEMIC_KINDS or low in NONACADEMIC_KINDS:
        return low
    prov = str(U.first(entry, ['provenance', 'source_kind', 'origin', 'source_note']) or '').strip().lower()
    blob = low + ' ' + prov
    for hint in ('note', 'blog', 'web', 'news', 'slide', 'forum', 'wiki', 'manual', 'handout', 'lecture', 'tweet', '笔记', '博客', '网页', '讲义'):
        if hint in blob:
            return 'note'
    for hint in ('journal', 'review', 'article', 'paper', 'preprint', 'book', 'chapter', 'conference', 'proceeding',
                 'thesis', 'dissertation', 'report', 'standard', 'monograph', 'dataset', 'research', '期刊', '论文', '综述'):
        if hint in blob:
            return 'journal'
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
    wk = U.first(entry, ['work_key', 'workKey', 'work_id', 'workId', 'paper_id', 'paperId', 'canonical_work'])
    if wk not in (None, ''):
        return 'wk:' + str(wk).strip().lower()
    doi = str(U.first(entry, ['doi', 'DOI']) or '').strip().lower()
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
        body_raw = U.first(e, ['text', 'content', 'body', 'fulltext', 'fullText', 'full_text', 'markdown'])
        body_present = bool(body_raw and str(body_raw).strip())
        if not body_present:
            secs_val = U.first(e, ['sections', 'segments', 'paragraphs'])
            if isinstance(secs_val, dict):
                secs_val = list(secs_val.values())
            if isinstance(secs_val, list):
                for x in secs_val:
                    t = U.first(x, ['text', 'content', 'body', 'paragraph']) if isinstance(x, dict) else x
                    if t and str(t).strip():
                        body_present = True
                        break
        abs_raw = U.first(e, ['abstract', 'summary'])
        has_abstract = bool(abs_raw and str(abs_raw).strip())
        declared = U.first(e, ['access', 'access_status', 'accessStatus', 'read_status', 'readStatus',
                               'read_scope', 'readScope', 'access_scope', 'accessScope', 'scope', 'reading_status'])
        access, inferred = norm_access(declared, body_present, has_abstract)
        if access == 'full_text' and not body_present:
            if has_abstract:
                access = 'abstract_only'
                inferred = True
                diagnostics.append('source %s: marked full_text but only abstract readable; treated as abstract_only' % sid)
            else:
                access = 'unread'
                inferred = True
                diagnostics.append('source %s: marked full_text but no readable text; treated as unread' % sid)
        if access == 'abstract_only' and not has_abstract:
            access = 'metadata_only'
            inferred = True
            diagnostics.append('source %s: no abstract text available; treated as metadata_only' % sid)
        if access in ('full_text', 'abstract_only'):
            sections = _sections(e)
            if access == 'abstract_only' and has_abstract:
                sections = [('Abstract', str(abs_raw))]
            if access == 'full_text' and not sections:
                sections = [('Body', str(body_raw))] if body_present else []
        else:
            sections = []
        kind = _kind(e)
        academic = kind in ACADEMIC_KINDS
        title = str(U.first(e, ['title', 'name', 'heading']) or '').strip() or ('未命名来源 %s' % sid)
        aliases = []
        for ak in ('same_as', 'sameAs', 'duplicate_of', 'duplicateOf', 'canonical_source_id', 'canonicalSourceId',
                   'canonical', 'canonical_id', 'canonicalId', 'alias_of', 'aliasOf', 'merged_into', 'mergedInto',
                   'original_source_id', 'originalSourceId', 'replaces', 'replaced_id'):
            av = U.first(e, [ak])
            if av not in (None, ''):
                for x in U.as_list(av):
                    if isinstance(x, str) and x.strip():
                        aliases.append(x.strip())
        entries.append({
            'id': sid,
            'title': title,
            'authors': U.as_list(U.first(e, ['authors', 'author'])),
            'year': U.first(e, ['year', 'date', 'publication_year', 'pub_year']),
            'language': _lang(e, sections),
            'kind': kind,
            'academic': academic,
            'doi': str(U.first(e, ['doi', 'DOI']) or '').strip(),
            'url': str(U.first(e, ['url', 'link', 'href']) or '').strip(),
            'provenance': str(U.first(e, ['provenance', 'source_note', 'origin']) or '').strip(),
            'access': access,
            'access_inferred': inferred,
            'sections': sections,
            'text_all': '\n'.join(t for _, t in sections),
            'work_key': _work_key(e, sid),
            '_aliases': aliases,
        })
    by_id_raw = {e['id']: e for e in entries}
    for e in entries:
        for al in e.get('_aliases', []):
            target = by_id_raw.get(al)
            if target is not None and target is not e:
                e['work_key'] = target['work_key']
                break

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
    for s_item in sources:
        s_item.pop('_aliases', None)
    for e in entries:
        e.pop('_aliases', None)
    return {
        'sources': sources,
        'by_id': by_id,
        'route_to_work': route_to_work,
        'raw_count': len(entries),
        'merged_routes': len(entries) - len(sources),
    }
