"""Directory tree rendering, deterministic search/QA, operation and recovery handling."""
import json
import re
from common import canonical_json, decode_text, nfkc, norm_key, sha256_bytes, tokenize, write_text

STOPWORDS = {'the', 'and', 'of', 'is', 'are', 'what', 'which', 'who', 'how', 'find', 'please', 'list', 'files', 'file', 'show', 'for', 'in', 'to', 'with', 'documents', 'document', 'any', 'there', 'about', 'does', 'do', 'where', 'can', 'we', 'you', 'on', 'by', 'or', 'be', 'from', 'this', 'that'}
STOP_CJK = {'哪些', '哪个', '什么', '文件', '是否', '关于', '一下', '请找', '请问', '材料', '里有', '里面', '的是', '有多', '多少', '如何', '怎么', '以及', '或者', '还是', '分别', '列出', '查找', '找到', '我们', '需要', '所有', '全部', '是谁', '在哪', '哪个', '检索', '搜索', '查询'}
CONTENT_EXTS = {'md', 'txt', 'text', 'csv', 'tsv', 'json', 'yaml', 'yml', 'tex', 'rst', 'log', 'py', 'r', 'm', 'sh', 'ipynb', 'jl', 'sql', 'js', 'ts', 'html', 'css', 'xml', 'bib', 'ini', 'cfg'}
CONTENT_CAP = 10000
CONTENT_WEIGHT = 0.5

def build_tree(plan, files, retention_rows, docs):
    doc_of = {}
    for d in docs:
        for fid in d['members']:
            doc_of[fid] = d['doc_id']
    ret_of = {r['doc_id']: r for r in retention_rows}
    paths = []
    for f in files:
        inf = plan['files'].get(f['file_id']) or {}
        if inf.get('stored'):
            paths.append((inf['target_path'], f))
    paths.sort(key=lambda x: x[0])
    dirs = set()
    for p, _f in paths:
        parts = p.split('/')
        for i in range(1, len(parts)):
            dirs.add('/'.join(parts[:i]))
    file_rows = []
    for p, f in paths:
        fid = f['file_id']
        d_id = doc_of.get(fid)
        rr = ret_of.get(d_id, {})
        vals = f.get('values') or {}
        file_rows.append({'path': p, 'file_id': fid, 'doc_id': d_id, 'sha256': f.get('sha256'), 'size_bytes': f.get('size_bytes'),
                          'doc_type': vals.get('doc_type'), 'access_scope': vals.get('access'), 'retention_until': rr.get('retain_until')})
    tree = {}
    for p, _f in paths:
        node = tree
        parts = p.split('/')
        for seg in parts[:-1]:
            node = node.setdefault(seg + '/', {})
        node[parts[-1]] = None
    lines = []
    def render(node, prefix):
        keys = sorted(node.keys())
        for i, k in enumerate(keys):
            last = i == len(keys) - 1
            lines.append(prefix + ('`-- ' if last else '|-- ') + k)
            if node[k] is not None:
                render(node[k], prefix + ('    ' if last else '|   '))
    render(tree, '')
    return {'template': plan['template'], 'directories': sorted(dirs), 'files': file_rows, 'tree_lines': lines}

def _doc_content(f, p):
    ctext = f.get('content_text')
    if ctext is not None:
        return ctext
    base = p.split('/')[-1] if p else ''
    ext = base.rsplit('.', 1)[1].lower() if '.' in base else ''
    if f.get('bytes_data') is not None:
        if f.get('source_kind') == 'inline' or ext in CONTENT_EXTS:
            return decode_text(f['bytes_data'], 20000)[0]
        return None
    ap = f.get('abs_path')
    if ap and (ext in CONTENT_EXTS or ext == ''):
        try:
            with open(ap, 'rb') as fh:
                return decode_text(fh.read(20000), 20000)[0]
        except OSError:
            return None
    return None

