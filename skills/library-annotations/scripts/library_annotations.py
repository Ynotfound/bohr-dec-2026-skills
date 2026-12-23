'''CLI and pipeline for the library-annotations skill.'''
import argparse
import json
import os
import sys

from la_common import (COLOR_HEX, DEFAULT_COLOR_MEANINGS, EXTRACTOR, VERSION, as_list, clean_ws, norm_key, pick, read_json_file, round6, sha256_file, sha256_text, truncate, write_json, write_text)
from la_extract import (CaseError, build_doc_lookup, extract_case, load_case, norm_type, parse_contract, parse_version_note_dict, parse_version_note_text, resolve_doc_ref)
from la_anchor import prepare_docs, resolve_all
from la_notes import build_links, build_notes, merge_versions, parse_provided_notes
from la_search import answer_queries, build_index
from la_verify import format_report, verify_artifacts, verify_result

RESTRICTED_MARKERS = ('confidential', 'restricted', 'private', 'secret', 'internal', 'embargo', '机密', '保密', '受限')
COPY_MARKERS = ('副本', '拷贝', '复制', 'copy', 'backup', '备份', 'duplicate', '(1)', '(2)')
CANONICAL_KEYS = ['case_id', 'schema', 'extractor', 'text_encoding', 'status', 'summary', 'documents', 'inventory', 'directory_tree', 'metadata_catalog', 'versions', 'duplicates', 'annotations', 'notes', 'merged_annotations', 'version_specific', 'links', 'link_summary', 'colors', 'types', 'index', 'query_results', 'queries', 'operations', 'recovery', 'change_log', 'skipped', 'conflicts', 'permissions', 'artifacts', 'archive', 'uncertainty', 'sources', 'warnings', 'contract']


def is_restricted(access):
    a = str(access or '').casefold()
    return any(m in a for m in RESTRICTED_MARKERS)


def is_copy_name(name):
    low = str(name or '').casefold()
    return any(m in low for m in COPY_MARKERS)


def doc_version_label(doc):
    v = doc.get('version')
    return str(v) if v not in (None, '') else ''


def build_version_info(docs, extracted):
    lookup = build_doc_lookup(docs)
    by_id = {d['id']: d for d in docs}
    order = [d['id'] for d in docs]
    rank = {did: i for i, did in enumerate(order)}
    warnings = []
    alias_edges = []
    newer_edges = []

    def res(ref):
        if ref is None:
            return None
        did, st = resolve_doc_ref(docs, lookup, ref)
        if did:
            return did
        s = str(ref).strip().lower()
        prefix = None
        inner = None
        for idx, d in enumerate(docs):
            for field in ('id', 'name', 'stem'):
                c = str(d.get(field) or '').strip().lower()
                if len(c) < 2:
                    continue
                if s.startswith(c) and (len(s) == len(c) or not s[len(c)].isalnum()):
                    cand = (len(c), -idx, d['id'])
                    if prefix is None or cand > prefix:
                        prefix = cand
                if c in s:
                    cand = (len(c), -idx, d['id'])
                    if inner is None or cand > inner:
                        inner = cand
        if prefix:
            return prefix[2]
        if inner:
            return inner[2]
        return None

    for d in docs:
        if d.get('alias_of_field'):
            t = res(d['alias_of_field'])
            if t and t != d['id']:
                alias_edges.append((d['id'], t, 'doc_field_alias_of'))
        for s in as_list(d.get('supersedes_field')):
            t = res(s)
            if t and t != d['id']:
                newer_edges.append((t, d['id'], 'doc_field_supersedes'))
    for vn in extracted.get('version_notes') or []:
        recs = []
        if vn.get('kind') == 'text':
            recs = parse_version_note_text(vn.get('text') or '')
        elif vn.get('kind') == 'dict':
            recs = parse_version_note_dict(vn.get('data') or {})
        for rec in recs:
            rel = rec.get('relation')
            if rel == 'replaces':
                new_id = res(rec.get('new'))
                old_id = res(rec.get('old'))
                if new_id and old_id and new_id != old_id:
                    newer_edges.append((old_id, new_id, 'version_note'))
                else:
                    warnings.append({'code': 'version_note_unresolved', 'detail': truncate(str(rec.get('text') or ''), 160)})
            elif rel == 'alias':
                a_id = res(rec.get('alias'))
                t_id = res(rec.get('target'))
                if a_id and t_id and a_id != t_id:
                    alias_edges.append((a_id, t_id, 'version_note'))
                else:
                    warnings.append({'code': 'alias_note_unresolved', 'detail': truncate(str(rec.get('text') or ''), 160)})
            elif rel == 'unparsed':
                warnings.append({'code': 'version_note_unparsed', 'detail': truncate(str(rec.get('text') or ''), 160)})
    for al in extracted.get('aliases') or []:
        a_id = res(al.get('alias'))
        t_id = res(al.get('target'))
        if a_id and t_id and a_id != t_id:
            alias_edges.append((a_id, t_id, 'alias_list'))
    amap = {}
    for a, t, src in alias_edges:
        slot = amap.setdefault(a, {'target': t, 'sources': []})
        if src not in slot['sources']:
            slot['sources'].append(src)
    final_alias = {}
    for a in sorted(amap, key=lambda x: rank[x]):
        seen = {a}
        cur = amap[a]['target']
        while cur in amap and cur not in seen:
            seen.add(cur)
            cur = amap[cur]['target']
        if cur in seen:
            warnings.append({'code': 'alias_cycle', 'detail': 'alias cycle at ' + a})
            continue
        final_alias[a] = {'target': cur, 'sources': sorted(set(amap[a]['sources']))}
    chain_parent = {}

    def cfind(x):
        chain_parent.setdefault(x, x)
        while chain_parent[x] != x:
            chain_parent[x] = chain_parent[chain_parent[x]]
            x = chain_parent[x]
        return x

    for o, n, s in newer_edges:
        if o in by_id and n in by_id:
            ro, rn = cfind(o), cfind(n)
            if ro != rn:
                if rank[ro] <= rank[rn]:
                    chain_parent[rn] = ro
                else:
                    chain_parent[ro] = rn

    def same_chain(a, b):
        return cfind(a) == cfind(b)

    sha_map = {}
    for d in docs:
        if d.get('sha256'):
            sha_map.setdefault(d['sha256'], []).append(d['id'])
    targets = {t for a, t, s in alias_edges}
    dup_sha = {}
    for sha in sorted(sha_map):
        ids = sha_map[sha]
        if len(ids) < 2:
            continue
        preferred = [i for i in ids if not is_copy_name(by_id[i]['name'])]
        pool = preferred or ids
        canon = sorted(pool, key=lambda i: (0 if i in targets else 1, len(by_id[i]['path']), by_id[i]['path'], rank[i]))[0]
        for i in ids:
            if i == canon:
                continue
            if same_chain(i, canon):
                warnings.append({'code': 'same_content_revision', 'detail': 'documents ' + i + ' and ' + canon + ' share content but are linked as versions; kept as versions'})
                continue
            dup_sha[i] = {'duplicate_of': canon, 'sha256': sha}
    dup_final = {}
    for i in sorted(dup_sha, key=lambda x: rank[x]):
        seen = {i}
        c = dup_sha[i]['duplicate_of']
        while c in dup_sha and c not in seen:
            seen.add(c)
            c = dup_sha[c]['duplicate_of']
        if c == i or c in seen:
            warnings.append({'code': 'duplicate_cycle', 'detail': 'duplicate cycle at ' + i})
            continue
        dup_final[i] = {'duplicate_of': c, 'sha256': dup_sha[i]['sha256']}
    removed = set(final_alias) | set(dup_final)
    real = [i for i in order if i not in removed]
    edges_real = [(o, n, s) for (o, n, s) in newer_edges if o in real and n in real and o != n]
    parent = {}
    for i in real:
        parent[i] = i

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for o, n, s in edges_real:
        ro, rn = find(o), find(n)
        if ro != rn:
            if rank[ro] <= rank[rn]:
                parent[rn] = ro
            else:
                parent[ro] = rn
    hint_first = {}
    for i in real:
        h = norm_key(by_id[i].get('group_hint') or '')
        if not h:
            continue
        if h in hint_first:
            ra, rb = find(hint_first[h]), find(i)
            if ra != rb:
                if rank[ra] <= rank[rb]:
                    parent[rb] = ra
                else:
                    parent[ra] = rb
        else:
            hint_first[h] = i
    comps = {}
    for i in real:
        comps.setdefault(find(i), []).append(i)
    recs = []
    for root in comps:
        nodes = set(comps[root])
        sedges = [(o, n, s) for (o, n, s) in edges_real if o in nodes and n in nodes]
        adj = {i: [] for i in sorted(nodes, key=lambda x: rank[x])}
        indeg = {i: 0 for i in adj}
        for o, n, s in sedges:
            if n not in adj[o]:
                adj[o].append(n)
                indeg[n] += 1
        avail = sorted([i for i in adj if indeg[i] == 0], key=lambda x: rank[x])
        seq = []
        while avail:
            cur = avail.pop(0)
            seq.append(cur)
            for nxt in sorted(adj[cur], key=lambda x: rank[x]):
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    avail.append(nxt)
            avail.sort(key=lambda x: rank[x])
        if len(seq) < len(nodes):
            warnings.append({'code': 'version_cycle', 'detail': 'cycle among versions; remaining documents ordered by position'})
            seq.extend(sorted([i for i in nodes if i not in seq], key=lambda x: rank[x]))
        hints = sorted({norm_key(by_id[i].get('group_hint') or '') for i in nodes} - {''})
        basis = 'version_relations' if sedges else ('group_hint' if hints and len(nodes) > 1 else 'standalone')
        ev = sorted({s for (o, n, s) in sedges} | ({'group_hint'} if basis == 'group_hint' else set()))
        recs.append({'versions': seq, 'canonical_doc': seq[-1], 'duplicates': [], 'evidence': ev, 'order_basis': basis})
    recs.sort(key=lambda r: rank[r['canonical_doc']])
    doc_to_rec = {}
    for rec in recs:
        for did in rec['versions']:
            doc_to_rec[did] = rec
    for a in sorted(final_alias, key=lambda x: rank[x]):
        fa = final_alias[a]
        t = fa['target']
        seen = set()
        while t in dup_final and t not in seen:
            seen.add(t)
            t = dup_final[t]['duplicate_of']
        rec = doc_to_rec.get(t)
        if rec is None:
            warnings.append({'code': 'alias_target_unresolved', 'detail': 'alias ' + a + ' target ' + t + ' is not an active document'})
            continue
        rec['duplicates'].append({'doc_id': a, 'duplicate_of': t, 'reason': 'alias:' + ','.join(fa['sources']), 'sha256': by_id[a].get('sha256'), 'identical_content': bool(by_id[a].get('sha256') and by_id[a].get('sha256') == by_id[t].get('sha256'))})
        for s in fa['sources']:
            if s not in rec['evidence']:
                rec['evidence'].append(s)
        doc_to_rec[a] = rec
    for i in sorted(dup_final, key=lambda x: rank[x]):
        if i in final_alias:
            continue
        di = dup_final[i]
        t = di['duplicate_of']
        rec = doc_to_rec.get(t)
        if rec is None:
            warnings.append({'code': 'duplicate_target_unresolved', 'detail': 'duplicate ' + i + ' target ' + t + ' is not an active document'})
            continue
        rec['duplicates'].append({'doc_id': i, 'duplicate_of': t, 'reason': 'identical_content_sha256', 'sha256': di['sha256'], 'identical_content': True})
        if 'identical_content_sha256' not in rec['evidence']:
            rec['evidence'].append('identical_content_sha256')
        doc_to_rec[i] = rec
    groups = {}
    doc_groups = {}
    for pos, rec in enumerate(recs):
        gid = 'VG-%02d' % (pos + 1)
        rec['duplicates'].sort(key=lambda d: rank.get(d['doc_id'], 0))
        rec['evidence'] = sorted(set(rec['evidence']))
        groups[gid] = {'group_id': gid, 'canonical_doc': rec['canonical_doc'], 'versions': rec['versions'], 'duplicates': rec['duplicates'], 'evidence': rec['evidence'], 'order_basis': rec['order_basis']}
        for did in rec['versions']:
            doc_groups[did] = gid
    for did, rec in doc_to_rec.items():
        for gid, g in groups.items():
            if g is rec:
                doc_groups[did] = gid
                break
    return {'groups': groups, 'doc_groups': doc_groups, 'alias_target': {a: final_alias[a]['target'] for a in final_alias}, 'warnings': warnings}


