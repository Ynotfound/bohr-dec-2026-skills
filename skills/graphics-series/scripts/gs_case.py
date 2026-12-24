"""Case intake: JSON IO, heuristic figure/asset adoption, asset matching, output contract."""
import json
import os
import xml.etree.ElementTree as ET


def read_json(path):
    with open(path, 'r', encoding='utf8') as f:
        return json.load(f)


def write_json(path, obj, indent=2):
    text = json.dumps(obj, ensure_ascii=False, indent=indent) + '\n'
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, 'w', encoding='utf8', newline='\n') as f:
        f.write(text)
    return len(text.encode('utf8'))


def _key(s):
    return ''.join(ch for ch in str(s).strip().lower() if ch not in ' _-')


def _norm_keys(names):
    return {_key(x) for x in names}


FIGURE_KEYS = _norm_keys(['figures', 'figure_list', 'figurelist', 'figure_specs', 'figure_set', 'panels', 'figures_list', 'drafts', 'images', 'charts', '图稿', '图列表', '图', '子图', '图件', '系列图'])
ASSET_KEYS = _norm_keys(['assets', 'asset_library', 'asset_catalog', 'available_assets', 'materials', 'material_library', '素材', '可用素材', '素材库', '素材列表', '图标库', 'icon_library'])
OBJECT_KEYS = _norm_keys(['objects', 'items', 'elements', 'nodes', 'steps', 'stages', 'components', 'entities', 'object_list', '对象', '元素', '节点', '步骤', '环节', '组件', '素材对象'])
EDGE_KEYS = _norm_keys(['edges', 'links', 'arrows', 'connections', 'relations', 'transitions', '连线', '关系', '箭头', '连接', '边'])
STYLE_KEYS = _norm_keys(['style', 'style_requirements', 'style_rules', 'style_guide', 'style_config', 'reference_style', 'visual_style', 'theme', 'design_rules', 'style_spec', '样式', '样式要求', '风格', '参考样式', '视觉规范', '视觉风格', '样式配置', '设计要求'])
CONTRACT_KEYS = _norm_keys(['output_contract', 'outputcontract', 'output_requirements', 'result_contract', 'contract', 'deliverables', '输出契约', '输出要求', '交付要求', '结果契约'])
DIRECTION_KEYS = _norm_keys(['direction', 'orientation', 'flow_direction', 'layout_direction', 'reading_direction', '方向', '排版方向', '流程方向'])
META_KEYS = _norm_keys(['case_id', 'caseid', 'id', 'title', 'title_zh', 'name', 'task', 'description', 'notes', 'meta', 'version', 'schema', 'task_title', '标题', '题目'])
MATCH_THRESHOLD = 48
OBJECT_KEY_ORDER = ['objects', 'object_list', 'items', 'elements', 'nodes', 'steps', 'stages', 'components', 'entities',
                    '对象', '元素', '节点', '步骤', '环节', '组件', '素材对象', 'labels', 'label_list', 'texts',
                    'annotations', 'tags', '标签']
OBJECT_FALLBACK_KEYS = _norm_keys(OBJECT_KEY_ORDER)


def _direct_lookup(d, order, keyset):
    norm = {}
    for k in d:
        norm.setdefault(_key(k), k)
    for cand in order:
        k = norm.get(_key(cand))
        if k is not None and (keyset is None or _key(k) in keyset) and isinstance(d.get(k), (list, dict)):
            return k, d[k]
    return None


def _iter_keyed(obj, keyset, path=(), depth=0, max_depth=6):
    if depth > max_depth:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = path + (str(k),)
            if _key(k) in keyset:
                yield str(k), v, p
            yield from _iter_keyed(v, keyset, p, depth + 1, max_depth)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _iter_keyed(v, keyset, path + ('[%d]' % i,), depth + 1, max_depth)