def doc_fields(doc, by_id, include_content=False):
    fields = []
    def add(name, text, weight):
        if text not in (None, ''):
            fields.append((name, nfkc(str(text)).lower(), weight))
    add('title', doc.get('title'), 3.0)
    add('doc_id', doc['doc_id'], 2.0)
    alias_ids = set()
    for c in doc.get('chain') or []:
        if isinstance(c, dict):
            alias_ids.update(c.get('alias_files') or [])
    lists = {'project': [], 'year': [], 'doc_type': [], 'instrument': [], 'authors': [], 'description': [], 'keywords': [], 'filename': [], 'path': []}
    for fid in doc.get('members', []):
        f = by_id.get(fid) or {}
        vals = f.get('values') or {}
        add('file_id', fid, 2.0)
        p = (f.get('path') or '').replace('\\', '/')
        if p:
            lists['path'].append(p)
            lists['filename'].append(p.split('/')[-1])
        if include_content and fid not in alias_ids:
            ctext = _doc_content(f, p)
            if ctext:
                add('content', ctext[:CONTENT_CAP], CONTENT_WEIGHT)
        for k in ('project', 'year', 'doc_type', 'instrument', 'authors', 'description', 'keywords'):
            v = vals.get(k)
            if isinstance(v, list):
                lists[k].extend(str(x) for x in v)
            elif v not in (None, ''):
                lists[k].append(str(v))
        for k, v in vals.items():
            if k in lists or k == 'title':
                continue
            add('meta.' + k, v if not isinstance(v, list) else ' '.join(map(str, v)), 1.5)
    weights = {'project': 2.5, 'year': 1.5, 'doc_type': 1.2, 'instrument': 2.5, 'authors': 1.8, 'description': 1.2, 'keywords': 2.5, 'filename': 2.0, 'path': 1.5}
    for k, lst in lists.items():
        if lst:
            add(k, ' '.join(sorted(set(lst))), weights[k])
    return fields

def search_docs(query_text, docs, by_id, limit=5, include_content=False):
    toks = [t for t in tokenize(query_text) if t not in STOPWORDS and t not in STOP_CJK]
    lowq = nfkc(query_text or '').lower()
    direct = set()
    for d in docs:
        if d['doc_id'].lower() in lowq:
            direct.add(d['doc_id'])
        for fid in d['members']:
            f = by_id.get(fid) or {}
            base = (f.get('path') or '').replace('\\', '/').split('/')[-1].lower()
            if re.search(r'(?<![a-z0-9])' + re.escape(fid.lower()) + r'(?![a-z0-9])', lowq) or (len(base) >= 5 and base in lowq):
                direct.add(d['doc_id'])
    results = []
    for d in docs:
        fields = doc_fields(d, by_id, include_content=include_content)
        score = 0.0
        matched, ev = [], []
        for t in toks:
            best_w, best_field = 0.0, None
            for fname, text, w in fields:
                if t in text and w > best_w:
                    best_w, best_field = w, fname
            if best_w > 0:
                score += best_w
                matched.append(t)
                ev.append({'token': t, 'field': best_field, 'weight': best_w})
        if d['doc_id'] in direct:
            score += 50.0
            matched.append('<direct_ref>')
        if score > 0:
            results.append({'doc_id': d['doc_id'], 'title': d.get('title'), 'score': round(score, 2), 'matched_tokens': matched, 'evidence': ev[:8]})
    results.sort(key=lambda r: (-r['score'], r['doc_id']))
    return results[:limit], toks

def build_index(docs, by_id, out_dir):
    terms = {}
    for d in docs:
        for fname, text, _w in doc_fields(d, by_id, include_content=True):
            for t in tokenize(text):
                terms.setdefault(t, set()).add(d['doc_id'])
    obj = {'schema': 'library-ingest.index.v1', 'doc_count': len(docs), 'term_count': len(terms),
           'terms': {t: sorted(v) for t, v in sorted(terms.items())}}
    text = json.dumps(obj, ensure_ascii=False, indent=2) + '\n'
    write_text(out_dir + '/index.json', text)
    return {'file': 'index.json', 'doc_count': len(docs), 'term_count': len(terms), 'sha256': sha256_bytes(text.encode('utf8'))}

SEARCH_STRONG = re.compile(r'^(?:请|帮我)?(?:检索|搜索|查找|全文检索|search|find|lookup|retrieve|grep|locate)(?![a-z])|关键词|关键字|keyword[s]?|提到|提及|mention(?:s|ed|ing)?(?![a-z])|grep', re.I)
STRUCTURAL_HINT = re.compile(r'版本|version|supersed|重复|副本|duplicate|冲突|同名|重名|collision|归档|archive|校验|保留|retention|过期|expire|恢复|recover|resume|缺失|找不到|跳过|missing|skipped|读取失败|无法读取', re.I)
QUOTED_SPAN = re.compile(r'“[^”]*”|"[^"]*"|' + chr(39) + '[^' + chr(39) + ']*' + chr(39) + r'|「[^」]*」|『[^』]*』|`[^`]*`')
SEARCH_PAYLOAD = re.compile(r'(?:关键词|关键字|keyword[s]?|提到|提及|mention(?:s|ed|ing)?(?: of)?(?![a-z])|grep|包含(?:关键词|关键字|单词|词语|文本)|contains? (?:the )?(?:keyword|word|text|string))[：: ]*.*$', re.I)
INVENTORY_Q = re.compile(r'^(?:请|帮我)?(?:列出|列一下|罗列|显示|展示|list|show)\s*(?:所有|全部|当前|现有|的|all|the)?\s*(?:的)?\s*(?:文件|文档|资料|files?|documents?)(?:清单|列表|目录|list)?\s*[?？。.!！]*$|^(?:一共|总共|共有)?(?:有)?(?:哪些|什么)\s*(?:文件|文档|资料)(?:清单|列表|目录)?\s*[?？。.!！]*$|^(?:全部|所有|当前)?(?:文件|文档|资料)(?:清单|列表|目录)\s*(?:是什么|有哪些|如何)?\s*[?？。.!！]*$', re.I)