def build_versions_section(vi, docs, anns):
    by_id = {d['id']: d for d in docs}
    ann_by_doc = {}
    for a in anns:
        ann_by_doc.setdefault(a.get('doc_id'), []).append(a['id'])
    out_groups = []
    for gid, g in vi['groups'].items():
        if len(g['versions']) <= 1 and not g['duplicates']:
            continue
        vlist = []
        for pos, did in enumerate(g['versions']):
            d = by_id.get(did, {})
            vlist.append({'doc_id': did, 'path': d.get('path'), 'name': d.get('name'), 'version_label': doc_version_label(d) or None, 'position': pos + 1, 'role': 'canonical' if did == g['canonical_doc'] else 'older_version', 'sha256': d.get('sha256'), 'page_count': d.get('page_count'), 'annotation_ids': sorted(ann_by_doc.get(did, []))})
        dlist = []
        for dup in g['duplicates']:
            d = by_id.get(dup['doc_id'], {})
            dlist.append({'doc_id': dup['doc_id'], 'path': d.get('path'), 'duplicate_of': dup['duplicate_of'], 'reason': dup['reason'], 'sha256': dup.get('sha256'), 'identical_content': dup.get('identical_content'), 'role': 'alias_copy' if 'alias' in str(dup['reason']) else 'duplicate', 'annotation_ids': sorted(ann_by_doc.get(dup['doc_id'], []))})
        out_groups.append({'group_id': gid, 'canonical_doc': g['canonical_doc'], 'canonical_path': by_id.get(g['canonical_doc'], {}).get('path'), 'versions': vlist, 'duplicates': dlist, 'evidence': g['evidence'], 'order_basis': g['order_basis']})
    standalone = []
    for gid, g in vi['groups'].items():
        if len(g['versions']) == 1 and not g['duplicates']:
            standalone.extend(g['versions'])
    return {'policy': 'version chains come from replaces/supersedes relations, structured fields and content hashes; identical-content copies are duplicates, never new versions', 'groups': out_groups, 'standalone_documents': standalone, 'group_count': len(out_groups), 'multi_version_group_count': sum(1 for g in out_groups if len(g['versions']) > 1), 'duplicate_count': sum(len(g['duplicates']) for g in out_groups), 'warnings': vi.get('warnings') or []}


def build_public_documents(docs, doc_groups, alias_target):
    out = []
    for d in docs:
        meta = d.get('meta') or {}
        msrc = d.get('meta_sources') or {}
        title = None
        if meta.get('title'):
            title = str(meta.get('title'))
        elif d.get('name'):
            title = str(d.get('name'))
        access = str(d.get('access') or 'unspecified')
        out.append({
            'id': d['id'], 'path': d['path'], 'name': d['name'], 'title': title, 'doc_type': d.get('doc_type'),
            'content_origin': d.get('content_origin'), 'content_available': bool(d.get('content_available')),
            'page_count': d.get('page_count'), 'sha256': d.get('sha256'), 'declared_sha256': d.get('declared_sha256'), 'hash_status': d.get('hash_status'),
            'version': d.get('version'), 'version_label': doc_version_label(d), 'doc_group': doc_groups.get(d['id']),
            'access': access, 'restricted': is_restricted(access), 'alias_of': alias_target.get(d['id']),
            'metadata': {k: meta[k] for k in sorted(meta)}, 'metadata_sources': {k: msrc[k] for k in sorted(msrc) if k in msrc},
            'flags': list(d.get('flags') or []),
        })
    return out


def build_directory_tree(docs):
    root = {'name': '.', 'type': 'dir', 'children': []}

    def find_child(dirnode, name):
        for c in dirnode['children']:
            if c['name'] == name and c['type'] == 'dir':
                return c
        d = {'name': name, 'type': 'dir', 'children': []}
        dirnode['children'].append(d)
        return d

    for d in sorted(docs, key=lambda x: x['path']):
        parts = [p for p in str(d['path']).replace(chr(92), '/').split('/') if p]
        node = root
        for dirname in parts[:-1]:
            node = find_child(node, dirname)
        node['children'].append({'name': parts[-1] if parts else d['name'], 'type': 'file', 'doc_id': d['id'], 'page_count': d.get('page_count'), 'content_available': bool(d.get('content_available')), 'restricted': is_restricted(d.get('access'))})

    def sort_node(n):
        n['children'].sort(key=lambda c: (0 if c['type'] == 'dir' else 1, c['name']))
        for c in n['children']:
            if c['type'] == 'dir':
                sort_node(c)

    sort_node(root)
    return root


def build_metadata_catalog(docs):
    rows = []
    fields = set()
    for d in docs:
        meta = d.get('meta') or {}
        for k in sorted(meta):
            rows.append({'doc_id': d['id'], 'field': k, 'value': meta[k], 'source': (d.get('meta_sources') or {}).get(k)})
            fields.add(k)
    rows.sort(key=lambda r: (r['doc_id'], r['field']))
    by_doc = {}
    for r in rows:
        by_doc.setdefault(r['doc_id'], {})[r['field']] = r['value']
    return {'fields': sorted(fields), 'row_count': len(rows), 'rows': rows, 'by_document': by_doc}


def build_permissions(docs):
    restricted = []
    public = []
    for d in docs:
        if is_restricted(d.get('access')):
            restricted.append({'doc_id': d['id'], 'path': d['path'], 'access': str(d.get('access')), 'handling': 'metadata_only_not_exposed', 'content_exposed': False})
        else:
            public.append(d['id'])
    restricted.sort(key=lambda r: r['doc_id'])
    return {'policy': 'documents with confidential, restricted, private, internal or embargoed access are metadata-only; their content is never quoted in annotations, notes, links or query answers', 'restricted_documents': restricted, 'restricted_count': len(restricted), 'queryable_documents': public}


def build_colors_section(legend_colors, anns_pub):
    used = {}
    for a in anns_pub:
        cn = a.get('color_name') or 'unknown'
        slot = used.setdefault(cn, {'count': 0, 'ids': []})
        slot['count'] += 1
        slot['ids'].append(a['id'])
    names = set(legend_colors.keys()) | {a.get('color_name') for a in anns_pub if a.get('color_name')}
    palette = []
    for name in sorted(names, key=lambda s: (0 if s in legend_colors else 1, s)):
        meaning = legend_colors.get(name)
        msrc = 'case_legend' if name in legend_colors else 'builtin_default'
        if meaning is None:
            meaning = DEFAULT_COLOR_MEANINGS.get(name)
        palette.append({'color_name': name, 'hex': COLOR_HEX.get(name), 'meaning': meaning, 'meaning_source': msrc, 'annotation_count': used.get(name, {}).get('count', 0), 'annotation_ids': sorted(used.get(name, {}).get('ids', []))})
    unknown = [{'annotation_id': a['id'], 'color_raw': a.get('color_raw'), 'color_hex': a.get('color_hex'), 'color_name': a.get('color_name')} for a in anns_pub if not a.get('color_known')]
    return {'legend_from_case': bool(legend_colors), 'palette': palette, 'unknown_colors': unknown, 'unknown_color_count': len(unknown), 'defined_color_count': len(palette)}


def build_types_section(legend_types, anns_pub):
    used = {}
    for a in anns_pub:
        t = a.get('annotation_type') or 'other'
        slot = used.setdefault(t, {'count': 0, 'ids': [], 'statuses': {}})
        slot['count'] += 1
        slot['ids'].append(a['id'])
        st = a.get('type_status') or 'unknown'
        slot['statuses'][st] = slot['statuses'].get(st, 0) + 1
    taxonomy = []
    for t in sorted(used):
        taxonomy.append({'annotation_type': t, 'count': used[t]['count'], 'annotation_ids': sorted(used[t]['ids']), 'legend_meaning': legend_types.get(t), 'status_mix': {k: used[t]['statuses'][k] for k in sorted(used[t]['statuses'])}})
    unknown_raw = sorted({str(a.get('type_raw')) for a in anns_pub if a.get('type_status') == 'unknown'})
    return {'taxonomy': taxonomy, 'unknown_type_raw': unknown_raw, 'legend_types': {k: legend_types[k] for k in sorted(legend_types)}, 'mapped_count': sum(1 for a in anns_pub if a.get('type_status') == 'mapped'), 'unknown_count': sum(1 for a in anns_pub if a.get('type_status') == 'unknown'), 'missing_count': sum(1 for a in anns_pub if a.get('type_status') == 'missing')}


def build_public_annotations(anchored):
    out = []
    for a in anchored:
        an = a.get('anchor') or {}
        strict = {
            'page': an.get('page'), 'page_claimed': an.get('page_claimed'), 'page_basis': an.get('page_basis'),
            'page_corrected': bool(an.get('page_corrected')), 'block': an.get('block'), 'block_id': an.get('block_id'), 'block_column': an.get('block_column'),
            'char_start': an.get('char_start'), 'char_end': an.get('char_end'), 'line': an.get('line'), 'column': an.get('column'),
            'resolved_quote': an.get('resolved_quote'), 'match_mode': an.get('match_mode'), 'confidence': an.get('confidence', 0.0), 'verified': bool(an.get('verified')),
            'anchor_reason': an.get('anchor_reason'), 'selection': an.get('selection'), 'occurrences': an.get('occurrences'), 'similarity': an.get('similarity'),
            'anchor_sha256': an.get('anchor_sha256'),
        }
        out.append({
            'id': a.get('id'), 'doc_id': a.get('doc_id'), 'doc_ref': a.get('doc_ref'), 'doc_status': a.get('doc_status'),
            'type_raw': a.get('type_raw'), 'annotation_type': a.get('type'), 'type_status': a.get('type_status'),
            'color_raw': a.get('color_raw'), 'color_name': a.get('color_name'), 'color_hex': a.get('color_hex'), 'color_known': bool(a.get('color_known')),
            'color_meaning': a.get('meaning'), 'meaning_source': a.get('meaning_source'),
            'quote_raw': a.get('quote_raw'), 'comment': a.get('comment'),
            'resolved_quote': an.get('resolved_quote'), 'page': an.get('page'), 'page_claim': a.get('page_claim'), 'page_basis': a.get('page_basis'),
            'page_corrected': bool(an.get('page_corrected')), 'match_mode': an.get('match_mode'), 'confidence': an.get('confidence', 0.0), 'verified': bool(an.get('verified')),
            'char_start': an.get('char_start'), 'char_end': an.get('char_end'), 'line': an.get('line'), 'column': an.get('column'),
            'block': an.get('block'), 'block_column': an.get('block_column'), 'offset_claim': a.get('offset_claim'), 'bbox': a.get('bbox'),
            'tags': list(a.get('tags') or []), 'entities': list(a.get('entities') if a.get('entities') is not None else (a.get('declared_entities') or [])), 'declared_entities': list(a.get('declared_entities') or []),
            'author': a.get('author'), 'date': a.get('date'), 'ocr_confidence': a.get('ocr_confidence'), 'version_label': a.get('version_label'),
            'source_url': a.get('source_url'), 'origin': a.get('origin'), 'index': a.get('index'), 'flags': list(a.get('flags') or []),
            'anchor': strict, 'anchor_sha256': an.get('anchor_sha256'),
        })
    return out


def apply_version_result(notes, anns_pub, merge_res):
    fmap = merge_res.get('flags_map') or {}
    ann_notes = {}
    for n in notes:
        aid = n.get('annotation_id')
        if aid:
            ann_notes.setdefault(aid, []).append(n)
    merged_pub = []
    for m in merge_res.get('merged') or []:
        lid = m['logical_id']
        ann_ids = sorted(mem['annotation_id'] for mem in m['members'])
        nids = []
        for aid in ann_ids:
            for n in ann_notes.get(aid, []):
                n['logical_id'] = lid
                n['annotation_ids'] = sorted(set(n.get('annotation_ids') or []) | set(ann_ids))
                n['logical_members'] = ann_ids
                nids.append(n['id'])
        canon = m['canonical_annotation']
        canon_note = None
        if ann_notes.get(canon):
            canon_note = ann_notes[canon][0]['id']
        merged_pub.append({'logical_id': lid, 'group_id': m.get('group_id'), 'quote_key': m.get('quote_key'), 'canonical_annotation': canon, 'canonical_note': canon_note, 'annotation_ids': ann_ids, 'note_ids': sorted(nids), 'members': m.get('members'), 'conflict': m.get('conflict')})
    for aid, fl in fmap.items():
        for n in ann_notes.get(aid, []):
            for f in fl:
                if f not in n.get('flags', []):
                    n.setdefault('flags', []).append(f)
        for a in anns_pub:
            if a.get('id') == aid:
                for f in fl:
                    if f not in a['flags']:
                        a['flags'].append(f)
    for n in notes:
        if 'logical_id' not in n:
            n['logical_id'] = None
        if 'logical_members' not in n:
            n['logical_members'] = list(n.get('annotation_ids') or [])
    return merged_pub