def _first_scalar(obj, keyset):
    for k, v, p in _iter_keyed(obj, keyset):
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def extract_assets(case):
    warnings = []
    found = next(_iter_keyed(case, ASSET_KEYS), None)
    if found is None:
        return [], None, warnings
    key, value, path = found
    pstr = '.'.join(path)
    items = []
    if isinstance(value, list):
        items = list(value)
    elif isinstance(value, dict):
        scalar = all(not isinstance(v, (dict, list)) for v in value.values())
        if scalar and any(_key(k) in ('id', 'assetid', 'name', '名称', 'type', '图标') for k in value.keys()):
            items = [value]
        else:
            for k, v in value.items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault('id', str(k))
                    items.append(d)
                elif isinstance(v, str):
                    items.append({'id': str(k), 'name': v})
                else:
                    items.append({'id': str(k)})
    assets = []
    seen = set()
    for idx, item in enumerate(items):
        if isinstance(item, str):
            raw = {'id': item, 'name': item}
        elif isinstance(item, dict):
            raw = item
        else:
            warnings.append('asset #%d is not text/object; skipped' % idx)
            continue
        aid = None
        for k in ('id', 'asset_id', 'assetid', 'key', '编号', '素材id', '素材编号'):
            if isinstance(raw.get(k), (str, int)) and str(raw.get(k)).strip():
                aid = str(raw[k]).strip()
                break
        name = None
        for k in ('name', 'title', 'label', 'display_name', '名称', '说明', '描述', 'desc', 'description'):
            if isinstance(raw.get(k), str) and raw[k].strip():
                name = raw[k].strip()
                break
        if not aid:
            aid = name or ('asset%02d' % (idx + 1))
        if not name:
            name = aid
        base = aid
        n = 2
        while aid in seen:
            aid = base + '-' + str(n)
            n += 1
        if aid != base:
            warnings.append('duplicate asset id renamed: %s -> %s' % (base, aid))
        seen.add(aid)
        aliases = []
        for k in ('aliases', 'alias', 'synonyms', 'keywords', 'tags', '别名', '关键词', '同义词', '标签'):
            v = raw.get(k)
            if isinstance(v, list):
                vals = [str(x).strip() for x in v if str(x).strip()]
            elif isinstance(v, str) and v.strip():
                vals = [x.strip() for x in v.replace('，', ',').split(',') if x.strip()]
            else:
                vals = []
            for x in vals:
                if x not in aliases:
                    aliases.append(x)
        typ = None
        for k in ('type', 'category', 'kind', 'icon_type', 'graphic', '类别', '类型', '图形'):
            if isinstance(raw.get(k), str) and raw[k].strip():
                typ = raw[k].strip()
                break
        icon = None
        for k in ('icon', 'icon_type', 'graphic'):
            if isinstance(raw.get(k), str) and raw[k].strip():
                icon = raw[k].strip()
                break
        count = None
        for k in ('count', 'quantity', 'available', 'max_uses', 'available_count', '数量', '可用数量', '库存'):
            if k in raw and not isinstance(raw[k], bool):
                try:
                    count = max(0, int(raw[k]))
                except (TypeError, ValueError):
                    count = None
                if count is not None:
                    break
        slot = None
        for k in ('palette_slot', 'color_role', 'color_slot', 'slot', '颜色槽', '色位'):
            if isinstance(raw.get(k), str) and raw[k].strip():
                slot = raw[k].strip()
                break
        source = None
        for k in ('file', 'path', 'src', 'asset_file', '素材路径', '文件', '参考文件'):
            if isinstance(raw.get(k), str) and raw[k].strip():
                source = raw[k].strip()
                break
        assets.append({'id': aid, 'name': name, 'aliases': aliases, 'type': typ, 'icon_hint': icon, 'count': count, 'palette_slot_hint': slot, 'source': source})
    return assets, pstr, warnings
def _parse_object(o, j, fid):
    warnings = []
    if isinstance(o, str):
        return {'id': 'o%d' % (j + 1), 'label': o.strip(), 'asset': None, 'role': None, 'note': None, 'count': 1}, warnings
    if not isinstance(o, dict):
        return {'id': 'o%d' % (j + 1), 'label': str(o), 'asset': None, 'role': None, 'note': None, 'count': 1}, ['figure %s object #%d is not text/object' % (fid, j + 1)]
    oid = None
    for k in ('id', 'object_id', 'objectid', 'key', '编号', '对象id'):
        if isinstance(o.get(k), (str, int)) and str(o.get(k)).strip():
            oid = str(o[k]).strip()
            break
    if not oid:
        oid = 'o%d' % (j + 1)
    label = None
    for k in ('label', 'name', 'text', 'title', 'display', 'display_text', 'object', '名称', '对象', '标签', '显示文本', '文本', '标题'):
        if isinstance(o.get(k), str) and o[k].strip():
            label = o[k].strip()
            break
    if label is None:
        label = oid
    asset = None
    for k in ('asset', 'asset_id', 'assetid', 'asset_ref', 'material', 'material_id', '素材', '素材id', '使用素材', '对应素材', '素材编号'):
        if isinstance(o.get(k), (str, int)) and str(o.get(k)).strip():
            asset = str(o[k]).strip()
            break
    role = None
    for k in ('role', 'type', 'category', 'kind', 'class', '类别', '类型', '角色'):
        if isinstance(o.get(k), str) and o[k].strip():
            role = o[k].strip()
            break
    note = None
    for k in ('note', 'description', 'detail', 'subtitle', 'notes', '备注', '说明', '副标题', '补充'):
        if isinstance(o.get(k), str) and o[k].strip():
            note = o[k].strip()
            break
    count = 1
    for k in ('count', 'quantity', 'num', 'n', '数量'):
        if k in o and not isinstance(o[k], bool):
            try:
                v = int(o[k])
                if 1 <= v <= 12:
                    count = v
                elif v > 12:
                    count = 12
                    warnings.append('figure %s object %s count %d clamped to 12' % (fid, oid, v))
            except (TypeError, ValueError):
                pass
            break
    obj = {'id': oid, 'label': label, 'asset': asset, 'role': role, 'note': note, 'count': count}
    for k in ('row', 'col', 'x', 'y'):
        if k in o and isinstance(o[k], (int, float)) and not isinstance(o[k], bool):
            obj[k] = o[k]
    for k in ('position', 'pos', 'center', 'centre', 'xy', 'coords', 'coord', '位置', '坐标', '中心'):
        v = o.get(k)
        if isinstance(v, (list, tuple)) and len(v) >= 2:
            vals = [v[0], v[1]]
        elif isinstance(v, dict):
            vals = [v.get('x', v.get('left', v.get('cx'))), v.get('y', v.get('top', v.get('cy')))]
        elif isinstance(v, str) and (',' in v or ' ' in v.strip()):
            vals = [x for x in v.replace(',', ' ').split() if x][:2]
        else:
            vals = []
        if len(vals) == 2:
            try:
                obj.setdefault('x', float(vals[0]))
                obj.setdefault('y', float(vals[1]))
            except (TypeError, ValueError):
                pass
            break
    return obj, warnings