def _strip_search_payload(text):
    s = QUOTED_SPAN.sub(' ', text or '')
    return SEARCH_PAYLOAD.sub(' ', s)

def _infer_kind(q):
    k = (q.get('kind') or '').lower().strip()
    if k:
        for kk, grp in (('version', 'versions'), ('diff', 'versions'), ('revis', 'versions'), ('dup', 'duplicates'), ('alias', 'duplicates'), ('access', 'access'), ('permission', 'access'), ('archive', 'archive'), ('checksum', 'archive'), ('integrity', 'archive'), ('manifest', 'archive'), ('verify', 'archive'), ('retention', 'retention'), ('expir', 'retention'), ('lifecycle', 'retention'), ('skip', 'skipped'), ('missing', 'skipped'), ('conflict', 'conflicts'), ('collision', 'conflicts'), ('clash', 'conflicts'), ('mismatch', 'conflicts'), ('recover', 'recovery'), ('search', 'search')):
            if kk in k:
                return grp
        if re.fullmatch(r'[a-z0-9_\- ]+', k) and not re.search(r'[\u4e00-\u9fff]', k):
            return 'search'
    t = q['text']
    ts = t.strip()
    if SEARCH_STRONG.search(ts):
        rest = _strip_search_payload(ts)
        if rest != ts or not STRUCTURAL_HINT.search(rest):
            return 'search'
    denied = re.search(r'无权限|权限不足|没有权限|没有[^，。？?]{0,8}权限|无[^，。？?]{0,4}权限|无法访问|无法读取|不能访问|不能读取|不可访问|no permission|permission denied|access denied|forbidden', t, re.I)
    scope = re.search(r'机密|受限|保密|密级|公开|public|restricted|confidential|private|sensitive|access|权限范围|访问范围', t, re.I)
    if denied and not scope:
        return 'skipped'
    if re.search(r'版本|version|supersed|替代|取代|最新|latest|修订|revision|变更历史|版本链|终稿|定稿|replac|revised', t, re.I):
        return 'versions'
    if re.search(r'重复|副本|duplicate|alias|相同内容|内容相同|内容一样|完全一致|哈希相同|哈希一致|同一内容|identical|内容一致|去重', t, re.I):
        return 'duplicates'
    if denied or re.search(r'机密|受限|权限|访问|保密|密级|confidential|restricted|access|permission|公开|public', t, re.I):
        return 'access'
    if re.search(r'归档|archive|checksum|校验|完整性|manifest', t, re.I):
        return 'archive'
    if re.search(r'保留|retention|过期|expire|到期|期限|retain', t, re.I):
        return 'retention'
    if re.search(r'恢复|续传|中断|先前进度|之前进度|上次进度|先前状态|之前状态|recovery|recover|resume|interrupted|prior state|previous state|checkpoint', t, re.I):
        return 'recovery'
    if re.search(r'冲突|同名|重名|名称相同|文件名相同|名字相同|内容不同|不同内容|collision|conflict|name clash|same name|hash mismatch|checksum mismatch|哈希不匹配|哈希不符|哈希不一致|校验不匹配|校验不符|mismatch', t, re.I):
        return 'conflicts'
    if re.search(r'缺失|找不到|缺少|跳过|无法读取|读取失败|上传失败|未完成|missing|not found|skipped|unreadable|failed|incomplete', t, re.I):
        return 'skipped'
    if INVENTORY_Q.match(ts):
        return 'inventory'
    return 'search'


def _basename(path, fid):
    if path:
        return path.replace('\\', '/').split('/')[-1]
    return fid