DESTRUCTIVE_HINTS = ('delete', 'remove', 'purge', 'drop', 'erase', 'destroy', 'overwrite', 'reset')
EXTERNAL_HINTS = ('publish', 'upload', 'sync', 'share', 'email', 'send', 'post', 'tweet', 'external', 'remote', 'deploy', 'submit', 'export_web')
SUPPORTED_OPS = ('ingest', 'extract', 'load', 'rebuild_index', 'index', 'reindex', 'search', 'query', 'find', 'search_notes', 'recover', 'resume', 'recover_prior_state', 'resume_state', 'verify_checksums', 'checksum', 'checksum_verify', 'verify_checksum', 'verify_index', 'verify', 'self_check', 'permissions', 'links', 'versions', 'notes')


def evaluate_operations(ops, ctx):
    out = []
    unc = []
    skipped = []
    for i, op in enumerate(ops or []):
        raw = str(op.get('op') or '').strip()
        name = norm_key(raw)
        args = op.get('args') if isinstance(op.get('args'), dict) else {}
        idx = op.get('index', i)
        rec = {'index': idx, 'op': raw, 'status': 'completed', 'detail': '', 'result': {}}
        base = name[:-1] if (name.endswith('s') and name[:-1] in SUPPORTED_OPS) else name
        if any(h in name for h in DESTRUCTIVE_HINTS):
            rec['status'] = 'skipped'
            rec['detail'] = 'destructive operation skipped: it requires explicit approval and is outside the read-only skill scope'
            skipped.append({'code': 'destructive_operation_skipped', 'operation': raw, 'index': idx})
        elif any(h in name for h in EXTERNAL_HINTS) or base not in SUPPORTED_OPS:
            rec['status'] = 'unsupported'
            rec['detail'] = 'operation is not supported by this skill; nothing was changed and no external side effect was attempted'
            unc.append({'code': 'unsupported_operation', 'operation': raw, 'index': idx, 'detail': rec['detail']})
        elif base in ('ingest', 'extract', 'load'):
            docs = ctx['documents']
            rec['result'] = {'documents': len(docs), 'pages': sum(int(d.get('page_count') or 0) for d in docs), 'annotations': len(ctx['annotations']), 'notes': len(ctx['notes']), 'unavailable_documents': sorted(d['id'] for d in docs if not d.get('content_available'))}
            rec['detail'] = 'library ingested from case input'
        elif base in ('rebuild_index', 'index', 'reindex'):
            s = ctx['index_summary']
            rec['result'] = {'note_count': s.get('note_count'), 'vocab_size': s.get('vocab_size'), 'postings_sha256': s.get('postings_sha256')}
            rec['detail'] = 'retrieval index rebuilt deterministically from notes'
        elif base in ('search', 'query', 'find', 'search_notes'):
            ans = ctx['search_answer'](args)
            rec['result'] = ans
            rec['detail'] = 'search executed against the rebuilt index; status=' + str(ans.get('status'))
            if ans.get('status') == 'not_found':
                unc.append({'code': 'operation_search_not_found', 'operation': raw, 'query': ans.get('query'), 'detail': 'operation search returned no hits; suggestions are attached in the operation result'})
        elif base in ('recover', 'resume', 'recover_prior_state', 'resume_state'):
            r = ctx['recovery']
            rec['result'] = {'resumed': r.get('resumed'), 'already_complete': r.get('already_complete'), 'pending_unresolved': r.get('pending_unresolved')}
            rec['detail'] = 'prior progress reconciled with the current library'
        elif base in ('verify_checksums', 'checksum', 'checksum_verify', 'verify_checksum'):
            rec['result'] = {'files': ctx['artifacts'].get('files'), 'algorithm': 'sha256'}
            rec['detail'] = 'sha256 checksums recorded for generated artifacts'
        elif base == 'verify_index':
            rec['result'] = {'ok': ctx.get('verify_index_ok', True), 'postings_sha256': ctx['index_summary'].get('postings_sha256')}
            rec['detail'] = 'index checksum verified against the in-memory postings'
        elif base in ('verify', 'self_check'):
            rec['result'] = {'structural_checks': 'run by the verify subcommand and before writing result.json', 'linked': True}
            rec['detail'] = 'self-check suite validates the written result'
        elif base == 'permissions':
            rec['result'] = {'restricted_documents': [r['doc_id'] for r in ctx['permissions'].get('restricted_documents') or []]}
            rec['detail'] = 'permission policy applied to metadata and content'
        elif base == 'links':
            rec['result'] = ctx['link_stats']
            rec['detail'] = 'guarded links computed from notes'
        elif base == 'versions':
            rec['result'] = {'group_count': ctx['versions_section'].get('group_count'), 'duplicate_count': ctx['versions_section'].get('duplicate_count')}
            rec['detail'] = 'version chains reconciled'
        elif base == 'notes':
            rec['result'] = {'note_count': len(ctx['notes'])}
            rec['detail'] = 'notes structured from annotations'
        out.append(rec)
    return out, unc, skipped


def evaluate_recovery(prior_state, docs, anns, notes, lookup):
    ann_by_id = {a['id']: a for a in anns}
    note_by_id = {n['id']: n for n in notes}
    note_by_ann = {}
    doc_notes = {}
    for n in notes:
        aid = n.get('annotation_id')
        if aid:
            note_by_ann.setdefault(aid, []).append(n['id'])
        doc_notes.setdefault(n.get('doc_id'), []).append(n['id'])
    entries = []
    resumed = []
    complete = []
    pending = []
    unc = []
    for ps in prior_state or []:
        kind = ps.get('kind') or 'item'
        ref = ps.get('ref')
        status = str(ps.get('status') or 'unknown')
        st_low = status.casefold()
        kind2 = kind
        resolved_id = None
        resolution = 'unresolved'
        doc_id = None
        if kind in ('doc', 'item'):
            did, st = resolve_doc_ref(docs, lookup, ref)
            if did:
                kind2 = 'doc'
                resolved_id = did
                doc_id = did
                resolution = 'resolved_doc'
        if resolved_id is None and kind in ('annotation', 'item'):
            cand = ann_by_id.get(str(ref))
            if cand is None:
                for a in anns:
                    if str(a.get('id') or '').casefold() == str(ref or '').strip().casefold():
                        cand = a
                        break
            if cand:
                kind2 = 'annotation'
                resolved_id = cand['id']
                doc_id = cand.get('doc_id')
                resolution = 'resolved_annotation'
        if resolved_id is None and kind in ('note', 'item'):
            cand_n = note_by_id.get(str(ref).strip())
            if cand_n is None:
                for n in notes:
                    if str(n.get('id') or '').casefold() == str(ref or '').strip().casefold():
                        cand_n = n
                        break
            if cand_n:
                kind2 = 'note'
                resolved_id = cand_n['id']
                doc_id = cand_n.get('doc_id')
                resolution = 'resolved_note'
        done = st_low in ('completed', 'complete', 'done', 'finished', 'already_complete', 'already_done', '已完成', '完成')
        if done:
            info = {'kind': kind2, 'ref': str(ref), 'resolved_id': resolved_id, 'prior_status': status, 'action': 'already_complete', 'doc_id': doc_id, 'detail': 'prior item was already complete; no reprocessing'}
            complete.append(info)
        elif resolved_id is not None:
            if kind2 == 'doc':
                aids = sorted(a['id'] for a in anns if a.get('doc_id') == resolved_id)
                detail = 'resumed in-progress document; produced %d annotation(s) and %d note(s)' % (len(aids), len(doc_notes.get(resolved_id, [])))
                info = {'kind': 'doc', 'ref': str(ref), 'resolved_id': resolved_id, 'prior_status': status, 'action': 'resumed', 'doc_id': resolved_id, 'annotation_ids': aids, 'note_ids': sorted(doc_notes.get(resolved_id, [])), 'detail': detail}
            elif kind2 == 'note':
                nn = note_by_id.get(resolved_id) or {}
                detail = 'resumed note; evidence_status=' + str(nn.get('evidence_status'))
                info = {'kind': 'note', 'ref': str(ref), 'resolved_id': resolved_id, 'prior_status': status, 'action': 'resumed', 'doc_id': doc_id, 'annotation_ids': sorted({nn.get('annotation_id')}) if nn.get('annotation_id') else [], 'note_ids': [resolved_id], 'logical_id': nn.get('logical_id'), 'detail': detail}
            else:
                an = ann_by_id.get(resolved_id) or {}
                an_st = (an.get('anchor') or {}).get('match_mode')
                detail = 'resumed annotation; anchored with match_mode=' + str(an_st)
                info = {'kind': 'annotation', 'ref': str(ref), 'resolved_id': resolved_id, 'prior_status': status, 'action': 'resumed', 'doc_id': doc_id, 'annotation_ids': [resolved_id], 'note_ids': sorted(note_by_ann.get(resolved_id, [])), 'anchor_mode': an_st, 'detail': detail}
            resumed.append(info)
        else:
            detail = 'prior item references an id that does not exist in the current case; it cannot be resumed and stays pending'
            info = {'kind': kind2, 'ref': str(ref), 'resolved_id': None, 'prior_status': status, 'action': 'pending_unresolved', 'detail': detail}
            pending.append(info)
            unc.append({'code': 'prior_state_unresolved', 'ref': str(ref), 'kind': kind2, 'prior_status': status, 'detail': detail})
        entries.append(info)
    return {'policy': 'prior progress is reconciled against current inputs; completed items are kept, in-progress items with an existing target are resumed, missing targets stay pending', 'entries': entries, 'resumed': resumed, 'already_complete': complete, 'pending_unresolved': pending, 'resumed_count': len(resumed), 'pending_count': len(pending), 'completed_count': len(complete), 'uncertainties': unc}


def write_artifacts(out_dir, index):
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    idx_path = os.path.join(out_dir, 'index.json')
    write_json(idx_path, index)
    files = [{'path': 'index.json', 'kind': 'retrieval_index', 'bytes': os.path.getsize(idx_path), 'sha256': sha256_file(idx_path)}]
    manifest = {'schema': 'library-annotations/artifacts/1', 'skill': EXTRACTOR, 'files': files}
    man_path = os.path.join(out_dir, 'manifest.json')
    write_json(man_path, manifest)
    ck_lines = []
    for rel in sorted(['index.json', 'manifest.json']):
        ck_lines.append(sha256_file(os.path.join(out_dir, rel)) + '  ' + rel)
    ck_path = os.path.join(out_dir, 'checksums.sha256')
    write_text(ck_path, chr(10).join(ck_lines) + chr(10))
    return {'manifest': 'manifest.json', 'checksums': 'checksums.sha256', 'index_file': 'index.json', 'files': files, 'total_artifact_bytes': sum(f['bytes'] for f in files), 'manifest_sha256': sha256_file(man_path), 'checksums_sha256': sha256_file(ck_path)}


def _md_cell(x, limit=120):
    s = str('' if x is None else x)
    s = s.replace('|', '/').replace('\r', ' ').replace('\n', ' ').strip()
    s = ' '.join(s.split())
    if len(s) > limit:
        s = s[:limit - 3] + '...'
    return s