def _norm_direction_local(value):
    k = _key(value)
    for toks, val in ((('lr', 'ltr', 'lefttoright', 'horizontal', 'row', '从左到右', '从左向右', '横向', '水平'), 'lr'),
                      (('rl', 'rtl', 'righttoleft', '从右到左', '从右向左'), 'rl'),
                      (('tb', 'ttb', 'toptobottom', 'vertical', 'column', 'col', '从上到下', '从上向下', '纵向', '垂直'), 'tb'),
                      (('bt', 'btt', 'bottomtotop', '从下到上', '从下向上'), 'bt')):
        if k in toks:
            return val
    return None


def _parse_figure(fr, i):
    warnings = []
    if isinstance(fr, str):
        return {'id': 'fig%d' % (i + 1), 'title': None, 'caption': None, 'layout': None, 'cols': None, 'direction': None, 'objects': [], 'edges': [], 'raw_text': fr}, ['figure #%d is plain text; objects need manual review' % (i + 1)]
    if not isinstance(fr, dict):
        return {'id': 'fig%d' % (i + 1), 'title': None, 'caption': None, 'layout': None, 'cols': None, 'direction': None, 'objects': [], 'edges': []}, ['figure #%d is not an object; skipped' % (i + 1)]
    fid = None
    for k in ('id', 'figure_id', 'figureid', 'key', 'name', '编号', '图号', '图id'):
        if isinstance(fr.get(k), (str, int)) and str(fr.get(k)).strip():
            fid = str(fr[k]).strip()
            break
    if not fid:
        fid = 'fig%d' % (i + 1)
    title = None
    for k in ('title', 'heading', 'name', 'label', '标题', '图题', '名称'):
        if isinstance(fr.get(k), str) and fr[k].strip():
            title = fr[k].strip()
            break
    caption = None
    for k in ('caption', 'description', 'desc', 'summary', 'note', 'subtitle', '说明', '图注', '描述', '注释', '摘要'):
        if isinstance(fr.get(k), str) and fr[k].strip():
            caption = fr[k].strip()
            break
    objects = []
    obj_found = _direct_lookup(fr, OBJECT_KEY_ORDER, OBJECT_FALLBACK_KEYS)
    if obj_found is None:
        hit = next(_iter_keyed(fr, OBJECT_KEYS, max_depth=2), None)
        if hit is not None:
            obj_found = (hit[0], hit[1])
    if obj_found is None:
        warnings.append('figure %s has no object list; inspect keys: %s' % (fid, ', '.join(list(fr.keys())[:10])))
    else:
        raw_list = []
        if isinstance(obj_found[1], list):
            raw_list = list(obj_found[1])
        elif isinstance(obj_found[1], dict):
            for k, v in obj_found[1].items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault('id', str(k))
                    raw_list.append(d)
                else:
                    raw_list.append({'id': str(k), 'label': str(v) if isinstance(v, str) else None})
        for j, o in enumerate(raw_list):
            jobj, ow = _parse_object(o, j, fid)
            objects.append(jobj)
            warnings += ow
    edges = []
    edge_found = next(_iter_keyed(fr, EDGE_KEYS, max_depth=2), None)
    if edge_found is not None and isinstance(edge_found[1], list):
        for e in edge_found[1]:
            if isinstance(e, (list, tuple)) and len(e) >= 2:
                item = [str(e[0]), str(e[1])]
                if len(e) >= 3 and e[2] is not None and str(e[2]).strip():
                    item.append(str(e[2]))
                edges.append(item)
            elif isinstance(e, dict):
                a = None
                b = None
                lab = None
                for k in ('from', 'source', 'src', 'a', 'start', '起点', '源'):
                    if isinstance(e.get(k), (str, int)):
                        a = str(e[k])
                        break
                for k in ('to', 'target', 'dst', 'b', 'end', '终点', '目标'):
                    if isinstance(e.get(k), (str, int)):
                        b = str(e[k])
                        break
                if a and b:
                    for k in ('label', 'text', 'name', '标签', '名称', '说明'):
                        if isinstance(e.get(k), str) and e[k].strip():
                            lab = e[k].strip()
                            break
                    edges.append([a, b] + ([lab] if lab else []))
                else:
                    warnings.append('figure %s has an edge without from/to; skipped' % fid)
            elif isinstance(e, str):
                warnings.append('figure %s has text edge %r; skipped' % (fid, e[:30]))
    layout = None
    for k in ('layout', 'arrangement', 'layout_type', '排列', '布局'):
        if isinstance(fr.get(k), str):
            lv = _key(fr[k])
            for cand in ('flow', 'grid', 'row', 'free'):
                if cand in lv:
                    layout = cand
                    break
            if layout:
                break
    cols = None
    for k in ('cols', 'columns', '列数', 'grid_cols'):
        if isinstance(fr.get(k), int) and not isinstance(fr.get(k), bool) and 1 <= fr[k] <= 8:
            cols = fr[k]
            break
    fdir = None
    for k in ('direction', 'orientation', '方向', '排版方向'):
        if isinstance(fr.get(k), str):
            fdir = _norm_direction_local(fr[k])
            if fdir:
                break
    action = None
    for k in ('action', 'operation', 'change', 'status', 'state', '操作', '变更', '状态', '任务'):
        if isinstance(fr.get(k), str) and fr[k].strip():
            action = fr[k].strip()
            break
    source = None
    svg_inline = None
    for k in ('svg', 'svg_text', 'svg_content', 'svg_source', 'inline_svg', 'content', '源图'):
        v = fr.get(k)
        if isinstance(v, str) and v.strip():
            if '<svg' in v.lower():
                svg_inline = v
            elif not source and len(v) < 400:
                source = v.strip()
    for k in ('file', 'path', 'source_file', 'file_path', 'existing_file', 'source', 'svg_file', 'existing_svg', '原图', '文件', '路径', '源文件'):
        v = fr.get(k)
        if isinstance(v, str) and v.strip() and not source:
            source = v.strip()
    out = {'id': fid, 'title': title, 'caption': caption, 'layout': layout, 'cols': cols, 'direction': fdir,
           'objects': objects, 'edges': edges}
    if action:
        out['action'] = action
    if source and len(source) < 400:
        out['source'] = source
    if svg_inline:
        out['svg_inline'] = svg_inline
    return out, warnings