def answer_queries(model, ctx, out_dir, issues):
    by_id = ctx['by_id']
    docs = ctx['docs']
    ret = ctx['retention']
    archive = ctx['archive']
    dups = ctx['duplicates']
    ret_of = {r['doc_id']: r for r in ret}
    results = []
    for i, q in enumerate(model.get('queries', []), 1):
        qid = q.get('id') or ('Q%02d' % i)
        text = q['text']
        kind = _infer_kind(q)
        hits, toks = search_docs(text, docs, by_id, include_content=(kind == 'search'))
        hit_ids = [h['doc_id'] for h in hits]
        res = {'query_id': qid, 'query': text, 'kind': kind, 'status': 'answered', 'answer': '', 'matches': hits}
        if kind == 'duplicates':
            if hit_ids:
                filtered = [g for g in dups if g['doc_id'] in hit_ids]
                if filtered:
                    groups, scope = filtered, '相关文档范围内'
                else:
                    groups, scope = dups, '相关文档未发现重复，全库范围内'
            else:
                groups, scope = dups, '全库范围内'
            detail = [{'group_id': g['group_id'], 'doc_id': g['doc_id'], 'sha256': g['sha256'], 'size_bytes': g['size_bytes'],
                       'primary_file': g['primary_file'], 'alias_files': g['alias_files'], 'alias_names': g['alias_names'], 'reason': g['reason']} for g in groups]
            res['details'] = {'groups': detail, 'total_groups': len(detail), 'scope': scope}
            if detail:
                lines = ['%s按内容 SHA-256 判定发现 %d 组重复文件（共 %d 个别名副本）：' % (scope, len(detail), sum(len(g['alias_files']) for g in detail))]
                for g in detail:
                    lines.append('- %s 与 %s 内容相同（文档 %s）' % (g['primary_file'], ', '.join(g['alias_names']), g['doc_id']))
                res['answer'] = ' '.join(lines)
            else:
                res['answer'] = '%s未发现内容哈希相同的重复文件（按 SHA-256 检查，不以文件名判断）。' % scope
        elif kind == 'versions':
            multi = [d for d in docs if d['version_count'] > 1]
            target = [d for d in multi if d['doc_id'] in hit_ids] if hit_ids else multi
            if not target and hit_ids:
                target = [d for d in docs if d['doc_id'] in hit_ids]
            latest_only = bool(re.search(r'最新|latest|当前版本|current version|终稿|定稿|final version', text, re.I))
            detail = []
            for d in target:
                chain = []
                for c in d['chain']:
                    f = by_id.get(c['primary_file']) or {}
                    diff = c.get('diff_from_previous') or {}
                    chain.append({'version_index': c['version_index'], 'version_label': c['version_label'],
                                  'primary_file': c['primary_file'], 'name': _basename(f.get('path'), c['primary_file']),
                                  'file_ids': c['file_ids'], 'alias_files': c['alias_files'], 'sha256': c['sha256'],
                                  'is_latest': c['is_latest'], 'supersedes': c['supersedes'], 'superseded_by': c['superseded_by'],
                                  'diff': {k: diff.get(k) for k in ('available', 'lines_added', 'lines_removed', 'size_delta', 'similarity', 'changed', 'content_mode')} if diff else None,
                                  'evidence': c.get('evidence', [])})
                detail.append({'doc_id': d['doc_id'], 'title': d['title'], 'version_count': d['version_count'],
                               'alias_count': d['alias_count'], 'chain': chain, 'link_evidence': d.get('link_evidence', [])})
            res['details'] = {'documents': detail, 'latest_only': latest_only}
            lines = []
            for dd in detail:
                ch = dd['chain']
                if latest_only:
                    if ch:
                        last = ch[-1]
                        rep = ''
                        if last.get('supersedes'):
                            prev = [c for c in ch if c['primary_file'] == last['supersedes']]
                            rep = '，替代 %s' % (prev[0]['name'] if prev else last['supersedes'])
                        lines.append('%s（%s）最新版本为 %s（%s）%s' % (dd['doc_id'], dd['title'], last['name'], last['version_label'], rep))
                else:
                    seq = ' -> '.join('%s[%s]' % (c['name'], c['version_label']) for c in ch)
                    lines.append('%s（%s）共 %d 个版本: %s' % (dd['doc_id'], dd['title'], len(ch), seq))
            if not detail:
                res['status'] = 'not_found'
                res['answer'] = '未找到与查询相关的版本链记录。'
            else:
                res['answer'] = '；'.join(lines)
        elif kind == 'access':
            internal_public = bool(re.search(r'内部公开', text))
            neg_restricted = bool(re.search(r'非公开|不公开|不对外|未公开|不可公开|不能公开|禁止公开|不得公开|不是公开|不开放|内部受限', text))
            atext = re.sub(r'内部公开|非公开|不公开|不对外|未公开|不可公开|不能公开|禁止公开|不得公开|不是公开|不开放|内部受限', ' ', text)
            want_public = bool(re.search(r'公开|public', atext, re.I))
            want_restricted = neg_restricted or bool(re.search(r'机密|受限|保密|密级|confidential|restricted|private|敏感', atext, re.I))
            want_internal = internal_public or bool(re.search(r'内部|internal|组内|课题组', atext, re.I))
            if want_restricted:
                allowed = {'restricted', 'confidential'}
            elif want_internal and want_public:
                allowed = {'internal', 'public'}
            elif want_internal:
                allowed = {'internal'}
            elif want_public:
                allowed = {'public'}
            else:
                allowed = None
            rows = []
            for d in docs:
                r = ret_of.get(d['doc_id'])
                if not r:
                    continue
                scope = r.get('access_scope') or 'internal'
                if allowed is not None and scope not in allowed:
                    continue
                rows.append({'doc_id': d['doc_id'], 'title': d['title'], 'access_scope': scope, 'access_basis': r.get('access_basis'), 'files': d['members'], 'retain_until': r.get('retain_until')})
            flt = 'restricted' if allowed == {'restricted', 'confidential'} else ('internal' if allowed == {'internal'} else ('public' if allowed == {'public'} else 'all'))
            res['details'] = {'filter': flt, 'rows': rows}
            if rows:
                res['answer'] = '权限范围内共有 %d 个文档: %s' % (len(rows), '；'.join('%s（%s）权限为 %s' % (r['title'], r['doc_id'], r['access_scope']) for r in rows))
            else:
                res['answer'] = '未找到符合权限筛选条件的文档。'
                res['status'] = 'not_found' if flt != 'all' else 'answered'
        elif kind == 'archive':
            res['details'] = {k: archive.get(k) for k in ('manifest_file', 'checksums_file', 'archive_file', 'entries_count', 'total_bytes', 'manifest_sha256', 'checksums_sha256', 'tar_sha256', 'tar_size_bytes')}
            res['answer'] = '归档清单含 %d 个文件、共 %d 字节；manifest_sha256=%s；checksums_sha256=%s；%s' % (
                archive.get('entries_count', 0), archive.get('total_bytes', 0), archive.get('manifest_sha256'), archive.get('checksums_sha256'),
                ('archive.tar sha256=%s' % archive.get('tar_sha256')) if archive.get('tar_sha256') else ('tar 未生成: ' + '; '.join(archive.get('notes', []))))
        elif kind == 'skipped':
            rows = ctx.get('skipped') or []
            focus = bool(re.search(r'缺失|找不到|缺少|无法读取|读取失败|无法访问|missing|not found|unreadable|failed', text, re.I))
            non_alias = [r for r in rows if r.get('reason') != 'alias_of_primary']
            alias_rows = [r for r in rows if r.get('reason') == 'alias_of_primary']
            show = non_alias if focus else rows
            res['details'] = {'total': len(rows), 'shown': len(show), 'alias_suppressed': len(alias_rows), 'rows': show}
            if show:
                res['answer'] = '共有 %d 条跳过/异常记录: %s' % (len(show), '；'.join('%s（%s，原因 %s）' % (r.get('file_id'), r.get('source_path'), r.get('reason')) for r in show))
            elif focus and alias_rows:
                res['answer'] = '没有缺失或无法读取的文件；另有 %d 个别名副本已按内容去重跳过（不视为缺失）。' % len(alias_rows)
            elif focus:
                res['answer'] = '没有缺失、哈希不符或无法读取的文件，skipped 中无异常记录。'
            else:
                res['answer'] = '没有缺失、哈希不符或无法读取的文件，skipped 记录为空。'
        elif kind == 'conflicts':
            rows = ctx.get('conflicts') or []
            res['details'] = {'total': len(rows), 'open': sum(1 for c in rows if c.get('status') != 'resolved'), 'rows': rows}
            if rows:
                res['answer'] = '共有 %d 条冲突记录（未解决 %d）: %s' % (len(rows), res['details']['open'],
                    '；'.join('%s（%s，状态 %s）' % (c.get('type'), c.get('target_path') or ','.join(c.get('file_ids', [])), c.get('status')) for c in rows))
            else:
                res['answer'] = '没有冲突记录（未发现同名不同内容的目标路径碰撞或声明哈希不符）。'
        elif kind == 'recovery':
            acts = ctx.get('state_actions') or []
            res['details'] = {'total': len(acts), 'rows': acts}
            if acts:
                res['answer'] = '先前进度共 %d 条记录: %s' % (len(acts), '；'.join('%s %s -> %s' % (a.get('file_id') or a.get('ref'), a.get('action'), a.get('current_state')) for a in acts))
            else:
                res['answer'] = 'case 未提供可匹配的先前进度记录，无恢复动作。'
        elif kind == 'retention':
            want_expired = bool(re.search(r'过期|expire|到期|超期', text, re.I))
            rows = [r for r in ret if (r.get('expired') is True)] if want_expired else ret
            res['details'] = {'filter': 'expired' if want_expired else 'all', 'rows': rows}
            if rows:
                res['answer'] = '；'.join('%s（%s）保留至 %s，状态 %s，权限 %s' % (r['title'], r['doc_id'], r.get('retain_until'), r.get('status'), r.get('access_scope')) for r in rows)
            else:
                res['answer'] = '没有符合条件（%s）的保留记录。' % ('已过期' if want_expired else '全部')
                res['status'] = 'answered'
        elif kind == 'inventory':
            files = ctx.get('files') or []
            plan_files = (ctx.get('plan') or {}).get('files') or {}
            rows = []
            for f in files:
                inf = plan_files.get(f['file_id']) or {}
                rows.append({'file_id': f['file_id'], 'source_path': f.get('path'), 'status': f.get('status'),
                             'archive_path': inf.get('target_path') if inf.get('stored') else None,
                             'sha256': f.get('sha256'), 'size_bytes': f.get('size_bytes')})
            res['details'] = {'total': len(rows), 'stored': sum(1 for r in rows if r['archive_path']), 'rows': rows}
            if rows:
                res['answer'] = '共有 %d 个输入文件，归档 %d 个: %s' % (len(rows), res['details']['stored'], '；'.join('%s（%s）' % (r['source_path'], r['archive_path'] or r['status']) for r in rows))
            else:
                res['status'] = 'not_found'
                res['answer'] = '没有可列出的输入文件。'
        else:
            if hits:
                res['answer'] = '匹配到 %d 个文档，最相关: %s（%s，得分 %s，命中字段: %s）。' % (
                    len(hits), hits[0]['title'], hits[0]['doc_id'], hits[0]['score'], ', '.join(sorted({e['field'] for e in hits[0]['evidence']})) or 'direct_ref')
                res['details'] = {'searched_docs': len(docs), 'tokens': toks}
            else:
                res['status'] = 'not_found'
                res['answer'] = '未找到与查询匹配的文档（检索了 %d 个文档、关键词 %s）；保持空结果，不补造内容。' % (len(docs), toks)
                res['details'] = {'searched_docs': len(docs), 'tokens': toks}
        results.append(res)
    return results