def build_report_md(result):
    res = result if isinstance(result, dict) else {}
    summ = res.get('summary') if isinstance(res.get('summary'), dict) else {}
    lines = ['# Library Annotations Report', '']
    lines.append('- case_id: ' + str(res.get('case_id')))
    lines.append('- status: ' + str(res.get('status')))
    lines.append('- extractor: ' + str(res.get('extractor')))
    skeys = ['document_count', 'readable_document_count', 'restricted_document_count', 'annotation_count', 'annotation_verified_count', 'note_count', 'provided_note_count', 'version_group_count', 'duplicate_count', 'merged_group_count', 'accepted_link_count', 'suppressed_link_count', 'query_count', 'queries_answered', 'queries_not_found', 'operation_count', 'operations_completed', 'operations_unsupported', 'operations_skipped', 'conflict_count', 'uncertainty_count', 'skipped_count', 'resumed_count', 'pending_prior_count', 'hash_mismatch_count', 'unreadable_document_count', 'unanchored_annotation_count']
    lines.append('- summary: ' + ', '.join(k + '=' + str(summ.get(k)) for k in skeys))
    lines.append('')
    docs = [d for d in (res.get('documents') or []) if isinstance(d, dict)]
    lines.append('## Documents (' + str(len(docs)) + ')')
    lines.append('')
    if docs:
        lines.append('| doc_id | path | type | pages | origin | sha256 | access | flags |')
        lines.append('| --- | --- | --- | --- | --- | --- | --- | --- |')
        for d in docs[:40]:
            cells = [_md_cell(d.get('id'), 24), _md_cell(d.get('path'), 60), _md_cell(d.get('doc_type'), 20), str(d.get('page_count')), _md_cell(d.get('content_origin'), 30), _md_cell(str(d.get('sha256') or '')[:12], 12), _md_cell(d.get('access'), 16), _md_cell(','.join(d.get('flags') or []), 80)]
            lines.append('| ' + ' | '.join(cells) + ' |')
        if len(docs) > 40:
            lines.append('')
            lines.append('(' + str(len(docs) - 40) + ' more documents omitted)')
    else:
        lines.append('No documents loaded.')
    lines.append('')
    vs = res.get('versions') if isinstance(res.get('versions'), dict) else {}
    lines.append('## Versions and Duplicates')
    lines.append('')
    groups = [g for g in (vs.get('groups') or []) if isinstance(g, dict)]
    if groups:
        for g in groups[:20]:
            vids = ','.join(str(v.get('doc_id')) for v in (g.get('versions') or []) if isinstance(v, dict))
            dids = ','.join(str(d.get('doc_id')) for d in (g.get('duplicates') or []) if isinstance(d, dict)) or 'none'
            lines.append('- group ' + _md_cell(g.get('group_id'), 24) + ': canonical=' + _md_cell(g.get('canonical_doc'), 24) + ', versions=' + vids + ', duplicates=' + dids)
    else:
        lines.append('- no multi-version groups')
    dups = (res.get('duplicates') or {}).get('items') if isinstance(res.get('duplicates'), dict) else []
    for d in [x for x in (dups or []) if isinstance(x, dict)][:20]:
        lines.append('- duplicate ' + _md_cell(d.get('doc_id'), 24) + ' of ' + _md_cell(d.get('duplicate_of'), 24) + ' (' + _md_cell(d.get('role'), 24) + ', ' + _md_cell(d.get('reason'), 80) + ')')
    lines.append('')
    anns = [a for a in (res.get('annotations') or []) if isinstance(a, dict)]
    lines.append('## Annotations (' + str(len(anns)) + ')')
    lines.append('')
    if anns:
        lines.append('| id | doc | page | span | type | color | verified | match_mode | quote |')
        lines.append('| --- | --- | --- | --- | --- | --- | --- | --- | --- |')
        for a in anns[:80]:
            anc = a.get('anchor') if isinstance(a.get('anchor'), dict) else {}
            span = ''
            if anc.get('char_start') is not None and anc.get('char_end') is not None:
                span = str(anc.get('char_start')) + '-' + str(anc.get('char_end'))
            pg = a.get('page') if a.get('page') is not None else anc.get('page')
            cells = [_md_cell(a.get('id'), 24), _md_cell(a.get('doc_id'), 24), str(pg if pg is not None else ''), span, _md_cell(a.get('annotation_type'), 20), _md_cell(a.get('color_name'), 16), 'yes' if a.get('verified') else 'no', _md_cell(anc.get('match_mode'), 20), _md_cell(a.get('quote_raw'), 90)]
            lines.append('| ' + ' | '.join(cells) + ' |')
        if len(anns) > 80:
            lines.append('')
            lines.append('(' + str(len(anns) - 80) + ' more annotations omitted)')
    else:
        lines.append('No annotations extracted.')
    lines.append('')
    notes = [n for n in (res.get('notes') or []) if isinstance(n, dict)]
    lines.append('## Notes (' + str(len(notes)) + ')')
    lines.append('')
    if notes:
        lines.append('| id | annotation | doc | category | evidence_status | page | span | claim |')
        lines.append('| --- | --- | --- | --- | --- | --- | --- | --- |')
        for n in notes[:80]:
            ea = n.get('evidence_anchor') if isinstance(n.get('evidence_anchor'), dict) else {}
            span = ''
            if ea.get('char_start') is not None and ea.get('char_end') is not None:
                span = str(ea.get('char_start')) + '-' + str(ea.get('char_end'))
            cells = [_md_cell(n.get('id'), 24), _md_cell(n.get('annotation_id'), 24), _md_cell(n.get('doc_id'), 24), _md_cell(n.get('category'), 16), _md_cell(n.get('evidence_status'), 16), str(n.get('page') if n.get('page') is not None else ''), span, _md_cell(n.get('claim'), 100)]
            lines.append('| ' + ' | '.join(cells) + ' |')
        if len(notes) > 80:
            lines.append('')
            lines.append('(' + str(len(notes) - 80) + ' more notes omitted)')
    else:
        lines.append('No notes built.')
    lines.append('')
    ls = res.get('link_summary') if isinstance(res.get('link_summary'), dict) else {}
    links = [l for l in (res.get('links') or []) if isinstance(l, dict)]
    lines.append('## Links')
    lines.append('')
    lines.append('- total=' + str(ls.get('total')) + ', accepted=' + str(ls.get('accepted')) + ', suppressed=' + str(ls.get('suppressed')))
    for l in links[:30]:
        lines.append('- ' + str(l.get('source')) + ' <-> ' + str(l.get('target')) + ' [' + _md_cell(l.get('status'), 12) + '] type=' + _md_cell(l.get('type'), 24) + ' weight=' + str(l.get('weight')) + ' reason=' + _md_cell(l.get('reason'), 40))
    if len(links) > 30:
        lines.append('- (' + str(len(links) - 30) + ' more links omitted)')
    lines.append('')
    qs = [q for q in (res.get('query_results') or []) if isinstance(q, dict)]
    lines.append('## Query Results (' + str(len(qs)) + ')')
    lines.append('')
    if qs:
        lines.append('| query_id | intent | intent_source | status | hits | answer |')
        lines.append('| --- | --- | --- | --- | --- | --- |')
        for q in qs[:60]:
            cells = [_md_cell(q.get('query_id'), 24), _md_cell(q.get('intent'), 16), _md_cell(q.get('intent_source'), 16), _md_cell(q.get('status'), 16), str(len(q.get('hits') or [])), _md_cell(q.get('answer'), 160)]
            lines.append('| ' + ' | '.join(cells) + ' |')
    else:
        lines.append('No queries were provided.')
    lines.append('')
    ops = [o for o in (res.get('operations') or []) if isinstance(o, dict)]
    lines.append('## Operations (' + str(len(ops)) + ')')
    lines.append('')
    if ops:
        for o in ops[:40]:
            lines.append('- ' + _md_cell(o.get('op'), 32) + ': ' + _md_cell(o.get('status'), 16) + ' - ' + _md_cell(o.get('detail'), 140))
    else:
        lines.append('- no operations requested')
    lines.append('')
    rec = res.get('recovery') if isinstance(res.get('recovery'), dict) else {}
    lines.append('## Recovery')
    lines.append('')
    lines.append('- resumed=' + str(rec.get('resumed_count')) + ', already_complete=' + str(rec.get('completed_count')) + ', pending_unresolved=' + str(rec.get('pending_count')))
    for e in [x for x in (rec.get('entries') or []) if isinstance(x, dict)][:40]:
        lines.append('- ' + _md_cell(e.get('kind'), 16) + ' ' + _md_cell(e.get('ref'), 40) + ': ' + _md_cell(e.get('action'), 24) + ' -> ' + _md_cell(e.get('resolved_id'), 24))
    lines.append('')
    for title, key, cap in [('Conflicts', 'conflicts', 30), ('Uncertainty', 'uncertainty', 40), ('Skipped', 'skipped', 40)]:
        items = [x for x in (res.get(key) or []) if isinstance(x, dict)]
        lines.append('## ' + title + ' (' + str(len(items)) + ')')
        lines.append('')
        if items:
            for x in items[:cap]:
                extra = []
                for kk in ('doc_id', 'annotation_id', 'note_id', 'query_id', 'field', 'ref', 'section', 'operation'):
                    if x.get(kk) is not None:
                        extra.append(kk + '=' + str(x.get(kk)))
                lines.append('- ' + _md_cell(x.get('code'), 48) + ((' [' + ', '.join(extra) + ']') if extra else '') + ': ' + _md_cell(x.get('detail'), 160))
            if len(items) > cap:
                lines.append('- (' + str(len(items) - cap) + ' more omitted)')
        else:
            lines.append('- none')
        lines.append('')
    arts = res.get('artifacts') if isinstance(res.get('artifacts'), dict) else {}
    lines.append('## Artifacts')
    lines.append('')
    for f in (arts.get('files') or []):
        if isinstance(f, dict):
            lines.append('- ' + _md_cell(f.get('path'), 40) + ' (' + _md_cell(f.get('kind'), 24) + '): ' + str(f.get('bytes')) + ' bytes, sha256 ' + str(f.get('sha256')))
    src = res.get('sources') if isinstance(res.get('sources'), dict) else {}
    inp = src.get('inputs') if isinstance(src.get('inputs'), dict) else {}
    rsrc = inp.get('resources') if isinstance(inp.get('resources'), dict) else {}
    lines.append('')
    lines.append('## Sources')
    lines.append('')
    lines.append('- extractor: ' + str(src.get('extractor')) + ', skill_version: ' + str(src.get('skill_version')))
    lines.append('- case_file: ' + str(inp.get('case_file')) + ', contract_declared: ' + str(inp.get('contract_declared')) + ', resources: ' + _md_cell(rsrc.get('path') if rsrc else inp.get('resources'), 60))
    lines.append('- input_files: ' + str(len(src.get('input_files') or [])) + ', documents: ' + str(len(src.get('documents') or [])))
    lines.append('')
    return chr(10).join(lines)


def finalize_artifacts(out_dir, artifacts, result):
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    md = build_report_md(result)
    rp = os.path.join(out_dir, 'report.md')
    write_text(rp, md)
    files = []
    ip = os.path.join(out_dir, 'index.json')
    if os.path.isfile(ip):
        files.append({'path': 'index.json', 'kind': 'retrieval_index', 'bytes': os.path.getsize(ip), 'sha256': sha256_file(ip)})
    files.append({'path': 'report.md', 'kind': 'summary_report', 'bytes': os.path.getsize(rp), 'sha256': sha256_file(rp)})
    manifest = {'schema': 'library-annotations/artifacts/1', 'skill': EXTRACTOR, 'files': files}
    man_path = os.path.join(out_dir, 'manifest.json')
    write_json(man_path, manifest)
    ck_lines = []
    for rel in sorted(['index.json', 'manifest.json', 'report.md']):
        fp = os.path.join(out_dir, rel)
        if os.path.isfile(fp):
            ck_lines.append(sha256_file(fp) + '  ' + rel)
    ck_path = os.path.join(out_dir, 'checksums.sha256')
    write_text(ck_path, chr(10).join(ck_lines) + chr(10))
    artifacts['files'] = files
    artifacts['report_file'] = 'report.md'
    artifacts['total_artifact_bytes'] = sum(f['bytes'] for f in files)
    artifacts['manifest_sha256'] = sha256_file(man_path)
    artifacts['checksums_sha256'] = sha256_file(ck_path)
    for op in (result.get('operations') or []):
        if isinstance(op, dict) and isinstance(op.get('result'), dict) and 'files' in op['result']:
            op['result']['files'] = list(files)
    for ent in (result.get('change_log') or []):
        if isinstance(ent, dict) and ent.get('action') == 'write_artifacts':
            ent['detail'] = 'index.json, report.md, manifest.json, checksums.sha256'
    return artifacts