def _svg_local(tag):
    return tag.split('}')[-1] if isinstance(tag, str) else ''


def extract_svg_labels(text, limit=48):
    labels = []
    if not isinstance(text, str) or '<' not in text:
        return labels
    try:
        root = ET.fromstring(text.strip())
    except Exception:
        return labels

    def walk(e):
        tag = _svg_local(e.tag)
        if tag in ('defs', 'style', 'script', 'metadata', 'desc', 'title'):
            return
        cls = (e.get('class') or '').split()
        if any(c in ('gs-title', 'gs-caption', 'gs-edge') for c in cls):
            return
        if tag == 'text':
            raw = ''.join(e.itertext())
            txt = ' '.join(raw.replace('\n', ' ').replace('\t', ' ').split())
            if txt:
                labels.append(txt)
            return
        for c in list(e):
            walk(c)

    walk(root)
    return labels[:limit]


def _read_source_svg(source, base_dir):
    if not isinstance(source, str) or not source.strip():
        return None
    if not source.lower().strip().endswith(('.svg', '.svgz')) and '<' not in source:
        return None
    cands = [source]
    if base_dir and not os.path.isabs(source):
        cands.insert(0, os.path.join(base_dir, source))
    for cand in cands:
        try:
            if os.path.isfile(cand):
                with open(cand, 'r', encoding='utf8', errors='replace') as fh:
                    return fh.read()
        except OSError:
            pass
    return None