def _resolve_state_refs(ref, files):
    if ref is None:
        return []
    t = str(ref).strip().lower().replace('\\', '/')
    out = set()
    for f in files:
        fid = f['file_id'].lower()
        p = (f.get('path') or '').replace('\\', '/').lower()
        base = p.split('/')[-1] if p else ''
        stem = base.rsplit('.', 1)[0] if '.' in base else base
        if t == fid or (f.get('id_hint') and t == str(f['id_hint']).lower()) or (p and (t == p or t == base or t == stem)):
            out.add(f['file_id'])
    if not out:
        nk = norm_key(ref)
        if nk:
            for f in files:
                if nk in (norm_key(f['file_id']), norm_key(f.get('path') or ''), norm_key((f.get('path') or '').replace('\\', '/').split('/')[-1])):
                    out.add(f['file_id'])
    return sorted(out)

STATE_ALIASES = {'已完成': 'complete', '完成': 'complete', '已归档': 'archived', '已验证': 'verified', '成功': 'success',
                 '待处理': 'pending', '进行中': 'in_progress', '未完成': 'incomplete', '失败': 'failed', '错误': 'error',
                 '中断': 'interrupted', '上传中': 'uploading', '部分完成': 'partial', '已跳过': 'skipped', '已上传': 'complete',
                 '待上传': 'pending', '处理中': 'in_progress', '未处理': 'pending'}