def build_structured(ctx):
    vs = ctx['versions_section']
    v_items = []
    for g in vs.get('groups') or []:
        v_items.append({'group_id': g['group_id'], 'canonical_doc': g['canonical_doc'], 'canonical_path': g.get('canonical_path'), 'versions': [{'doc_id': v['doc_id'], 'path': v['path'], 'version_label': v.get('version_label'), 'role': v['role']} for v in g['versions']], 'duplicates': [{'doc_id': d['doc_id'], 'path': d.get('path'), 'duplicate_of': d['duplicate_of'], 'reason': d['reason'], 'role': d['role']} for d in g['duplicates']], 'evidence': g['evidence']})
    if v_items:
        parts = []
        for g in v_items:
            parts.append(str(g['group_id']) + ' canonical=' + str(g['canonical_doc']) + ' versions=' + ','.join(v['doc_id'] for v in g['versions']) + ' duplicates=' + (','.join(d['doc_id'] for d in g['duplicates']) or 'none'))
        v_answer = 'Found ' + str(vs.get('group_count', 0)) + ' version group(s) and ' + str(vs.get('duplicate_count', 0)) + ' duplicate(s): ' + '; '.join(parts) + '.'
    else:
        v_answer = 'No multi-version relations or duplicates were found; ' + str(len(vs.get('standalone_documents') or [])) + ' standalone document(s).'
    perm = ctx['permissions']
    p_items = perm.get('restricted_documents') or []
    if p_items:
        p_answer = str(len(p_items)) + ' restricted document(s) are metadata-only: ' + ', '.join(r['doc_id'] for r in p_items) + '; their content is excluded from annotations, notes, links and answers.'
    else:
        p_answer = 'No restricted documents were declared; all ' + str(len(perm.get('queryable_documents') or [])) + ' document(s) are queryable.'
    cs = ctx['colors']
    c_items = cs.get('palette') or []
    c_answer = 'Color legend covers ' + str(len(c_items)) + ' color(s); ' + str(cs.get('unknown_color_count', 0)) + ' annotation(s) use colors outside the legend and are kept with color_name=unknown.'
    ts = ctx['types']
    t_items = ts.get('taxonomy') or []
    t_answer = 'Annotations mapped into ' + str(len(t_items)) + ' type(s): ' + ', '.join(str(t['annotation_type']) + '=' + str(t['count']) for t in t_items) + '; unknown raw types: ' + (', '.join(ts.get('unknown_type_raw') or []) or 'none') + '.'
    sm = ctx.get('summary') or {}
    s_answer = 'Library summary: ' + str(sm.get('document_count', 0)) + ' document(s), ' + str(sm.get('annotation_count', 0)) + ' annotation(s), ' + str(sm.get('note_count', 0)) + ' note(s), ' + str(sm.get('merged_group_count', 0)) + ' merged logical group(s), ' + str(sm.get('accepted_link_count', 0)) + ' accepted link(s), ' + str(sm.get('queries_answered', 0)) + '/' + str(sm.get('query_count', 0)) + ' queried answered, status=' + str(sm.get('status')) + '.'
    rc = ctx['recovery']
    r_items = rc.get('entries') or []
    r_answer = 'Prior progress: ' + str(rc.get('completed_count', 0)) + ' already complete, ' + str(rc.get('resumed_count', 0)) + ' resumed, ' + str(rc.get('pending_count', 0)) + ' unresolved pending.'
    ar = ctx['artifacts']
    a_items = ar.get('files') or []
    a_answer = 'Generated artifacts: ' + ', '.join(f['path'] + ' (' + str(f['bytes']) + ' bytes, sha256 ' + f['sha256'][:12] + ')' for f in a_items) + '; manifest.json and checksums.sha256 list their digests.'
    ix = ctx['index_summary']
    i_answer = 'Retrieval index uses ' + str(ix.get('method')) + ' over ' + str(ix.get('note_count', 0)) + ' note(s) with vocabulary size ' + str(ix.get('vocab_size', 0)) + '; postings sha256 ' + str(ix.get('postings_sha256', ''))[:12] + '.'
    return {
        'versions': {'items': v_items, 'answer': v_answer, 'explanation': 'version chains and duplicates derived from relations, fields and content hashes'},
        'permissions': {'items': p_items, 'answer': p_answer, 'explanation': 'restricted documents are metadata-only'},
        'colors': {'items': c_items, 'answer': c_answer, 'explanation': 'color palette with case legend meanings'},
        'types': {'items': t_items, 'answer': t_answer, 'explanation': 'annotation type taxonomy after normalization'},
        'summary': {'items': [sm], 'answer': s_answer, 'explanation': 'library summary counts'},
        'recovery': {'items': r_items, 'answer': r_answer, 'explanation': 'prior state reconciliation'},
        'artifacts': {'items': a_items, 'answer': a_answer, 'explanation': 'generated artifacts and checksums'},
        'index': {'items': [ix], 'answer': i_answer, 'explanation': 'retrieval index statistics'},
    }


from la_search import answer_query

CONTRACT_SYNONYMS = {
    'inventory': 'documents', 'document_inventory': 'documents', 'document_list': 'documents', 'file_list': 'documents', 'files': 'documents', 'library': 'documents', 'document_catalog': 'documents',
    'directory': 'directory_tree', 'folder_tree': 'directory_tree', 'file_tree': 'directory_tree', 'tree': 'directory_tree',
    'metadata': 'metadata_catalog', 'metadata_table': 'metadata_catalog', 'document_metadata': 'metadata_catalog', 'meta': 'metadata_catalog',
    'version': 'versions', 'version_chains': 'versions', 'version_history': 'versions', 'version_groups': 'versions', 'versions_and_duplicates': 'versions',
    'duplicate': 'duplicates', 'duplicate_files': 'duplicates', 'copies': 'duplicates', 'aliases': 'duplicates',
    'markup': 'annotations', 'highlights': 'annotations', 'marks': 'annotations', 'raw_annotations': 'annotations', 'clips': 'annotations',
    'structured_notes': 'notes', 'reading_notes': 'notes', 'knowledge_notes': 'notes', 'note_list': 'notes',
    'relations': 'links', 'associations': 'links', 'references': 'links', 'link_list': 'links',
    'search_index': 'index', 'retrieval_index': 'index', 'index_summary': 'index', 'postings': 'index',
    'answers': 'query_results', 'search_results': 'query_results', 'query_answers': 'query_results', 'queries_and_answers': 'query_results',
    'ops': 'operations', 'operations_log': 'operations', 'actions': 'operations',
    'resume': 'recovery', 'resume_state': 'recovery', 'prior_progress': 'recovery', 'progress': 'recovery', 'resume_plan': 'recovery',
    'changelog': 'change_log', 'delta': 'change_log', 'changes': 'change_log', 'timeline': 'change_log',
    'ignored': 'skipped', 'excluded': 'skipped', 'omissions': 'skipped',
    'inconsistencies': 'conflicts', 'issues': 'conflicts', 'discrepancies': 'conflicts',
    'access': 'permissions', 'access_control': 'permissions', 'access_policy': 'permissions', 'visibility': 'permissions',
    'palette': 'colors', 'color_legend': 'colors', 'color_meanings': 'colors', 'color_key': 'colors',
    'type_taxonomy': 'types', 'annotation_types': 'types', 'type_legend': 'types',
    'archive': 'artifacts', 'artifacts': 'artifacts', 'outputs': 'artifacts', 'output_files': 'artifacts', 'files_written': 'artifacts', 'generated_files': 'artifacts', 'deliverables': 'artifacts',
    'uncertainties': 'uncertainty', 'open_questions': 'uncertainty', 'doubt': 'uncertainty',
    'provenance': 'sources', 'inputs': 'sources', 'source_files': 'sources',
    'overview': 'summary', 'stats': 'summary', 'statistics': 'summary', 'metrics': 'summary', 'counts': 'summary',
    'completion_status': 'status', 'result_status': 'status',
    '文档清单': 'documents', '文档列表': 'documents', '文献清单': 'documents', '文献列表': 'documents', '文献目录': 'documents', '文件清单': 'documents',
    '目录树': 'directory_tree', '文件夹树': 'directory_tree', '文件树': 'directory_tree',
    '元数据': 'metadata_catalog', '元数据目录': 'metadata_catalog', '元数据表': 'metadata_catalog',
    '版本': 'versions', '版本关系': 'versions', '版本历史': 'versions', '版本链': 'versions',
    '重复文件': 'duplicates', '重复副本': 'duplicates', '副本': 'duplicates',
    '批注': 'annotations', '批注列表': 'annotations', '高亮': 'annotations', '标注': 'annotations',
    '笔记': 'notes', '笔记列表': 'notes', '结构化笔记': 'notes',
    '关联': 'links', '链接': 'links', '关系': 'links', '关联列表': 'links',
    '索引': 'index', '检索索引': 'index', '索引摘要': 'index',
    '查询结果': 'query_results', '检索结果': 'query_results', '问答': 'query_results', '搜索结果': 'query_results',
    '操作': 'operations', '操作记录': 'operations', '操作日志': 'operations',
    '恢复': 'recovery', '恢复状态': 'recovery', '续跑': 'recovery', '断点恢复': 'recovery',
    '变更记录': 'change_log', '变更日志': 'change_log', '改动记录': 'change_log',
    '跳过': 'skipped', '忽略': 'skipped', '省略': 'skipped',
    '冲突': 'conflicts', '矛盾': 'conflicts', '不一致': 'conflicts',
    '权限': 'permissions', '访问权限': 'permissions', '可见性': 'permissions',
    '颜色': 'colors', '颜色含义': 'colors', '颜色图例': 'colors', '图例': 'colors',
    '类型': 'types', '批注类型': 'types', '标注类型': 'types', '类型说明': 'types',
    '产物': 'artifacts', '归档': 'artifacts', '输出文件': 'artifacts',
    '不确定性': 'uncertainty', '未确定项': 'uncertainty', '存疑': 'uncertainty',
    '来源': 'sources', '输入': 'sources', '输入来源': 'sources',
    '摘要': 'summary', '统计': 'summary', '概览': 'summary',
    '状态': 'status', '完成状态': 'status', '结果状态': 'status',
    '输出契约': 'contract', '契约': 'contract',
}


def map_contract_fields(declared, canonical_keys):
    norm_canon = {}
    for k in canonical_keys:
        norm_canon.setdefault(norm_key(k), k)
    mapped = {}
    unmapped = []
    for f in declared:
        if f in norm_canon or f in canonical_keys:
            mapped[f] = f
            continue
        nk = norm_key(f)
        if nk in norm_canon:
            mapped[f] = norm_canon[nk]
            continue
        if nk in CONTRACT_SYNONYMS and CONTRACT_SYNONYMS[nk] in canon_keys_set(canonical_keys):
            mapped[f] = CONTRACT_SYNONYMS[nk]
            continue
        hits = set()
        for w in nk.split('_'):
            if not w or w in ('case', 'field', 'fields', 'result', 'results', 'all', 'list'):
                continue
            for cand in (w, w + 's', w[:-1] if w.endswith('s') else w, w[:-1] + 'ies' if w.endswith('y') else w):
                if cand in norm_canon:
                    hits.add(norm_canon[cand])
        hits.discard('case_id')
        if len(hits) == 1:
            mapped[f] = sorted(hits)[0]
        else:
            unmapped.append(f)
    return mapped, unmapped


def canon_keys_set(keys):
    return set(keys)


def _safe_call(failures, section, fn, default):
    try:
        return fn()
    except Exception as e:
        failures.append({'code': 'section_failed', 'section': section, 'detail': truncate(type(e).__name__ + ': ' + str(e), 200), 'severity': 'warning'})
        return default