def adopt_case(case, case_id=None, direction_override=None, base_dir=None):
    warnings = []
    if not isinstance(case, dict):
        raise ValueError('case must be a JSON object')
    cid = case_id
    if cid is None:
        for k in ('case_id', 'caseId', 'id', '编号'):
            if isinstance(case.get(k), (str, int)):
                cid = str(case[k])
                break
    assets, assets_path, aw = extract_assets(case)
    warnings += aw
    fig_found = next(_iter_keyed(case, FIGURE_KEYS), None)
    figures = []
    fig_path = None
    if fig_found is None:
        warnings.append('no figure list found by heuristic keys; inspect case.json and build scene.json manually')
    else:
        fig_path = '.'.join(fig_found[2])
        figs_raw = []
        if isinstance(fig_found[1], list):
            figs_raw = list(fig_found[1])
        elif isinstance(fig_found[1], dict):
            for k, v in fig_found[1].items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault('id', str(k))
                    figs_raw.append(d)
                else:
                    figs_raw.append({'id': str(k), 'title': str(v) if isinstance(v, str) else None})
        for i, fr in enumerate(figs_raw):
            fig, fw = _parse_figure(fr, i)
            figures.append(fig)
            warnings += fw
        for fig in figures:
            inline = fig.pop('svg_inline', None)
            if fig.get('objects'):
                continue
            svg_text = inline if isinstance(inline, str) else _read_source_svg(fig.get('source'), base_dir)
            if isinstance(svg_text, str):
                labs = extract_svg_labels(svg_text)
                if labs:
                    fig['objects'] = [{'id': 'o%d' % (j + 1), 'label': lab, 'asset': None, 'role': None, 'note': None, 'count': 1} for j, lab in enumerate(labs)]
                    warnings.append('figure %s had no object list; extracted %d text labels from its source SVG (verify manually)' % (fig['id'], len(labs)))
    direction = direction_override or _norm_direction_local(_first_scalar(case, DIRECTION_KEYS) or '')
    if direction is None:
        for fr in figures:
            if fr.get('direction'):
                direction = fr['direction']
                break
    if direction is None:
        direction = 'lr'
    series_title = None
    for k in ('title', 'title_zh', 'name', 'task_title', '标题', '题目'):
        if isinstance(case.get(k), str) and case[k].strip():
            series_title = case[k].strip()
            break
    style_found = next(_iter_keyed(case, STYLE_KEYS), None) is not None
    contract_found = next(_iter_keyed(case, CONTRACT_KEYS), None) is not None
    consumed = set()
    for p in (fig_path, assets_path):
        if p:
            consumed.add(p.split('.')[0].split('[')[0])
    unmapped = [k for k in case.keys() if k not in consumed and _key(k) not in META_KEYS]
    scene = {
        'schema': 'graphics-series.scene/1',
        'case_id': cid,
        'series_title': series_title,
        'direction': direction,
        'assets': assets,
        'figures': figures,
        'adopt_report': {
            'source': 'case.json',
            'heuristic': True,
            'found': {'figures': len(figures), 'assets': len(assets), 'style_container': style_found, 'output_contract': contract_found},
            'paths': {'figures': fig_path, 'assets': assets_path},
            'unmapped_top_keys': unmapped,
            'warnings': warnings,
            'note': 'adopt 只按常见键名做启发式抽取；交付前必须对照 task.md 与 case.json 逐项复核编号、标签、数量、方向与图注。',
        },
    }
    return scene
import gs_icons


def _ntext(s):
    return ''.join(ch for ch in str(s).lower() if ch.isalnum())


def _words(s):
    return [w for w in ''.join(ch if ch.isalnum() else ' ' for ch in str(s).lower()).split() if w]


def _bigrams(s):
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _jaccard(a, b):
    A = _bigrams(a)
    B = _bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / float(len(A | B))


def _score_object(obj, a):
    label = str(obj.get('label') or '')
    role = str(obj.get('role') or '')
    ln = _ntext(label)
    rn = _ntext(role)
    if not ln and not rn:
        return None, None
    cands = []
    for s in [a.get('id'), a.get('name')] + list(a.get('aliases') or []):
        if isinstance(s, str) and s.strip():
            cn = _ntext(s)
            if cn:
                cands.append(cn)
    for cn in cands:
        if ln and ln == cn:
            return 100.0, 'exact'
    for cn in cands:
        if rn and rn == cn:
            return 85.0, 'role'
    typ = a.get('type')
    if isinstance(typ, str) and rn and _ntext(typ) == rn:
        return 80.0, 'role'
    best = None
    best_m = None
    for cn in cands:
        cjk1 = len(cn) == 1 and ord(cn) >= 0x4E00
        if len(cn) < 2 and not cjk1:
            continue
        if ln and (cn in ln or (ln in cn and len(ln) >= 2)):
            sc = 62.0 + 8.0 * min(len(cn), len(ln)) / float(max(len(cn), len(ln)))
            if best is None or sc > best:
                best, best_m = sc, 'contain'
        if rn and (cn in rn or (rn in cn and len(rn) >= 2)):
            sc = 55.0 + 8.0 * min(len(cn), len(rn)) / float(max(len(cn), len(rn)))
            if best is None or sc > best:
                best, best_m = sc, 'role_contain'
    if ln:
        pool = ''.join(cn for cn in cands)
        j = _jaccard(ln, pool)
        if j >= 0.34:
            sc = 40.0 + 25.0 * j
            if best is None or sc > best:
                best, best_m = sc, 'overlap'
    words = set(w for w in _words(label + ' ' + role) if len(w) >= 2)
    pool_words = set()
    for s in [a.get('id'), a.get('name'), a.get('type')] + list(a.get('aliases') or []):
        if isinstance(s, str):
            pool_words.update(w for w in _words(s) if len(w) >= 2)
    shared = words & pool_words
    if best is not None and shared:
        best = min(99.0, best + 4.0 * len(shared))
    elif best is None and shared:
        sc = 35.0 + 7.0 * len(shared)
        if sc >= MATCH_THRESHOLD:
            best, best_m = sc, 'keyword'
    if best is None:
        return None, None
    return best, best_m


def _resolve_icon(asset):
    for probe in (asset.get('icon_hint'), asset.get('type'), asset.get('name'), asset.get('id')):
        if isinstance(probe, str) and probe.strip():
            ic = gs_icons.match_icon(probe)
            if ic != 'generic':
                return ic
    return 'generic'