def process_state(model, by_id, issues):
    actions, seen = [], set()
    for ent in model.get('state', []):
        ref = ent.get('ref')
        sha = ent.get('sha256')
        st = (ent.get('status') or 'unknown')
        st = STATE_ALIASES.get(st, STATE_ALIASES.get(st.lower(), st.lower()))
        fids = _resolve_state_refs(ref, model['files'])
        key = (tuple(fids), st, sha)
        if key in seen:
            continue
        seen.add(key)
        if not fids:
            actions.append({'ref': ref, 'file_id': None, 'previous_state': st, 'action': 'unresolved_state_entry', 'current_state': 'unmatched', 'detail': 'prior state reference did not match any input file'})
            if ref:
                issues.append({'code': 'state_entry_unresolved', 'scope': str(ref), 'detail': 'prior state entry did not match any input file', 'severity': 'warn'})
            continue
        for fid in fids:
            f = by_id[fid]
            status = f.get('status')
            cur_sha = f.get('sha256')
            base = {'ref': ref, 'file_id': fid, 'previous_state': st}
            if st in ('complete', 'completed', 'done', 'ingested', 'archived', 'ok', 'verified', 'success'):
                if status == 'verified' and (not sha or sha == cur_sha):
                    actions.append(dict(base, action='confirmed_existing', current_state='verified', detail='prior state indicates completion and content hash is consistent'))
                elif status == 'verified' and sha and sha != cur_sha:
                    actions.append(dict(base, action='content_changed', current_state='conflict', detail='prior sha256 differs from current content; current content kept, no overwrite'))
                    issues.append({'code': 'content_changed_vs_state', 'scope': fid, 'detail': 'prior state hash differs from current content; flagged for review', 'severity': 'warn'})
                else:
                    actions.append(dict(base, action='prior_complete_but_source_' + str(status), current_state=status, detail='prior state claims completion but current source cannot be verified: ' + str(f.get('status_reason') or status)))
                    issues.append({'code': 'state_inconsistent_with_source', 'scope': fid, 'detail': 'prior state says complete but current status is ' + str(status), 'severity': 'warn'})
            elif st in ('pending', 'in_progress', 'partial', 'interrupted', 'uploading', 'failed', 'error', 'incomplete', 'queued', 'resumable'):
                if status == 'verified':
                    actions.append(dict(base, action='recovered_incomplete', current_state='verified', detail='incomplete prior transfer now verified by content hash; ingested'))
                else:
                    actions.append(dict(base, action='still_incomplete', current_state=status, detail='source still unavailable (' + str(f.get('status_reason') or status) + '); not marked complete'))
                    issues.append({'code': 'recovery_still_incomplete', 'scope': fid, 'detail': 'prior incomplete entry remains unresolved: ' + str(f.get('status_reason') or status), 'severity': 'warn'})
            else:
                actions.append(dict(base, action='state_acknowledged', current_state=status, detail='unrecognized prior status %r; current content hash is authoritative' % st))
    return actions