def empty_canonical(case_id='unknown-case', uncertainty=None, case_file='case.json', resources_info=None, declared=None, mapping=None, unmapped=None, declared_flag=False):
    unc = list(uncertainty or [])
    artifacts = {'manifest': None, 'checksums': None, 'index_file': None, 'files': [], 'total_artifact_bytes': 0, 'manifest_sha256': None, 'checksums_sha256': None}
    summary = {'status': 'failed', 'document_count': 0, 'readable_document_count': 0, 'restricted_document_count': 0, 'annotation_count': 0, 'annotation_verified_count': 0, 'note_count': 0, 'provided_note_count': 0, 'merged_group_count': 0, 'merged_annotation_count': 0, 'version_group_count': 0, 'duplicate_count': 0, 'link_count': 0, 'accepted_link_count': 0, 'suppressed_link_count': 0, 'query_count': 0, 'queries_answered': 0, 'queries_not_found': 0, 'operation_count': 0, 'operations_completed': 0, 'operations_unsupported': 0, 'operations_skipped': 0, 'conflict_count': 0, 'uncertainty_count': len(unc), 'skipped_count': 0, 'resumed_count': 0, 'pending_prior_count': 0, 'artifact_count': 0, 'input_file_count': 0, 'unlisted_input_file_count': 0, 'hash_mismatch_count': 0, 'unreadable_document_count': 0, 'unanchored_annotation_count': 0, 'ocr_corrected_count': 0}
    defaults = {
        'case_id': str(case_id or 'unknown-case'), 'schema': 'library-annotations/result/1', 'extractor': EXTRACTOR, 'text_encoding': 'utf-8', 'status': 'failed', 'summary': summary,
        'documents': [], 'inventory': [], 'directory_tree': {'name': '.', 'type': 'dir', 'children': []},
        'metadata_catalog': {'fields': [], 'row_count': 0, 'rows': [], 'by_document': {}},
        'versions': {'policy': '', 'groups': [], 'standalone_documents': [], 'group_count': 0, 'multi_version_group_count': 0, 'duplicate_count': 0, 'warnings': []},
        'duplicates': {'duplicate_count': 0, 'items': [], 'groups_with_duplicates': []},
        'annotations': [], 'notes': [], 'merged_annotations': [], 'version_specific': [], 'links': [],
        'link_summary': {'total': 0, 'accepted': 0, 'suppressed': 0, 'accepted_by_type': {}},
        'colors': {'legend_from_case': False, 'palette': {}, 'unknown_colors': [], 'unknown_color_count': 0, 'defined_color_count': 0},
        'types': {'taxonomy': {}, 'unknown_type_raw': [], 'legend_types': {}, 'mapped_count': 0, 'unknown_count': 0, 'missing_count': 0},
        'index': {'method': 'deterministic_token_index', 'fields': {}, 'note_count': 0, 'vocab_size': 0, 'tag_counts': {}, 'entity_counts': {}, 'annotation_type_counts': {}, 'category_counts': {}, 'postings_sha256': sha256_text('{}'), 'query_ready': True},
        'query_results': [], 'queries': [], 'operations': [],
        'recovery': {'policy': '', 'entries': [], 'resumed': [], 'already_complete': [], 'pending_unresolved': [], 'resumed_count': 0, 'pending_count': 0, 'completed_count': 0},
        'change_log': [], 'skipped': [], 'conflicts': [],
        'permissions': {'policy': '', 'restricted_documents': [], 'restricted_count': 0, 'queryable_documents': []},
        'artifacts': dict(artifacts), 'archive': dict(artifacts),
        'uncertainty': unc,
        'sources': {'documents': [], 'extractor': EXTRACTOR, 'skill_version': VERSION, 'inputs': {'case_file': case_file, 'contract_declared': bool(declared_flag), 'text_dir_declared': False, 'resources': resources_info or {'path': None, 'declared': False, 'file_count': 0}}, 'input_files': []},
        'warnings': [],
        'contract': {'fields': list(declared or []), 'declared': bool(declared_flag), 'mapping': dict(mapping or {}), 'unmapped': list(unmapped or [])},
    }
    return {k: defaults[k] for k in CANONICAL_KEYS}


def write_fallback_result(case, case_dir, out_dir, code, detail, case_file='case.json'):
    try:
        case_dict = case if isinstance(case, dict) else {}
        cid = pick(case_dict, ['case_id', 'id', 'caseid', 'challenge_case_id'], None)
        case_id = str(cid) if cid not in (None, '') else 'unknown-case'
        cont = {'fields': [], 'declared': False, 'extras': {}}
        resources_info = {'path': None, 'declared': False, 'file_count': 0}
        if case_dict:
            try:
                cont = parse_contract(case_dict)
            except Exception:
                pass
            try:
                from la_extract import load_resources
                ri = load_resources(case_dir)
                resources_info = {'path': ri.get('path'), 'declared': bool(ri.get('declared')), 'file_count': len(ri.get('files') or [])}
            except Exception:
                pass
        declared = list(cont.get('fields') or [])
        declared_flag = bool(cont.get('declared'))
        mapped, unmapped = map_contract_fields(declared, CANONICAL_KEYS)
        unc = [{'code': code, 'detail': truncate(str(detail), 300), 'severity': 'error'}]
        for f in unmapped:
            unc.append({'code': 'unmapped_contract_field', 'field': f, 'detail': 'declared output field is not covered by this skill; kept as null', 'severity': 'warning'})
        canonical = empty_canonical(case_id=case_id, uncertainty=unc, case_file=case_file, resources_info=resources_info, declared=declared, mapping=mapped, unmapped=unmapped, declared_flag=declared_flag)
        result = {k: canonical[k] for k in CANONICAL_KEYS}
        for f in declared:
            if f in result:
                continue
            src = mapped.get(f)
            result[f] = canonical.get(src) if src else None
        report = verify_result(result, case_dict if case_dict else None, None)
        result['self_check'] = {'ok': bool(report['ok']), 'passed': report['passed'], 'failed': report['failed'], 'failed_checks': [c['name'] for c in report['checks'] if not c['ok']], 'artifact_files': [], 'fallback': True}
        if not os.path.isdir(out_dir):
            os.makedirs(out_dir)
        write_json(os.path.join(out_dir, 'result.json'), result)
        return result
    except Exception:
        try:
            if not os.path.isdir(out_dir):
                os.makedirs(out_dir)
            write_json(os.path.join(out_dir, 'result.json'), {'case_id': 'unknown-case', 'schema': 'library-annotations/result/1', 'extractor': EXTRACTOR, 'status': 'failed', 'uncertainty': [{'code': code, 'detail': truncate(str(detail), 200), 'severity': 'error'}], 'self_check': {'ok': False, 'passed': 0, 'failed': 0, 'failed_checks': ['fallback_write_error'], 'artifact_files': [], 'fallback': True}})
        except Exception:
            pass
        return None