def match_assets(scene, style, prior=None):
    palette_slots = list(style.get('palette_slots') or ['primary'])
    assets = [dict(a) for a in (scene.get('assets') or []) if isinstance(a, dict)]
    warnings = []
    prior_assets = {}
    prior_pairs = {}
    if isinstance(prior, dict):
        for pa in prior.get('assets') or []:
            if isinstance(pa, dict) and pa.get('id'):
                prior_assets[str(pa['id'])] = pa
        for pm in prior.get('mappings') or []:
            if isinstance(pm, dict) and pm.get('figure') is not None and pm.get('object') is not None and pm.get('asset'):
                prior_pairs[(str(pm['figure']), str(pm['object']))] = pm
    if not assets:
        seen = []
        for fig in scene.get('figures', []):
            for obj in fig.get('objects', []) or []:
                hid = obj.get('asset')
                if hid and str(hid) not in seen:
                    seen.append(str(hid))
        for hid in seen:
            assets.append({'id': hid, 'name': hid, 'aliases': [], 'type': None, 'icon_hint': None, 'count': None, 'palette_slot_hint': None, 'source': None})
        if assets:
            warnings.append('scene has no assets catalog; synthesized %d assets from object hints' % len(assets))
    if not assets:
        seen_labels = []
        for fig in scene.get('figures', []):
            for obj in fig.get('objects', []) or []:
                lab = str(obj.get('label') or obj.get('id') or '').strip()
                if lab and lab not in seen_labels:
                    seen_labels.append(lab)
        for i, lab in enumerate(seen_labels):
            assets.append({'id': 'auto-%02d' % (i + 1), 'name': lab, 'aliases': [], 'type': None, 'icon_hint': None, 'count': None, 'palette_slot_hint': None, 'source': None})
        if assets:
            warnings.append('scene has no assets catalog or hints; synthesized %d assets from object labels (verify mapping manually)' % len(assets))
    cycle = 0
    for a in assets:
        pa = prior_assets.get(str(a.get('id'))) or {}
        hint = a.get('palette_slot_hint') or a.get('palette_slot')
        if not (isinstance(hint, str) and hint in palette_slots) and isinstance(pa.get('palette_slot'), str) and pa.get('palette_slot') in palette_slots:
            hint = pa.get('palette_slot')
        if isinstance(hint, str) and hint in palette_slots:
            slot = hint
        else:
            slot = palette_slots[cycle % len(palette_slots)]
            cycle += 1
        a['palette_slot'] = slot
        a['icon'] = _resolve_icon(a)
        if a['icon'] == 'generic' and pa.get('icon'):
            pic = gs_icons.resolve_icon_key(str(pa.get('icon')))
            if pic != 'generic':
                a['icon'] = pic
    asset_index = {a['id']: a for a in assets}
    ledger = {}
    for a in assets:
        ledger[a['id']] = {'id': a['id'], 'name': a.get('name'), 'type': a.get('type'), 'icon': a['icon'],
                           'palette_slot': a['palette_slot'], 'available': a.get('count'), 'used_total': 0,
                           'used_by_figures': [], 'unused': True, 'source': a.get('source')}
    mappings = []
    unresolved = []
    seen_pairs = set()
    total_objects = 0
    for fig in scene.get('figures', []):
        fid = str(fig.get('id'))
        for obj in fig.get('objects', []) or []:
            total_objects += 1
            oid = str(obj.get('id'))
            label = obj.get('label') or oid
            count = int(obj.get('count') or 1)
            key = (fid, oid)
            if key in seen_pairs:
                warnings.append('duplicate object id %s in figure %s; mapping keeps first' % (oid, fid))
                continue
            seen_pairs.add(key)
            explicit = obj.get('asset') or obj.get('asset_id')
            rec = None
            if explicit:
                if str(explicit) in asset_index:
                    a = asset_index[str(explicit)]
                    rec = {'figure': fid, 'object': oid, 'label': label, 'asset': a['id'], 'asset_name': a.get('name'),
                           'icon': a['icon'], 'palette_slot': a['palette_slot'], 'method': 'explicit', 'score': 100.0, 'instances': count}
                else:
                    unresolved.append({'figure': fid, 'object': oid, 'label': label, 'best_candidate': str(explicit), 'best_score': 0, 'reason': 'explicit asset id not found in catalog'})
                    continue
            elif (fid, oid) in prior_pairs and str(prior_pairs[(fid, oid)].get('asset')) in asset_index:
                a = asset_index[str(prior_pairs[(fid, oid)]['asset'])]
                rec = {'figure': fid, 'object': oid, 'label': label, 'asset': a['id'], 'asset_name': a.get('name'),
                       'icon': a['icon'], 'palette_slot': a['palette_slot'], 'method': 'reuse', 'score': 100.0, 'instances': count}
            else:
                best = None
                for a in assets:
                    score, method = _score_object(obj, a)
                    if score is None:
                        continue
                    if best is None or score > best[0]:
                        best = (score, method, a)
                if best and best[0] >= MATCH_THRESHOLD:
                    a = best[2]
                    rec = {'figure': fid, 'object': oid, 'label': label, 'asset': a['id'], 'asset_name': a.get('name'),
                           'icon': a['icon'], 'palette_slot': a['palette_slot'], 'method': best[1], 'score': round(float(best[0]), 1), 'instances': count}
                else:
                    probe = ('%s %s' % (label, obj.get('role') or '')).strip()
                    ic = gs_icons.match_icon(probe) if probe else 'generic'
                    picked = None
                    if ic != 'generic':
                        cands = [x for x in assets if x.get('icon') == ic]
                        if len(cands) == 1:
                            picked = (cands[0], 50.0, 'icon')
                        elif len(cands) > 1:
                            scored = []
                            for x in cands:
                                sc = _score_object(obj, x)[0] or 0.0
                                scored.append((sc, x))
                            scored.sort(key=lambda t: -t[0])
                            if scored[0][0] > 0 and scored[0][0] > scored[1][0]:
                                picked = (scored[0][1], max(float(MATCH_THRESHOLD), scored[0][0]), 'icon+text')
                    if picked:
                        a = picked[0]
                        rec = {'figure': fid, 'object': oid, 'label': label, 'asset': a['id'], 'asset_name': a.get('name'),
                               'icon': a['icon'], 'palette_slot': a['palette_slot'], 'method': picked[2], 'score': round(float(picked[1]), 1), 'instances': count}
                    else:
                        unresolved.append({'figure': fid, 'object': oid, 'label': label, 'best_candidate': best[2]['id'] if best else None,
                                           'best_score': round(float(best[0]), 1) if best else 0, 'reason': 'no asset matched above threshold %d' % MATCH_THRESHOLD})
                        continue
            mappings.append(rec)
            led = ledger[rec['asset']]
            led['used_total'] += count
            if fid not in led['used_by_figures']:
                led['used_by_figures'].append(fid)
    assets_out = []
    for a in assets:
        led = ledger[a['id']]
        led['unused'] = led['used_total'] == 0
        if led['available'] is not None and led['used_total'] > led['available']:
            warnings.append('asset %s used %d times > available %d; quantity conflict flagged' % (a['id'], led['used_total'], led['available']))
        assets_out.append(led)
    return {
        'schema': 'graphics-series.assets/1',
        'case_id': scene.get('case_id'),
        'threshold': MATCH_THRESHOLD,
        'assets': assets_out,
        'mappings': mappings,
        'unresolved': unresolved,
        'warnings': warnings,
        'summary': {'objects': total_objects, 'mapped': len(mappings), 'unresolved': len(unresolved),
                    'assets_total': len(assets_out), 'assets_used': len([x for x in assets_out if not x['unused']]),
                    'assets_unused': len([x for x in assets_out if x['unused']])},
    }