def verify_archive_integrity(archive):
    entries = archive.get('entries', [])
    paths = [e.get('archive_path') for e in entries]
    checks = [
        {'check': 'archive_paths_unique', 'ok': len(paths) == len(set(paths))},
        {'check': 'archive_paths_sorted', 'ok': paths == sorted(paths)},
        {'check': 'archive_sha256_format', 'ok': all(isinstance(e.get('sha256'), str) and len(e['sha256']) == 64 for e in entries)},
    ]
    text = ''.join('%s  %s\n' % (e.get('sha256'), e.get('archive_path')) for e in entries)
    checks.append({'check': 'checksums_sha256_match', 'ok': sha256_bytes(text.encode('utf8')) == archive.get('checksums_sha256')})
    checks.append({'check': 'manifest_sha256_present', 'ok': isinstance(archive.get('manifest_sha256'), str) and len(archive.get('manifest_sha256')) == 64})
    return {'ok': all(c['ok'] for c in checks), 'checks': checks}

def run_operations(model, ctx, state_actions, issues):
    files = ctx['files']
    docs = ctx['docs']
    archive = ctx['archive']
    queries = ctx.get('query_results', [])
    search_index = ctx.get('search_index')
    executed = []
    for i, op in enumerate(model.get('operations', []), 1):
        raw = op.get('op') or ''
        name = re.sub(r'[^a-z0-9]+', '_', raw.lower()).strip('_')
        if not name and raw:
            for kw, alias in (('恢复', 'recover_incomplete'), ('续传', 'recover_incomplete'), ('索引', 'repair_index'), ('校验', 'verify_archive'), ('验证', 'verify_archive'), ('完整性', 'verify_archive'), ('归档', 'archive'), ('去重', 'dedupe'), ('重复', 'find_duplicates'), ('版本', 'link_versions'), ('差异', 'link_versions'), ('检索', 'search'), ('查询', 'answer_queries'), ('入库', 'ingest'), ('整理', 'organize'), ('导入', 'ingest')):
                if kw in raw:
                    name = alias
                    break
        rec = {'index': i, 'op': raw, 'args': op.get('args') or {}, 'status': 'ok', 'detail': ''}
        if name in ('ingest', 'import', 'upload', 'organize', 'process', 'ingest_files', 'import_files', 'library_ingest', 'ingest_library', 'ingest_file', 'ingest_document', 'organize_files', 'organize_library', 'process_files', 'import_library', 'upload_files'):
            verified = sum(1 for f in files if f.get('status') == 'verified')
            stored = sum(1 for f in files if (ctx['plan']['files'].get(f['file_id']) or {}).get('stored'))
            aliases = sum(d['alias_count'] for d in docs)
            others = len(files) - verified
            rec['detail'] = 'ingested %d verified files (%d stored, %d aliases); %d missing/conflict files recorded' % (verified, stored, aliases, others)
        elif name in ('index', 'rebuild_index', 'build_index', 'reindex', 'search_index', 'repair_index', 'repair', 'rebuild', 'restore_index', 'reindex_all', 'build_search_index', 'update_index', 'index_documents', 'index_files', 'rebuild_search_index', 'repair_search_index', 'regenerate_index', 'refresh_index', 'verify_index', 'maintain_index', 'reindex_documents', 'index_library'):
            if search_index:
                rec['detail'] = 'built search index %s with %d terms over %d documents (sha256=%s)' % (search_index['file'], search_index['term_count'], search_index['doc_count'], search_index['sha256'])
            else:
                rec['status'] = 'skipped'
                rec['detail'] = 'no index built'
        elif name in ('dedupe', 'dedup', 'duplicates', 'find_duplicates', 'find_duplicate_files', 'deduplicate', 'deduplicate_files', 'dedupe_files', 'detect_duplicates', 'group_duplicates', 'duplicate_check'):
            rec['detail'] = 'found %d duplicate groups by sha256' % len(ctx['duplicates'])
        elif name in ('version', 'versions', 'link_versions', 'version_chain', 'link_version', 'build_version_chain', 'detect_versions', 'compare_versions', 'diff_versions', 'version_detect'):
            multi = [d for d in docs if d['version_count'] > 1]
            links = sum(d['version_count'] - 1 for d in docs)
            rec['detail'] = 'reconstructed %d documents with %d version links' % (len(multi), links)
        elif name in ('archive', 'verify_archive', 'verify', 'checksum', 'validate_archive', 'integrity', 'check_archive', 'validate', 'integrity_check', 'verify_checksums', 'checksum_check', 'verify_checksum', 'verify_manifest', 'verify_integrity', 'check_checksums', 'check_integrity', 'create_archive', 'generate_manifest', 'manifest_check'):
            v = verify_archive_integrity(archive)
            rec['status'] = 'ok' if v['ok'] else 'failed'
            rec['detail'] = 'archive integrity self-check: %d/%d checks passed (entries=%d, manifest_sha256=%s)' % (sum(1 for c in v['checks'] if c['ok']), len(v['checks']), archive.get('entries_count', 0), archive.get('manifest_sha256'))
            rec['checks'] = v['checks']
        elif name in ('search', 'query', 'answer_queries', 'search_terms', 'find', 'lookup', 'search_documents', 'fulltext_search', 'full_text_search', 'search_queries', 'run_search', 'query_search', 'answer'):
            answered = sum(1 for q in queries if q.get('status') == 'answered')
            rec['detail'] = 'answered %d/%d queries (%d not_found)' % (answered, len(queries), len(queries) - answered)
        elif name in ('recover', 'resume', 'recovery', 'resume_incomplete', 'retry', 'recover_incomplete', 'resume_upload', 'resume_transfer', 'recover_state', 'resume_state', 'repair_state', 'restore_state', 'retry_failed', 'resume_index', 'recover_index'):
            cnt = {}
            for a in state_actions:
                cnt[a['action']] = cnt.get(a['action'], 0) + 1
            rec['detail'] = 'recovery pass over prior state: %d recovered, %d confirmed_existing, %d still_incomplete, %d other' % (cnt.get('recovered_incomplete', 0), cnt.get('confirmed_existing', 0), cnt.get('still_incomplete', 0), len(state_actions) - cnt.get('recovered_incomplete', 0) - cnt.get('confirmed_existing', 0) - cnt.get('still_incomplete', 0))
        else:
            rec['status'] = 'unsupported'
            rec['detail'] = 'operation %r is not implemented; left unmodified and reported' % raw
            issues.append({'code': 'operation_unsupported', 'scope': raw, 'detail': 'operation not implemented by library-ingest; reported as unsupported', 'severity': 'info'})
        executed.append(rec)
    return executed