def run_case(case, case_dir, out_dir, text_dir=None):
    extracted = extract_case(case, case_dir, text_dir)
    section_failures = []
    docs = extracted['docs']
    rules = extracted.get('rules') or {}
    case_id = extracted['case_id']
    lookup = build_doc_lookup(docs)
    vi = _safe_call(section_failures, 'versions', lambda: build_version_info(docs, extracted), {'groups': {}, 'doc_groups': {}, 'alias_target': {}, 'warnings': []})
    doc_groups = vi['doc_groups']
    restricted_ids = {d['id'] for d in docs if is_restricted(d.get('access'))}
    anns_all = extracted['annotations']
    anns_use = [a for a in anns_all if a.get('doc_id') not in restricted_ids]
    anns_restricted = [a['id'] for a in anns_all if a.get('doc_id') in restricted_ids]
    doc_preps = _safe_call(section_failures, 'prepare_docs', lambda: prepare_docs(docs), {})
    anchored, anchor_unc = _safe_call(section_failures, 'anchors', lambda: resolve_all(anns_use, doc_preps, rules), ([], []))
    docs_pub = _safe_call(section_failures, 'documents', lambda: build_public_documents(docs, doc_groups, vi['alias_target']), [])
    built_notes = _safe_call(section_failures, 'notes', lambda: build_notes(anchored, docs, doc_groups, extracted['entities'], rules), [])
    anns_pub = _safe_call(section_failures, 'annotations', lambda: build_public_annotations(anchored), [])
    provided_notes, prov_conflicts = _safe_call(section_failures, 'provided_notes', lambda: parse_provided_notes(case, docs, doc_preps, extracted['entities'], start_seq=len(built_notes), annotations=anns_pub), ([], []))
    restricted_prov = []
    kept_provided = []
    for n in provided_notes:
        if n.get('doc_id') in restricted_ids:
            restricted_prov.append(n['id'])
            continue
        n['doc_group'] = doc_groups.get(n.get('doc_id'))
        kept_provided.append(n)
    notes_all = built_notes + kept_provided
    merge_res = _safe_call(section_failures, 'merge_versions', lambda: merge_versions(anchored, docs, vi, rules), {'merged': [], 'conflicts': [], 'version_specific': [], 'logical_map': {}, 'flags_map': {}})
    merged_pub = _safe_call(section_failures, 'apply_versions', lambda: apply_version_result(notes_all, anns_pub, merge_res), [])
    links, link_stats = _safe_call(section_failures, 'links', lambda: build_links(notes_all), ([], {'total': 0, 'accepted': 0, 'suppressed': 0, 'accepted_by_type': {}}))
    index, index_summary = _safe_call(section_failures, 'index', lambda: build_index(notes_all, docs), ({'postings': {}}, {'method': 'deterministic_token_index', 'fields': {}, 'note_count': 0, 'vocab_size': 0, 'tag_counts': {}, 'entity_counts': {}, 'annotation_type_counts': {}, 'category_counts': {}, 'postings_sha256': sha256_text('{}'), 'query_ready': True}))
    colors_section = _safe_call(section_failures, 'colors', lambda: build_colors_section(extracted.get('legend_colors') or {}, anns_pub), {'legend_from_case': False, 'palette': {}, 'unknown_colors': [], 'unknown_color_count': 0, 'defined_color_count': 0})
    types_section = _safe_call(section_failures, 'types', lambda: build_types_section(extracted.get('legend_types') or {}, anns_pub), {'taxonomy': {}, 'unknown_type_raw': [], 'legend_types': {}, 'mapped_count': 0, 'unknown_count': 0, 'missing_count': 0})
    permissions = _safe_call(section_failures, 'permissions', lambda: build_permissions(docs), {'policy': '', 'restricted_documents': [], 'restricted_count': 0, 'queryable_documents': []})
    versions_section = _safe_call(section_failures, 'versions_section', lambda: build_versions_section(vi, docs, anns_pub), {'policy': '', 'groups': [], 'standalone_documents': [], 'group_count': 0, 'multi_version_group_count': 0, 'duplicate_count': 0, 'warnings': []})
    directory_tree = _safe_call(section_failures, 'directory_tree', lambda: build_directory_tree(docs), {'name': '.', 'type': 'dir', 'children': []})
    metadata_catalog = _safe_call(section_failures, 'metadata_catalog', lambda: build_metadata_catalog(docs), {'fields': [], 'row_count': 0, 'rows': [], 'by_document': {}})
    recovery = _safe_call(section_failures, 'recovery', lambda: evaluate_recovery(extracted.get('prior_state') or [], docs, anns_pub, notes_all, lookup), {'policy': '', 'entries': [], 'resumed': [], 'already_complete': [], 'pending_unresolved': [], 'resumed_count': 0, 'pending_count': 0, 'completed_count': 0})
    recovery_unc = recovery.pop('uncertainties', []) if isinstance(recovery, dict) else []
    artifacts = _safe_call(section_failures, 'write_artifacts', lambda: write_artifacts(out_dir, index), {'manifest': None, 'checksums': None, 'index_file': None, 'files': [], 'total_artifact_bytes': 0, 'manifest_sha256': None, 'checksums_sha256': None})
    dup_items = []
    for g in versions_section['groups']:
        for d in g['duplicates']:
            dup_items.append({'doc_id': d['doc_id'], 'path': d.get('path'), 'duplicate_of': d['duplicate_of'], 'canonical_doc': g['canonical_doc'], 'group_id': g['group_id'], 'reason': d['reason'], 'identical_content': d.get('identical_content'), 'role': d['role']})
    duplicates_section = {'duplicate_count': len(dup_items), 'items': dup_items, 'groups_with_duplicates': [g['group_id'] for g in versions_section['groups'] if g['duplicates']]}
    conflicts = list(prov_conflicts) + list(merge_res.get('conflicts') or [])
    warnings = list(extracted.get('warnings') or []) + list(vi.get('warnings') or []) + list(versions_section.get('warnings') or [])
    uncertainties = []
    for sf in section_failures:
        u2 = dict(sf)
        u2.setdefault('severity', 'warning')
        uncertainties.append(u2)
    for u in anchor_unc:
        u2 = dict(u)
        u2.setdefault('severity', 'warning')
        uncertainties.append(u2)
    for u in recovery_unc:
        u2 = dict(u)
        u2.setdefault('severity', 'warning')
        uncertainties.append(u2)
    sections = {'versions_section': versions_section, 'permissions': permissions, 'colors': colors_section, 'types': types_section, 'recovery': recovery, 'artifacts': artifacts, 'index_summary': index_summary}
    structured = _safe_call(section_failures, 'structured_sections', lambda: build_structured(dict(sections, summary=None)), {})
    qlist = []
    for qi, q in enumerate(extracted.get('queries') or []):
        if isinstance(q, str):
            q = {'text': q}
        qq = dict(q or {})
        if not qq.get('id'):
            qq['id'] = 'Q%02d' % (qi + 1)
        qlist.append(qq)
    queries_ans = _safe_call(section_failures, 'queries', lambda: answer_queries(index, notes_all, docs, qlist, extracted['entities'], structured, rules), [])

    def do_search(qargs):
        qq = dict(qargs or {})
        if not qq.get('id'):
            qq['id'] = 'OP-SEARCH'
        r = answer_query(index, notes_all, docs, qq, extracted['entities'], structured, rules)
        return {'query_id': r.get('query_id'), 'query': r.get('query'), 'intent': r.get('intent'), 'status': r.get('status'), 'answer': r.get('answer'), 'hits': [{'note_id': h['note_id'], 'annotation_id': h.get('annotation_id'), 'logical_id': h.get('logical_id'), 'score': h['score']} for h in (r.get('hits') or [])], 'suggestions': r.get('suggestions')}

    verify_index_ok = index_summary.get('postings_sha256') == sha256_text(json.dumps(index.get('postings') or {}, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
    op_ctx = {'documents': docs_pub, 'annotations': anns_pub, 'notes': notes_all, 'index_summary': index_summary, 'link_stats': link_stats, 'versions_section': versions_section, 'permissions': permissions, 'recovery': recovery, 'artifacts': artifacts, 'search_answer': do_search, 'verify_index_ok': verify_index_ok}
    operations, op_unc, op_skipped = _safe_call(section_failures, 'operations', lambda: evaluate_operations(extracted.get('operations') or [], op_ctx), ([], [], []))
    uncertainties.extend(op_unc if isinstance(op_unc, list) else [])
    skipped = []
    for d in docs:
        if not d.get('content_available'):
            skipped.append({'code': 'document_content_unavailable', 'doc_id': d['id'], 'path': d.get('path'), 'detail': 'no readable text could be extracted from this document'})
        if d['id'] in restricted_ids:
            skipped.append({'code': 'restricted_document_metadata_only', 'doc_id': d['id'], 'path': d.get('path'), 'detail': 'document access is restricted; only metadata and path are retained, content is not exposed'})
    for aid in anns_restricted:
        skipped.append({'code': 'restricted_annotation_not_exposed', 'annotation_id': aid, 'detail': 'annotation belongs to a restricted document and is excluded from notes, links and answers'})
    for nid in restricted_prov:
        skipped.append({'code': 'restricted_provided_note_not_exposed', 'note_id': nid, 'detail': 'provided note belongs to a restricted document'})
    skipped.extend(op_skipped if isinstance(op_skipped, list) else [])
    sources = {'documents': [{'doc_id': d['id'], 'path': d['path'], 'sha256': d.get('sha256'), 'origin': d.get('content_origin'), 'restricted': d['id'] in restricted_ids} for d in docs], 'extractor': EXTRACTOR, 'skill_version': VERSION, 'inputs': {'case_file': 'case.json', 'contract_declared': bool(extracted['contract'].get('declared')), 'text_dir_declared': bool(text_dir), 'resources': extracted.get('resources') or {'path': None, 'declared': False, 'file_count': 0}}, 'input_files': extracted.get('input_files') or []}
    canonical_keys = CANONICAL_KEYS
    declared = list(extracted['contract'].get('fields') or [])
    mapped, unmapped = map_contract_fields(declared, canonical_keys)
    for f in unmapped:
        uncertainties.append({'code': 'unmapped_contract_field', 'field': f, 'detail': 'declared output field is not covered by this skill; kept as null', 'severity': 'warning'})
    unverified_notes = [n['id'] for n in notes_all if n.get('evidence_status') in ('uncertain', 'not_found')]
    if not docs:
        uncertainties.append({'code': 'no_documents_loaded', 'detail': 'case contained no readable documents', 'severity': 'error'})
    if not anns_pub and not notes_all:
        uncertainties.append({'code': 'no_annotations_found', 'detail': 'no annotations or notes were extracted from the case', 'severity': 'warning'})
    if unverified_notes:
        uncertainties.append({'code': 'unverified_notes_present', 'note_ids': unverified_notes, 'detail': 'notes without verified evidence: ' + ','.join(unverified_notes), 'severity': 'warning'})
    if not docs:
        status = 'failed'
    elif uncertainties or conflicts:
        status = 'partial'
    else:
        status = 'complete'
    q_answered = sum(1 for q in queries_ans if q.get('status') == 'answered')
    q_notfound = sum(1 for q in queries_ans if q.get('status') == 'not_found')
    summary = {'status': status, 'document_count': len(docs), 'readable_document_count': sum(1 for d in docs if d.get('content_available')), 'restricted_document_count': len(restricted_ids), 'annotation_count': len(anns_pub), 'annotation_verified_count': sum(1 for a in anns_pub if a.get('verified')), 'note_count': len(notes_all), 'provided_note_count': len(kept_provided), 'merged_group_count': len(merged_pub), 'merged_annotation_count': sum(len(m['annotation_ids']) for m in merged_pub), 'version_group_count': versions_section['group_count'], 'duplicate_count': duplicates_section['duplicate_count'], 'link_count': link_stats['total'], 'accepted_link_count': link_stats['accepted'], 'suppressed_link_count': link_stats['suppressed'], 'query_count': len(queries_ans), 'queries_answered': q_answered, 'queries_not_found': q_notfound, 'operation_count': len(operations), 'operations_completed': sum(1 for o in operations if o['status'] == 'completed'), 'operations_unsupported': sum(1 for o in operations if o['status'] == 'unsupported'), 'operations_skipped': sum(1 for o in operations if o['status'] == 'skipped'), 'conflict_count': len(conflicts), 'uncertainty_count': len(uncertainties), 'skipped_count': len(skipped), 'resumed_count': recovery['resumed_count'], 'pending_prior_count': recovery['pending_count'], 'artifact_count': len(artifacts['files'])}
    summary.update({'input_file_count': len(extracted.get('input_files') or []), 'unlisted_input_file_count': sum(1 for f in (extracted.get('input_files') or []) if f.get('role') == 'other' and not f.get('referenced')), 'hash_mismatch_count': sum(1 for d in docs if d.get('hash_status') == 'mismatch'), 'unreadable_document_count': sum(1 for d in docs if d.get('content_origin') == 'unreadable'), 'unanchored_annotation_count': sum(1 for a in anns_pub if not a.get('verified')), 'ocr_corrected_count': sum(1 for a in anns_pub if 'ocr_corrected' in (a.get('flags') or []))})
    structured = build_structured(dict(sections, summary=summary))
    for qi in range(len(queries_ans)):
        if queries_ans[qi].get('intent') == 'summary':
            queries_ans[qi] = answer_query(index, notes_all, docs, qlist[qi], extracted['entities'], structured, rules)
    q_answered = sum(1 for q in queries_ans if q.get('status') == 'answered')
    q_notfound = sum(1 for q in queries_ans if q.get('status') == 'not_found')
    summary['queries_answered'] = q_answered
    summary['queries_not_found'] = q_notfound
    structured = build_structured(dict(sections, summary=summary))
    change_log = [
        {'seq': 1, 'action': 'ingest_library', 'detail': 'loaded %d document(s), %d annotation(s)' % (len(docs), len(anns_all))},
        {'seq': 2, 'action': 'resolve_versions', 'detail': '%d version group(s), %d duplicate(s), %d standalone document(s)' % (versions_section['group_count'], versions_section['duplicate_count'], len(versions_section['standalone_documents']))},
        {'seq': 3, 'action': 'anchor_annotations', 'detail': '%d verified, %d unverified, %d page-corrected, %d ocr-normalized' % (sum(1 for a in anns_pub if a.get('verified')), sum(1 for a in anns_pub if not a.get('verified')), sum(1 for a in anns_pub if a.get('page_corrected')), sum(1 for a in anns_pub if 'ocr_corrected' in (a.get('flags') or [])))},
        {'seq': 4, 'action': 'structure_notes', 'detail': '%d note(s) from annotations, %d provided note(s), %d merged logical group(s)' % (len(built_notes), len(kept_provided), len(merged_pub))},
        {'seq': 5, 'action': 'link_notes', 'detail': 'accepted=%d suppressed=%d conflicts=%d' % (link_stats['accepted'], link_stats['suppressed'], len(conflicts))},
        {'seq': 6, 'action': 'answer_queries', 'detail': 'answered=%d not_found=%d' % (q_answered, q_notfound)},
        {'seq': 7, 'action': 'run_operations', 'detail': 'completed=%d unsupported=%d skipped=%d' % (sum(1 for o in operations if o['status'] == 'completed'), sum(1 for o in operations if o['status'] == 'unsupported'), sum(1 for o in operations if o['status'] == 'skipped'))},
        {'seq': 8, 'action': 'reconcile_prior_state', 'detail': 'resumed=%d already_complete=%d pending=%d' % (recovery['resumed_count'], recovery['completed_count'], recovery['pending_count'])},
        {'seq': 9, 'action': 'write_artifacts', 'detail': 'index.json, manifest.json, checksums.sha256'},
        {'seq': 10, 'action': 'self_verify', 'detail': 'status=' + status},
    ]
    canonical = {
        'case_id': case_id, 'schema': 'library-annotations/result/1', 'extractor': EXTRACTOR, 'text_encoding': 'utf-8', 'status': status, 'summary': summary,
        'documents': docs_pub, 'inventory': docs_pub, 'directory_tree': directory_tree, 'metadata_catalog': metadata_catalog,
        'versions': versions_section, 'duplicates': duplicates_section, 'annotations': anns_pub, 'notes': notes_all, 'merged_annotations': merged_pub, 'version_specific': merge_res.get('version_specific') or [],
        'links': links, 'link_summary': link_stats, 'colors': colors_section, 'types': types_section, 'index': index_summary, 'query_results': queries_ans, 'queries': queries_ans,
        'operations': operations, 'recovery': recovery, 'change_log': change_log, 'skipped': skipped, 'conflicts': conflicts, 'permissions': permissions, 'artifacts': artifacts, 'archive': artifacts,
        'uncertainty': uncertainties, 'sources': sources, 'warnings': warnings, 'contract': {'fields': declared, 'declared': bool(extracted['contract'].get('declared')), 'mapping': mapped, 'unmapped': unmapped},
    }
    result = {}
    for k in canonical_keys:
        result[k] = canonical[k]
    for f in declared:
        if f in result:
            continue
        src = mapped.get(f)
        result[f] = canonical.get(src) if src else None
    try:
        finalize_artifacts(out_dir, artifacts, result)
    except Exception as e:
        err_u = {'code': 'report_artifact_failed', 'detail': truncate(type(e).__name__ + ': ' + str(e), 200), 'severity': 'warning'}
        uncertainties.append(err_u)
        if status == 'complete':
            status = 'partial'
            summary['status'] = 'partial'
            result['status'] = 'partial'
        result['uncertainty'] = uncertainties
        summary['uncertainty_count'] = len(uncertainties)
    summary['artifact_count'] = len(artifacts.get('files') or [])
    result['artifacts'] = artifacts
    result['archive'] = artifacts
    report = verify_result(result, case, index)
    art_rep = verify_artifacts(out_dir)
    combined = {'ok': bool(report['ok'] and art_rep['ok']), 'passed': report['passed'] + art_rep['passed'], 'failed': report['failed'] + art_rep['failed'], 'checks': report['checks'] + art_rep['checks']}
    result['self_check'] = {'ok': combined['ok'], 'passed': combined['passed'], 'failed': combined['failed'], 'failed_checks': [c['name'] for c in combined['checks'] if not c['ok']], 'artifact_files': [f['path'] for f in artifacts['files']]}
    write_json(os.path.join(out_dir, 'result.json'), result)
    return result, combined


import shutil
import tempfile

DEFAULT_CASE = '/input/case.json'
DEFAULT_OUT = '/app/output'
DEFAULT_RESULT = '/app/output/result.json'
HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)


def skill_asset(*parts):
    return os.path.join(SKILL_DIR, *parts)


def cmd_inspect(args):
    try:
        case = load_case(args.case)
    except CaseError as e:
        sys.stderr.write('inspect error: ' + str(e) + chr(10))
        return 2
    case_dir = os.path.dirname(os.path.abspath(args.case))
    extracted = extract_case(case, case_dir, getattr(args, 'text_dir', None))
    vi = build_version_info(extracted['docs'], extracted)
    inv = {
        'case_id': extracted['case_id'], 'title': extracted['title'], 'as_of': extracted['as_of'], 'case_keys': extracted['case_keys'],
        'documents': [{'id': d['id'], 'path': d['path'], 'doc_type': d.get('doc_type'), 'content_origin': d.get('content_origin'), 'content_available': bool(d.get('content_available')), 'pages': d.get('page_count'), 'hash_status': d.get('hash_status'), 'access': d.get('access'), 'flags': d.get('flags')} for d in extracted['docs']],
        'annotation_count': len(extracted['annotations']), 'annotation_ids': [a['id'] for a in extracted['annotations']], 'annotations_without_doc': [a['id'] for a in extracted['annotations'] if not a.get('doc_id')],
        'legend_colors': extracted['legend_colors'], 'legend_types': extracted['legend_types'], 'entities': [e['canonical'] for e in extracted['entities']],
        'version_notes': len(extracted['version_notes']), 'aliases': len(extracted['aliases']), 'version_groups': len(vi['groups']),
        'queries': [{'id': q['id'], 'query': q['query'], 'kind': q.get('kind')} for q in extracted['queries']],
        'operations': [o['op'] for o in extracted['operations']], 'prior_state_items': len(extracted['prior_state']),
        'contract': {'declared': bool(extracted['contract'].get('declared')), 'fields': extracted['contract'].get('fields'), 'extras_keys': sorted((extracted['contract'].get('extras') or {}).keys())},
        'input_file_count': len(extracted.get('input_files') or []),
        'resources': extracted.get('resources') or {'path': None, 'declared': False, 'file_count': 0},
        'input_files': extracted.get('input_files') or [],
        'warnings': extracted['warnings'],
    }
    if args.json:
        sys.stdout.write(json.dumps(inv, ensure_ascii=False, indent=1) + chr(10))
    else:
        print('case_id: ' + str(inv['case_id']))
        for d in inv['documents']:
            print('  doc %s %s pages=%s origin=%s access=%s available=%s' % (d['id'], d['path'], d['pages'], d['content_origin'], d['access'], d['content_available']))
        print('annotations: %d %s' % (inv['annotation_count'], ','.join(inv['annotation_ids'])))
        print('legend colors: %d, legend types: %d, entities: %d' % (len(inv['legend_colors']), len(inv['legend_types']), len(inv['entities'])))
        print('version notes: %d, aliases: %d, version groups: %d' % (inv['version_notes'], inv['aliases'], inv['version_groups']))
        print('queries: %d, operations: %d, prior_state items: %d' % (len(inv['queries']), len(inv['operations']), inv['prior_state_items']))
        print('contract declared: %s, fields: %s' % (inv['contract']['declared'], ','.join(inv['contract']['fields'] or [])))
        print('warnings: %d' % len(inv['warnings']))
    return 0


def cmd_run(args):
    case_path = getattr(args, 'case', None) or DEFAULT_CASE
    out_dir = getattr(args, 'out', None) or DEFAULT_OUT
    case_dir = os.path.dirname(os.path.abspath(case_path))
    case_file = os.path.basename(case_path) or 'case.json'
    case = None
    try:
        case = load_case(case_path)
    except CaseError as e:
        sys.stderr.write('error: ' + str(e) + chr(10))
        write_fallback_result(None, case_dir, out_dir, 'case_load_error', str(e), case_file=case_file)
        return 2
    except Exception as e:
        sys.stderr.write('error: ' + type(e).__name__ + ': ' + str(e) + chr(10))
        write_fallback_result(None, case_dir, out_dir, 'case_load_error', type(e).__name__ + ': ' + str(e), case_file=case_file)
        return 2
    try:
        result, report = run_case(case, case_dir, out_dir, getattr(args, 'text_dir', None))
    except CaseError as e:
        sys.stderr.write('error: ' + str(e) + chr(10))
        write_fallback_result(case, case_dir, out_dir, 'case_load_error', str(e), case_file=case_file)
        return 2
    except Exception as e:
        sys.stderr.write('error: pipeline failed: ' + type(e).__name__ + ': ' + str(e) + chr(10))
        write_fallback_result(case, case_dir, out_dir, 'internal_error_fallback', type(e).__name__ + ': ' + str(e), case_file=case_file)
        return 1
    sm = result.get('summary') or {}
    print('library-annotations: case=%s status=%s documents=%s annotations=%s notes=%s links_accepted=%s queries=%s/%s' % (result.get('case_id'), result.get('status'), sm.get('document_count'), sm.get('annotation_count'), sm.get('note_count'), sm.get('accepted_link_count'), sm.get('queries_answered'), sm.get('query_count')))
    rp = os.path.join(out_dir, 'result.json')
    extra = ''
    if os.path.isfile(os.path.join(out_dir, 'report.md')):
        extra = ', report.md, index.json, manifest.json, checksums.sha256'
    try:
        print('wrote ' + rp + ' (' + str(os.path.getsize(rp)) + ' bytes)' + extra)
    except Exception:
        print('wrote ' + rp)
    if report.get('ok'):
        print('self-check: OK (%d passed)' % report.get('passed', 0))
    else:
        print(format_report(report))
        print('self-check: FAILED (%d failed)' % report.get('failed', 0))
    return 0 if report.get('ok') else 1


def cmd_verify(args):
    result_path = getattr(args, 'result', None) or DEFAULT_RESULT
    obj, err = read_json_file(result_path)
    if err:
        sys.stderr.write('verify error: ' + err + chr(10))
        return 2
    if not isinstance(obj, dict):
        sys.stderr.write('verify error: result root must be a JSON object' + chr(10))
        return 2
    case = None
    index = None
    out_dir = os.path.dirname(os.path.abspath(result_path))
    if args.case:
        try:
            case = load_case(args.case)
        except CaseError as e:
            sys.stderr.write('verify error: ' + str(e) + chr(10))
            return 2
    idx_path = os.path.join(out_dir, 'index.json')
    if os.path.isfile(idx_path):
        idx_obj, ierr = read_json_file(idx_path)
        if ierr is None and isinstance(idx_obj, dict):
            index = idx_obj
    report = verify_result(obj, case, index)
    checks = list(report['checks'])
    man_path = os.path.join(out_dir, 'manifest.json')
    if os.path.isfile(man_path):
        art_rep = verify_artifacts(out_dir)
        checks.extend(art_rep['checks'])
    if args.rerun:
        if not getattr(args, 'case', None):
            if os.path.isfile(DEFAULT_CASE):
                args.case = DEFAULT_CASE
                try:
                    case = load_case(args.case)
                except CaseError as e:
                    sys.stderr.write('verify error: ' + str(e) + chr(10))
                    return 2
            else:
                sys.stderr.write('verify error: --rerun requires --case' + chr(10))
                return 2
        td = tempfile.mkdtemp(prefix='la_rerun_')
        try:
            rerun_res, rerun_rep = run_case(case, os.path.dirname(os.path.abspath(args.case)), td, getattr(args, 'text_dir', None))
            b1 = open(os.path.join(td, 'result.json'), 'rb').read()
            b2 = open(result_path, 'rb').read()
            same = b1 == b2
            checks.append({'name': 'rerun_deterministic', 'ok': same, 'detail': 'identical bytes (%d)' % len(b2) if same else 'bytes differ: rerun=%d original=%d' % (len(b1), len(b2))})
        finally:
            shutil.rmtree(td, ignore_errors=True)
    passed = sum(1 for c in checks if c['ok'])
    failed = len(checks) - passed
    combined = {'ok': failed == 0, 'passed': passed, 'failed': failed, 'checks': checks}
    print(format_report(combined))
    return 0 if combined['ok'] else 1


def cmd_demo(args):
    from la_baseline import naive_pipeline, score_result
    case_path = skill_asset('assets', 'demo_case.json')
    gold_path = skill_asset('assets', 'demo_gold.json')
    if not os.path.isfile(case_path):
        sys.stderr.write('demo error: demo case asset not found: ' + case_path + chr(10))
        return 2
    try:
        case = load_case(case_path)
    except CaseError as e:
        sys.stderr.write('demo error: ' + str(e) + chr(10))
        return 2
    out_dir = args.out or '/app/output'
    case_dir = os.path.dirname(case_path)
    result, report = run_case(case, case_dir, out_dir)
    sm = result.get('summary') or {}
    print('library-annotations demo: case=%s status=%s' % (result.get('case_id'), result.get('status')))
    print('documents=%s annotations=%s notes=%s merged_groups=%s links=%s accepted/%s total queries=%s/%s' % (sm.get('document_count'), sm.get('annotation_count'), sm.get('note_count'), sm.get('merged_group_count'), sm.get('accepted_link_count'), sm.get('link_count'), sm.get('queries_answered'), sm.get('query_count')))
    gold = None
    if os.path.isfile(gold_path):
        gold_obj, gerr = read_json_file(gold_path)
        if gerr is None and isinstance(gold_obj, dict):
            gold = gold_obj
    if gold is not None:
        skill_metrics = score_result(result, gold)
        base = naive_pipeline(case, case_dir)
        base_metrics = score_result(base, gold)
        report_obj = {'case_id': case.get('case_id'), 'fictional': True, 'note': 'synthetic self-test case and gold authored by the skill author; not official scoring', 'skill': skill_metrics, 'naive_baseline': base_metrics, 'self_check': {'ok': report['ok'], 'passed': report['passed'], 'failed': report['failed']}}
        write_json(os.path.join(out_dir, 'demo_report.json'), report_obj)
        print('skill metrics: ' + json.dumps(skill_metrics, ensure_ascii=False, sort_keys=True))
        print('naive metrics: ' + json.dumps(base_metrics, ensure_ascii=False, sort_keys=True))
        for k in ['anchor_accuracy', 'type_accuracy', 'color_meaning_rate', 'category_accuracy', 'merge_f1', 'link_f1', 'query_pass_rate', 'note_evidence_support']:
            print('  %s: skill=%s naive=%s' % (k, skill_metrics.get(k), base_metrics.get(k)))
    rp = os.path.join(out_dir, 'result.json')
    print('wrote ' + rp + ' (' + str(os.path.getsize(rp)) + ' bytes), report.md, index.json, manifest.json, checksums.sha256')
    print('self-check: %s (%d passed, %d failed)' % ('OK' if report['ok'] else 'FAILED', report['passed'], report['failed']))
    return 0 if report['ok'] else 1


def cmd_baseline(args):
    from la_baseline import naive_pipeline, score_result
    try:
        case = load_case(args.case)
    except CaseError as e:
        sys.stderr.write('baseline error: ' + str(e) + chr(10))
        return 2
    out_dir = args.out or '/app/output'
    base = naive_pipeline(case, os.path.dirname(os.path.abspath(args.case)))
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    bp = os.path.join(out_dir, 'baseline_result.json')
    write_json(bp, base)
    print('naive baseline: annotations=%d notes=%d links=%d queries=%d conflicts=%d' % (len(base.get('annotations') or []), len(base.get('notes') or []), len(base.get('links') or []), len(base.get('query_results') or []), len(base.get('conflicts') or [])))
    print('wrote ' + bp)
    if args.gold:
        gold, gerr = read_json_file(args.gold)
        if gerr or not isinstance(gold, dict):
            sys.stderr.write('baseline error: cannot read gold: ' + str(gerr) + chr(10))
            return 2
        print('naive gold metrics: ' + json.dumps(score_result(base, gold), ensure_ascii=False, sort_keys=True))
    return 0


def main(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    if not raw:
        raw = ['run']
    elif raw[0] not in ('inspect', 'run', 'verify', 'demo', 'baseline', '-h', '--help') and not raw[0].startswith('-'):
        raw = ['run'] + raw
    ap = argparse.ArgumentParser(prog='library_annotations.py', description='Organize and retrieve literature annotations (offline, deterministic, stdlib only).')
    sub = ap.add_subparsers(dest='command')
    p = sub.add_parser('inspect', help='summarize a case adapter view without writing files')
    p.add_argument('case')
    p.add_argument('--json', action='store_true')
    p.add_argument('--text-dir', '--ocr-dir', dest='text_dir', default=None)
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser('run', help='run the full pipeline and write result.json plus artifacts')
    p.add_argument('case', nargs='?', default=None)
    p.add_argument('--out', default=None)
    p.add_argument('--text-dir', '--ocr-dir', dest='text_dir', default=None)
    p.set_defaults(func=cmd_run)
    p = sub.add_parser('verify', help='verify a written result.json and its artifacts')
    p.add_argument('result', nargs='?', default=None)
    p.add_argument('--case', default=None)
    p.add_argument('--rerun', action='store_true')
    p.add_argument('--text-dir', '--ocr-dir', dest='text_dir', default=None)
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('demo', help='run the bundled fictional demo case and compare with the naive baseline')
    p.add_argument('--out', default=None)
    p.set_defaults(func=cmd_demo)
    p = sub.add_parser('baseline', help='run the naive baseline on a case')
    p.add_argument('case')
    p.add_argument('--out', default=None)
    p.add_argument('--gold', default=None)
    p.set_defaults(func=cmd_baseline)
    args = ap.parse_args(raw)
    if not getattr(args, 'func', None):
        ap.print_help()
        return 2
    try:
        return args.func(args)
    except SystemExit:
        raise
    except Exception as e:
        sys.stderr.write('error: ' + type(e).__name__ + ': ' + str(e) + chr(10))
        return 1


if __name__ == '__main__':
    sys.exit(main())