CONTRACT_META = _norm_keys(['description', 'desc', 'note', 'notes', 'type', 'types', 'schema', 'version', 'format', 'formats', 'example', 'examples', 'filename', 'path', 'comment', '说明', '备注', '格式', '文件名', '是否必需', 'title', 'name', 'kind', 'hint', 'hints', 'purpose'])
CONTRACT_WRAPPERS = _norm_keys(['result', 'resultjson', 'result_json', 'output', 'outputs', 'fields', 'properties', 'contract', 'result_schema', 'schema_fields', 'output_fields', '契约', '字段', 'deliverables'])
REQUIRED_LIST_KEYS = _norm_keys(['required_fields', 'requiredfields', 'required', '必须字段', '必需字段', 'result_fields'])
CONTRACT_FILE_KEYS = _norm_keys(['required_files', 'required_outputs', 'required_artifacts', 'required_deliverables', 'output_files', 'files', 'artifacts', 'file_list', 'deliverable_files', '输出文件', '必需文件', '交付文件', '文件清单'])
FILE_EXTS = ('.svg', '.png', '.json', '.pdf', '.md', '.csv', '.txt', '.tif', '.tiff', '.jpg', '.jpeg', '.eps')


def _looks_like_file(s):
    if not isinstance(s, str):
        return False
    t = s.strip().lower()
    if not t or len(t) > 120 or ' ' in t.strip():
        return False
    return '/' in t or chr(92) in t or t.endswith(FILE_EXTS)


def _is_field_name(k):
    if not isinstance(k, str) or not k.strip() or k.startswith('_'):
        return False
    return all(ord(c) > 0x2E80 or c.isalnum() or c in '_.-' for c in k)


def parse_contract(case):
    found = next(_iter_keyed(case, CONTRACT_KEYS), None)
    if found is None:
        return {'found': False, 'path': None, 'required': [], 'files': [], 'raw': None, 'warnings': ['no output_contract-like key found']}
    spec = found[1]
    path = '.'.join(found[2])
    required = []
    files = []
    warnings = []

    def add(name):
        if isinstance(name, str):
            name = name.strip()
            if name and name not in required:
                required.append(name)

    def add_file(name):
        if isinstance(name, str):
            fp = name.strip().replace(chr(92), '/')
            if fp and len(fp) <= 120 and fp not in files:
                files.append(fp)

    def add_files_value(v, depth):
        if isinstance(v, str):
            if _looks_like_file(v):
                add_file(v)
            elif _is_field_name(v) and len(v) <= 60:
                add(v)
        elif isinstance(v, (list, tuple)):
            for it in v:
                add_files_value(it, depth + 1)
        elif isinstance(v, dict):
            for kk, vv in v.items():
                if isinstance(vv, str) and _looks_like_file(vv):
                    add_file(vv)
                elif isinstance(vv, str) and _looks_like_file(kk):
                    add_file(kk)
                elif isinstance(vv, dict):
                    got = False
                    for nk in ('path', 'file', 'name', '文件', '路径', '名称'):
                        if isinstance(vv.get(nk), str) and _looks_like_file(vv[nk]):
                            add_file(vv[nk])
                            got = True
                            break
                    if not got and _looks_like_file(kk):
                        add_file(kk)

    def walk_spec(o, depth=0):
        if depth > 4:
            return
        if isinstance(o, str):
            if _looks_like_file(o):
                add_file(o)
            elif _is_field_name(o) and len(o) <= 60:
                add(o)
            return
        if isinstance(o, list):
            for it in o:
                walk_spec(it, depth + 1)
            return
        if isinstance(o, dict):
            done_required = False
            for k, v in o.items():
                if _key(k) in CONTRACT_FILE_KEYS:
                    add_files_value(v, depth)
            for k, v in o.items():
                if _key(k) in REQUIRED_LIST_KEYS and isinstance(v, list):
                    for it in v:
                        if isinstance(it, str):
                            walk_spec(it, depth + 1)
                        elif isinstance(it, dict):
                            for nk in ('name', 'field', 'key', '字段', '名称'):
                                if isinstance(it.get(nk), str):
                                    add(it[nk])
                                    break
                    done_required = True
            wrappers = [(k, v) for k, v in o.items()
                        if _key(k) in CONTRACT_WRAPPERS and _key(k) not in REQUIRED_LIST_KEYS and isinstance(v, (list, dict))]
            if wrappers:
                for k, v in wrappers:
                    walk_spec(v, depth + 1)
                return
            if done_required:
                return
            for k, v in o.items():
                if _key(k) in CONTRACT_META or _key(k) in CONTRACT_FILE_KEYS or k.startswith('_'):
                    continue
                if _is_field_name(k):
                    add(k)

    walk_spec(spec)
    scalars = {}
    if isinstance(case, dict):
        for k, v in case.items():
            if isinstance(v, (str, int, float, bool)) and len(str(v)) <= 300:
                scalars[str(k)] = v
    return {'found': True, 'path': path, 'required': required, 'files': files, 'raw': spec, 'warnings': warnings,
            'case_scalars': scalars}


def _has_path(obj, dotted):
    cur = obj
    for part in str(dotted).split('.'):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False
    return True


def _file_known(fp, known):
    fn = str(fp).strip().replace(chr(92), '/').lower()
    while fn.startswith('./'):
        fn = fn[2:]
    fn = fn.lstrip('/')
    if not fn:
        return False
    for k in known:
        kn = str(k).strip().replace(chr(92), '/').lower()
        while kn.startswith('./'):
            kn = kn[2:]
        kn = kn.lstrip('/')
        if not kn:
            continue
        if fn == kn or fn.endswith('/' + kn) or kn.endswith('/' + fn):
            return True
    return False


def check_contract(parsed, result, outdir=None):
    if not isinstance(parsed, dict) or not parsed.get('found'):
        return {'parsed': False, 'required': 0, 'present': [], 'missing': [], 'files_required': 0, 'files_present': [], 'files_missing': [],
                'note': 'no parseable output_contract; review case task.md manually'}
    present = []
    missing = []
    for name in parsed.get('required', []):
        if isinstance(result, dict) and _has_path(result, name):
            present.append(name)
        else:
            missing.append(name)
    files_req = list(parsed.get('files') or [])
    files_present = []
    files_missing = []
    known = set(['result.json'])
    if isinstance(result, dict):
        for key in ('figure_files', 'preview_files', 'output_files'):
            for fp in result.get(key) or []:
                if isinstance(fp, str):
                    known.add(fp.strip().lstrip('./'))
        for key in ('style_config_path', 'asset_mapping_path', 'manifest_path'):
            v = result.get(key)
            if isinstance(v, str):
                known.add(v.strip().lstrip('./'))
    if isinstance(outdir, str) and os.path.isdir(outdir):
        for root, dirs, fnames in os.walk(outdir):
            for fn in fnames:
                rel = os.path.relpath(os.path.join(root, fn), outdir).replace(os.sep, '/')
                known.add(rel)
    for fp in files_req:
        if _file_known(fp, known):
            files_present.append(fp)
        else:
            files_missing.append(fp)
    return {'parsed': True, 'required': len(parsed.get('required', [])), 'present': present, 'missing': missing,
            'files_required': len(files_req), 'files_present': files_present, 'files_missing': files_missing}
