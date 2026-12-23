"""gb_plan.py - CLI for G04 scientific-figure label correction and zh/en/bilingual layout.

Subcommands: inspect, plan, prompt, preview, verify, result, demo.
Python 3.10+, standard library only, offline, deterministic, UTF-8 without BOM.
"""
import argparse
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import gb_layout as L
import gb_text as T

CHALLENGE_ID = 'challenge-f2630d48'
IMAGE_EXT = ('.png', '.jpg', '.jpeg', '.webp', '.tif', '.tiff', '.bmp', '.gif', '.pdf')
PREVIEW_EXT = ('.svg',)

LABEL_KEYS = ['labels', 'targets', 'text_labels', 'annotations', 'items', 'label_corrections', 'labels_to_fix', 'replacements', '\u76ee\u6807\u6807\u7b7e', '\u6807\u7b7e', '\u4efb\u52a1\u6807\u7b7e']
REQ_OBJ_KEYS = ['required', 'required_text', 'correct_text', 'corrected_text', 'new_text', 'replace_with', 'replace_text', 'target_text', 'text_fix', 'fixed_text', '\u66ff\u6362\u6587\u5b57', '\u51c6\u786e\u6587\u5b57', '\u6b63\u786e\u6587\u5b57', '\u4fee\u6b63\u6587\u5b57', '\u65b0\u6587\u5b57']
REQ_DICT_KEYS = ['required_texts', 'texts', 'translation', 'translations', '\u4e2d\u82f1\u5bf9\u7167']
ZH_KEYS = ['zh_text', 'text_zh', 'chinese', 'chinese_text', 'zh', 'cn', '\u4e2d\u6587', '\u4e2d\u6587\u6587\u5b57']
EN_KEYS = ['en_text', 'text_en', 'english', 'english_text', 'en', 'eng', '\u82f1\u6587', '\u82f1\u6587\u6587\u5b57']
BOX_KEYS = ['box', 'bbox', 'rect', 'region', 'text_box', 'text_region', 'position', '\u4f4d\u7f6e', '\u533a\u57df', '\u6587\u5b57\u533a\u57df', '\u6587\u672c\u6846']
ANCHOR_KEYS = ['anchor', 'anchor_point', 'arrow_tip', 'leader_end', 'pointer', 'leader_to', '\u6307\u5411\u70b9', '\u7bad\u5934\u6307\u5411', '\u5f15\u7ebf\u7aef\u70b9']


def _num(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str):
        try:
            return float(x.strip())
        except ValueError:
            return None
    return None


def pick(d, keys, default=None):
    if not isinstance(d, dict):
        return default
    for k in keys:
        if k in d:
            return d[k]
    low = {str(k).lower(): k for k in d}
    for k in keys:
        lk = k.lower()
        if lk in low:
            return d[low[lk]]
    return default


def normalize_order(order, s=''):
    o = str(order or '').strip().lower()
    if o in ('en_first', 'en-zh', 'en_zh', 'en+zh', 'english_first', 'en_top', 'en_on_top', '\u82f1\u5148', '\u82f1\u4e0a\u4e2d\u4e0b', '\u82f1\u6587\u5728\u4e0a'):
        return 'en_first'
    if o in ('zh_first', 'zh-en', 'zh_en', 'zh+en', 'zh_on_top', 'zh_top', '\u4e2d\u5148', '\u4e2d\u4e0a\u82f1\u4e0b', '\u4e2d\u6587\u5728\u4e0a'):
        return 'zh_first'
    ss = str(s or '')
    low = ss.lower()
    if 'en_first' in low or 'en-zh' in low or 'en_zh' in low or 'en+zh' in low or '\u82f1\u4e0a' in ss or '\u82f1\u5148' in ss or '\u82f1\u6587\u5728\u4e0a' in ss:
        return 'en_first'
    if 'zh_first' in low or 'zh-en' in low or 'zh_en' in low or 'zh+en' in low or '\u4e2d\u4e0a' in ss or '\u4e2d\u5148' in ss or '\u4e2d\u6587\u5728\u4e0a' in ss:
        return 'zh_first'
    return 'zh_first'


def parse_lang(raw):
    if isinstance(raw, dict):
        tgt = pick(raw, ['target', 'language', 'version', 'lang', '\u8bed\u8a00'], None)
        ordv = pick(raw, ['order', 'label_order', '\u987a\u5e8f'], None)
        if tgt is not None:
            lang, o2 = parse_lang(tgt)
            return lang, normalize_order(ordv, str(ordv or o2))
        raw = ' '.join(str(v) for v in raw.values())
    s = str(raw or '').strip()
    if not s:
        return None, 'zh_first'
    low = s.lower()
    lang = None
    if 'bilingual' in low or '\u53cc\u8bed' in s or 'both' in low or ('zh' in low and 'en' in low) or ('\u4e2d' in s and '\u82f1' in s):
        lang = 'bilingual'
    elif low in ('zh', 'cn', 'zh-cn', 'zh_cn', 'chinese', '\u4e2d\u6587', '\u4e2d\u6587\u7248', '\u7b80\u4f53\u4e2d\u6587', '\u6c49\u8bed') or '\u4e2d\u6587' in s or '\u6c49\u8bed' in s:
        lang = 'zh'
    elif low in ('en', 'eng', 'english', 'en-us', 'en_us', '\u82f1\u6587', '\u82f1\u6587\u7248', '\u82f1\u8bed') or '\u82f1\u6587' in s or '\u82f1\u8bed' in s:
        lang = 'en'
    else:
        has_en = re.search(r'(^|[^a-z])en([^a-z]|$)', low) is not None
        has_zh = re.search(r'(^|[^a-z])(zh|cn)([^a-z]|$)', low) is not None
        if has_en and has_zh:
            lang = 'bilingual'
        elif has_zh:
            lang = 'zh'
        elif has_en:
            lang = 'en'
    return lang, normalize_order(None, s)


def parse_canvas(raw):
    if isinstance(raw, dict):
        w = _num(pick(raw, ['width', 'w', '\u5bbd'], None))
        h = _num(pick(raw, ['height', 'h', '\u9ad8'], None))
        if w and h and w > 0 and h > 0:
            return {'width': int(round(w)), 'height': int(round(h)), 'unit': 'px'}
    elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
        w, h = _num(raw[0]), _num(raw[1])
        if w and h and w > 0 and h > 0:
            return {'width': int(round(w)), 'height': int(round(h)), 'unit': 'px'}
    elif isinstance(raw, str):
        m = re.search(r'(\d+(?:\.\d+)?)\s*[x\u00d7*]\s*(\d+(?:\.\d+)?)', raw)
        if m:
            return {'width': int(float(m.group(1))), 'height': int(float(m.group(2))), 'unit': 'px'}
    return None


def norm_box(v, canvas=None):
    if v is None:
        return None
    if isinstance(v, (list, tuple)) and len(v) == 4:
        raw = {'x': v[0], 'y': v[1], 'w': v[2], 'h': v[3]}
    elif isinstance(v, dict):
        raw = v
    else:
        return None
    low = {str(k).lower(): val for k, val in raw.items()}

    def g(keys):
        for k in keys:
            if k in low and _num(low[k]) is not None:
                return _num(low[k])
        return None

    x = g(['x', 'left', 'x0', 'xmin'])
    y = g(['y', 'top', 'y0', 'ymin'])
    x2 = g(['x2', 'right', 'xmax'])
    y2 = g(['y2', 'bottom', 'ymax'])
    w = g(['w', 'width', '\u5bbd'])
    h = g(['h', 'height', '\u9ad8'])
    if x is None and x2 is not None and w is not None:
        x = x2 - w
    if y is None and y2 is not None and h is not None:
        y = y2 - h
    if w is None and x is not None and x2 is not None:
        w = x2 - x
    if h is None and y is not None and y2 is not None:
        h = y2 - y
    if x is None or y is None or w is None or h is None:
        return None
    out = {'x': x, 'y': y, 'w': w, 'h': h}
    if out['w'] < 0:
        out['x'] = out['x'] + out['w']
        out['w'] = -out['w']
    if out['h'] < 0:
        out['y'] = out['y'] + out['h']
        out['h'] = -out['h']
    if canvas and canvas.get('width', 0) > 2 and canvas.get('height', 0) > 2 and all(0 <= out[k] <= 1.0 for k in ('x', 'y', 'w', 'h')) and out['w'] < 1 and out['h'] < 1:
        out = {'x': out['x'] * canvas['width'], 'y': out['y'] * canvas['height'], 'w': out['w'] * canvas['width'], 'h': out['h'] * canvas['height']}
    return out


def norm_point(v, canvas=None):
    if v is None:
        return None
    if isinstance(v, (list, tuple)) and len(v) >= 2:
        x, y = _num(v[0]), _num(v[1])
    elif isinstance(v, dict):
        low = {str(k).lower(): val for k, val in v.items()}
        x = _num(next((low[k] for k in ('x', 'left', 'x0') if k in low), None))
        y = _num(next((low[k] for k in ('y', 'top', 'y0') if k in low), None))
    else:
        return None
    if x is None or y is None:
        return None
    if canvas and canvas.get('width', 0) > 2 and canvas.get('height', 0) > 2 and 0 <= x <= 1.0 and 0 <= y <= 1.0:
        x = x * canvas['width']
        y = y * canvas['height']
    return {'x': round(x, 1), 'y': round(y, 1)}


def parse_glossary(raw):
    gl = {}
    if isinstance(raw, dict):
        zh = pick(raw, ['zh', 'cn', '\u4e2d\u6587'], None)
        en = pick(raw, ['en', 'eng', '\u82f1\u6587'], None)
        if isinstance(zh, str) and isinstance(en, str):
            gl[T.loose_key(zh)] = (zh, en)
            gl[T.loose_key(en)] = (zh, en)
            return gl
        for k, v in raw.items():
            if isinstance(v, str):
                gl[T.loose_key(str(k))] = (str(k), v)
                gl[T.loose_key(v)] = (str(k), v)
        return gl
    if not isinstance(raw, list):
        return gl
    for item in raw:
        if isinstance(item, dict):
            zh = pick(item, ['zh', 'cn', 'term_zh', 'chinese', '\u4e2d\u6587', '\u4e2d'], None)
            en = pick(item, ['en', 'eng', 'term_en', 'english', '\u82f1\u6587', '\u82f1'], None)
            if isinstance(zh, str) and isinstance(en, str):
                gl[T.loose_key(zh)] = (zh, en)
                gl[T.loose_key(en)] = (zh, en)
        elif isinstance(item, (list, tuple)) and len(item) >= 2 and isinstance(item[0], str) and isinstance(item[1], str):
            zh, en = item[0], item[1]
            gl[T.loose_key(zh)] = (zh, en)
            gl[T.loose_key(en)] = (zh, en)
    return gl


def normalize_case(case):
    if not isinstance(case, dict):
        raise ValueError('case.json must be a JSON object')
    warnings = []
    roots = [case]
    for nk in ('case', 'input', 'task', 'spec', 'request', 'payload'):
        if isinstance(case.get(nk), dict):
            roots.append(case[nk])

    def cget(keys, default=None):
        for r in roots:
            v = pick(r, keys, None)
            if v is not None:
                return v
        return default

    case_id = cget(['case_id', 'caseId', 'id', '\u6848\u4f8b\u7f16\u53f7'], None)
    case_id = None if case_id is None else str(case_id)
    raw_lang = cget(['output_language', 'target_language', 'language_version', 'language', 'lang', '\u8bed\u8a00\u7248\u672c', '\u76ee\u6807\u8bed\u8a00', '\u8f93\u51fa\u8bed\u8a00', '\u8bed\u8a00'], None)
    lang, order = parse_lang(raw_lang)
    explicit_order = cget(['order', 'label_order', 'bilingual_order', '\u8bed\u8a00\u987a\u5e8f', '\u6392\u5217\u987a\u5e8f'], None)
    if explicit_order is not None:
        order = normalize_order(explicit_order, str(explicit_order))
    canvas = parse_canvas(cget(['canvas', 'image_size', 'figure_size', 'canvas_size', '\u5c3a\u5bf8', '\u753b\u5e03'], None))
    if canvas is None:
        w = _num(cget(['image_width', 'width'], None))
        h = _num(cget(['image_height', 'height'], None))
        if w and h and w > 0 and h > 0:
            canvas = {'width': int(round(w)), 'height': int(round(h)), 'unit': 'px'}
    raw_fonts = cget(['fonts', 'font', '\u5b57\u4f53'], None)
    fonts = {'zh': 'Noto Sans CJK SC', 'en': 'Arial'}
    if isinstance(raw_fonts, str) and raw_fonts.strip():
        fonts = {'zh': raw_fonts.strip(), 'en': raw_fonts.strip()}
    elif isinstance(raw_fonts, dict):
        fz = pick(raw_fonts, ['zh', 'cn', 'chinese', '\u4e2d\u6587', 'default', 'all'], None)
        fe = pick(raw_fonts, ['en', 'eng', 'english', '\u82f1\u6587', 'default', 'all'], None)
        if isinstance(fz, str) and fz:
            fonts['zh'] = fz
        if isinstance(fe, str) and fe:
            fonts['en'] = fe
    style = {}
    raw_style = cget(['style', 'layout_style', 'layout', '\u6392\u7248'], None)
    if isinstance(raw_style, dict):
        for k in L.STYLE_KEYS:
            v = _num(pick(raw_style, [k], None))
            if v is not None and v > 0:
                style[k] = v
    gl = parse_glossary(cget(['glossary', 'translations', 'terminology', 'term_pairs', '\u4e2d\u82f1\u5bf9\u7167', '\u672f\u8bed\u8868'], None))
    raw_labels = cget(LABEL_KEYS, None)
    if isinstance(raw_labels, dict):
        items = []
        for k, v in raw_labels.items():
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault('id', k)
                items.append(d)
            else:
                items.append({'id': k, 'text': v})
        raw_labels = items
    if not isinstance(raw_labels, list) or not raw_labels:
        raise ValueError('no labels found in case.json (looked for keys: ' + ', '.join(LABEL_KEYS[:8]) + ')')
    default_size = _num(cget(['default_font_size', 'font_size', 'base_font_size', '\u5b57\u53f7'], None))
    labels = []
    for idx, rl in enumerate(raw_labels):
        if not isinstance(rl, dict):
            rl = {'text': str(rl)}
        lw = []
        lid = str(pick(rl, ['id', 'label_id', 'name', 'tag', '\u7f16\u53f7'], 'L%d' % (idx + 1)))
        original = pick(rl, ['original_text', 'original', 'old_text', 'current_text', 'wrong_text', 'ocr_text', '\u539f\u6587\u5b57', '\u539f\u6587', '\u8bef\u5199', '\u65e7\u6587\u5b57', 'text'], '')
        original = original if isinstance(original, str) else ('' if original is None else str(original))
        req = {}
        plain = None
        for cand in (pick(rl, REQ_OBJ_KEYS, None), pick(rl, REQ_DICT_KEYS, None)):
            if isinstance(cand, dict):
                zh = pick(cand, ZH_KEYS, None)
                en = pick(cand, EN_KEYS, None)
                if isinstance(zh, str) and zh:
                    req['zh'] = zh
                if isinstance(en, str) and en:
                    req['en'] = en
            elif isinstance(cand, str) and cand.strip() and plain is None:
                plain = cand
        zh = pick(rl, ZH_KEYS, None)
        en = pick(rl, EN_KEYS, None)
        if isinstance(zh, str) and zh:
            req['zh'] = zh
        if isinstance(en, str) and en:
            req['en'] = en
        if plain is not None:
            detect = T.detect_language(plain)
            if lang == 'zh':
                req.setdefault('zh', plain)
            elif lang == 'en':
                req.setdefault('en', plain)
            elif detect in ('zh', 'mixed') or T.cjk_count(plain) > 0:
                req.setdefault('zh', plain)
            else:
                req.setdefault('en', plain)
        for lg in ('zh', 'en'):
            if lg not in req and req:
                other = 'en' if lg == 'zh' else 'zh'
                v = req.get(other)
                if v and T.loose_key(v) in gl:
                    zhv, env = gl[T.loose_key(v)]
                    req[lg] = zhv if lg == 'zh' else env
                    lw.append('translation_from_glossary_exact:' + lg)
        if not req and original:
            if T.cjk_count(original) > 0:
                req['zh'] = original
            else:
                req['en'] = original
            lw.append('no_replacement_text_assumed_unchanged')
        box_raw = pick(rl, BOX_KEYS, None)
        anc_raw = pick(rl, ANCHOR_KEYS, None)
        box = norm_box(box_raw, canvas)
        anchor = norm_point(anc_raw, canvas)
        base = _num(pick(rl, ['base_font_size', 'font_size', 'font_px', 'size', '\u5b57\u53f7'], None))
        ml = _num(pick(rl, ['max_lines', 'max_line_count', 'lines', '\u884c\u6570'], None))
        al = pick(rl, ['align', 'alignment', '\u5bf9\u9f50'], None)
        rot = _num(pick(rl, ['rotation', 'rotate', 'angle', '\u65cb\u8f6c'], None))
        if rot:
            lw.append('rotated_label_manual_check')
        lfont = pick(rl, ['font', 'font_family', '\u5b57\u4f53'], None)
        ff = {'zh': fonts['zh'], 'en': fonts['en']}
        if isinstance(lfont, str) and lfont:
            ff = {'zh': lfont, 'en': lfont}
        elif isinstance(lfont, dict):
            fz = pick(lfont, ['zh', 'cn', '\u4e2d\u6587'], None)
            fe = pick(lfont, ['en', '\u82f1\u6587'], None)
            if isinstance(fz, str) and fz:
                ff['zh'] = fz
            if isinstance(fe, str) and fe:
                ff['en'] = fe
        labels.append({'id': lid, 'original_text': original, 'required': req, 'box': box, 'anchor': anchor,
                       'base_font_size': base, 'max_lines': int(ml) if ml else None,
                       'align': str(al) if isinstance(al, str) and al else None,
                       'font_family': ff, 'warnings': lw, 'raw_index': idx,
                       '_box_raw': box_raw, '_anchor_raw': anc_raw})
    if canvas is None:
        xs = [l['box']['x'] + l['box']['w'] for l in labels if l.get('box')]
        ys = [l['box']['y'] + l['box']['h'] for l in labels if l.get('box')]
        if xs and ys and max(xs) > 2 and max(ys) > 2:
            canvas = {'width': int(max(xs) * 1.25) + 1, 'height': int(max(ys) * 1.25) + 1, 'unit': 'px'}
            warnings.append('canvas_inferred')
            for l in labels:
                if l.get('_box_raw') is not None:
                    lb = norm_box(l['_box_raw'], canvas)
                    if lb:
                        l['box'] = lb
                if l.get('_anchor_raw') is not None:
                    la = norm_point(l['_anchor_raw'], canvas)
                    if la:
                        l['anchor'] = la
    missing = [l['id'] for l in labels if not isinstance(l.get('box'), dict) or l['box']['w'] <= 0 or l['box']['h'] <= 0]
    if missing:
        raise ValueError('labels without a valid box/position: ' + ', '.join(missing) + '; add box {x,y,w,h} in pixels (read the image first)')
    if lang is None:
        orig_text = ' '.join(str(l.get('original_text') or '') for l in labels)
        if T.cjk_count(orig_text) > 0:
            lang = 'zh'
        else:
            keys = set()
            for l in labels:
                keys.update(k for k, v in l['required'].items() if v)
            lang = 'zh' if keys == {'zh'} else 'en'
        warnings.append('language_not_specified_assumed_original')
    raw_obs = cget(['obstacles', 'keep_clear', 'do_not_cover', 'protected_regions', 'forbidden_regions', '\u56fe\u5f62\u4fdd\u62a4\u533a', '\u4fdd\u62a4\u533a\u57df', '\u907f\u8ba9\u533a\u57df'], [])
    obstacles = []
    if isinstance(raw_obs, dict):
        tmp = []
        for k, v in raw_obs.items():
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault('id', k)
                tmp.append(d)
            else:
                tmp.append({'id': k, 'box': v})
        raw_obs = tmp
    for i, ob in enumerate(raw_obs or []):
        if isinstance(ob, dict):
            oid = str(pick(ob, ['id', 'name', 'label'], 'O%d' % (i + 1)))
            b = norm_box(pick(ob, BOX_KEYS, None), canvas)
            if b is None:
                b = norm_box(ob, canvas)
            if b:
                obstacles.append({'id': oid, 'box': b})
        else:
            b = norm_box(ob, canvas)
            if b:
                obstacles.append({'id': 'O%d' % (i + 1), 'box': b})
    for l in labels:
        l.pop('_box_raw', None)
        l.pop('_anchor_raw', None)
    if isinstance(raw_lang, str):
        lang_raw = raw_lang
    elif raw_lang is None:
        lang_raw = None
    else:
        lang_raw = json.dumps(raw_lang, ensure_ascii=False, sort_keys=True)
    return {'schema': 'gb-case/1', 'case_id': case_id,
            'challenge_id': str(cget(['challenge_id'], CHALLENGE_ID) or CHALLENGE_ID),
            'language': lang, 'order': order, 'language_raw': lang_raw,
            'canvas': canvas, 'fonts': fonts, 'style': style,
            'default_font_size': default_size,
            'labels': labels, 'obstacles': obstacles,
            'glossary_pairs': len(gl) // 2, 'warnings': warnings,
            'source_keys': sorted(str(k) for k in case.keys())}


def audit_spec(spec):
    out = []
    for lab in spec['labels']:
        for w in T.audit_text(lab.get('original_text'), lab.get('required'), spec['language']):
            d = dict(w)
            d['id'] = lab['id']
            out.append(d)
        for code in lab.get('warnings') or []:
            out.append({'id': lab['id'], 'code': code})
    for w in spec.get('warnings') or []:
        out.append({'id': None, 'code': w})
    return out


def contract_fields(case):
    oc = pick(case, ['output_contract', 'outputContract', 'contract'], None) if isinstance(case, dict) else None
    lists = []
    if isinstance(oc, dict):
        for k in ('required_fields', 'fields', 'required', 'keys', 'field_list', 'required_keys'):
            v = oc.get(k)
            if isinstance(v, list):
                lists.append(v)
                break
        if not lists:
            meta = {'type', 'version', 'description', 'notes', 'note', 'format', 'schema', 'artifacts', 'files', 'rules', 'instructions', 'path', 'paths'}
            ks = [k for k in oc.keys() if str(k).lower() not in meta]
            if ks:
                lists.append(ks)
    if isinstance(case, dict):
        for k in ('required_fields', 'output_fields'):
            v = case.get(k)
            if isinstance(v, list):
                lists.append(v)
                break
    names = []
    if lists:
        for it in lists[0]:
            if isinstance(it, str):
                names.append(it)
            elif isinstance(it, dict):
                n = pick(it, ['name', 'key', 'field', 'id'], None)
                if n:
                    names.append(str(n))
    return names, (oc if isinstance(oc, dict) else None)


def read_json(path):
    with open(path, 'r', encoding='utf-8-sig') as f:
        return json.load(f)


def write_text(path, text):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def write_json(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=1) + '\n')


def load_spec(case_path, lang=None, order=None):
    case = read_json(case_path)
    spec = normalize_case(case)
    if lang:
        l2, o2 = parse_lang(lang)
        if l2:
            spec['language'] = l2
        if o2 and not order:
            spec['order'] = o2
        if l2 and spec.get('language_raw') is None:
            spec['language_raw'] = lang
    if order:
        spec['order'] = normalize_order(order, str(order))
    return case, spec


def build_plan(case, spec):
    layout = L.plan_layout(spec)
    return {
        'schema': 'gb-plan/1',
        'case_id': spec.get('case_id'),
        'challenge_id': spec.get('challenge_id'),
        'language': spec['language'],
        'order': spec['order'],
        'language_raw': spec.get('language_raw'),
        'canvas': spec['canvas'],
        'fonts': spec['fonts'],
        'style': layout['style'],
        'default_font_size': spec.get('default_font_size'),
        'labels': layout['labels'],
        'obstacles': spec['obstacles'],
        'anchors': layout['anchors'],
        'violations': layout['violations'],
        'summary': layout['summary'],
        'text_warnings': audit_spec(spec),
        'naive': L.naive_eval(spec),
        'warnings': spec.get('warnings') or [],
        'glossary_pairs': spec.get('glossary_pairs', 0),
        'source_keys': spec.get('source_keys') or [],
    }


def cmd_inspect(args):
    case, spec = load_spec(args.case)
    fields, _oc = contract_fields(case)
    summary = {
        'schema': 'gb-inspect/1', 'case_id': spec['case_id'], 'challenge_id': spec['challenge_id'],
        'language': spec['language'], 'order': spec['order'], 'language_raw': spec['language_raw'],
        'canvas': spec['canvas'], 'fonts': spec['fonts'], 'style': spec['style'],
        'labels': [{'id': l['id'], 'original_text': l['original_text'], 'required': l['required'],
                    'box': L.round_box(l['box']), 'anchor': l['anchor'], 'base_font_size': l['base_font_size'],
                    'max_lines': l['max_lines'], 'warnings': l['warnings']} for l in spec['labels']],
        'obstacles': [{'id': o['id'], 'box': L.round_box(o['box'])} for o in spec['obstacles']],
        'glossary_pairs': spec['glossary_pairs'],
        'contract_fields': fields,
        'text_warnings': audit_spec(spec),
        'source_keys': spec['source_keys'],
    }
    if args.out:
        spec_out = {k: v for k, v in spec.items() if k not in ('source_keys', 'challenge_id', 'schema')}
        spec_out['labels'] = [{k: v for k, v in l.items() if k != 'raw_index'} for l in spec['labels']]
        spec_out['contract_fields'] = fields
        spec_out['text_warnings'] = summary['text_warnings']
        write_json(args.out, spec_out)
        summary['out'] = args.out
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


def cmd_plan(args):
    case, spec = load_spec(args.case, args.lang, args.order)
    if args.style:
        st = read_json(args.style)
        if isinstance(st, dict):
            for k in L.STYLE_KEYS:
                v = _num(st.get(k))
                if v is not None and v > 0:
                    spec['style'][k] = v
    plan = build_plan(case, spec)
    write_json(args.out, plan)
    brief = {'ok': True, 'out': args.out, 'case_id': plan['case_id'], 'language': plan['language'],
             'order': plan['order'], 'summary': plan['summary'], 'naive': plan['naive'],
             'violations': plan['violations'], 'text_warning_count': len(plan['text_warnings']),
             'labels': [{'id': l['id'], 'actions': l['actions'], 'font_size': l['font_size'],
                         'size_ratio': l['size_ratio'], 'lines': l['lines'], 'box': l['box'],
                         'warnings': l['warnings']} for l in plan['labels']]}
    print(json.dumps(brief, ensure_ascii=False, indent=1))
    return 0


def _lang_label(language, order):
    if language == 'zh':
        return 'zh 仅中文（不要出现英文对照行）'
    if language == 'en':
        return 'en English only (no Chinese characters)'
    return 'bilingual 中英双语（%s，%s）' % (order, 'zh 组在上、en 组在下' if order != 'en_first' else 'en 组在上、zh 组在下')


def build_prompt(plan):
    lang = plan['language']
    order = plan.get('order', 'zh_first')
    lines = []
    ap = lines.append
    ap('# 图像文字修正编辑指令 (image edit prompt)')
    ap('')
    ap('## 任务')
    ap('只修改下方清单列出的编号标签的文字区域。其余像素全部保持原样：曲线、数据点、坐标轴、刻度、图例、色标、颜色、箭头/引线、背景、其它标注与整体字体风格不得重绘、移动或删除。')
    ap('')
    ap('## 全局规则')
    ap('1. 输出语言版本：%s。只渲染清单中列出的文字；不要添加任何其他文字、翻译、说明、水印或签名。' % _lang_label(lang, order))
    ap('2. 逐字符精确复制新文字：保留大小写、空格、标点、上下标、正负号、单位与科学符号；不要自动改写单位或格式。')
    ap('3. 文字只允许出现在对应标签框内：按清单换行分行、按对齐方式排列、使用给定字号与行距；不得越出框外，不得遮挡框外图形或引线端点。')
    ap('4. 旧文字必须完全移除；文字区域用原图底色自然补全（inpaint），不留旧字残影、描边、阴影或方框。')
    ap('5. 若无法精确渲染某个字符或符号，保持该标签原样并在回复中说明，不得用近似字符替代。')
    ap('')
    glyphs = []
    seen = set()
    for lab in plan.get('labels') or []:
        for ch in lab.get('text') or '':
            o = ord(ch)
            if ch in '\u00b0\u00b1\u00d7\u03bc\u00b5\u00b7\u2212\u2013\u2014\u00b2\u00b3\u00b9' or 0x2070 <= o <= 0x209F:
                if ch not in seen:
                    seen.add(ch)
                    glyphs.append('- %s  (%s)' % (ch, T.glyph_name(ch)))
    if glyphs:
        ap('## 需要精确渲染的特殊字形 (exact glyphs)')
        lines.extend(glyphs)
        ap('')
    ap('## 标签编辑清单')
    for i, lab in enumerate(plan.get('labels') or [], 1):
        b = lab['box']
        ap('### %d) %s · box x=%.1f y=%.1f w=%.1f h=%.1f · align=%s · font_size=%dpx' % (i, lab['id'], b['x'], b['y'], b['w'], b['h'], lab.get('align') or 'center', lab['font_size']))
        if lab.get('original_text'):
            ap('- 原文字（需完全移除）: `%s`' % lab['original_text'].replace('`', "'"))
        for g in lab.get('line_groups') or []:
            fam = (lab.get('font_family') or {}).get(g['lang']) or plan['fonts'].get(g['lang']) or 'sans-serif'
            ap('- 新文字[%s]（font=%s, size=%dpx, %d 行，逐行原样渲染，换行处即行）:' % (g['lang'], fam, g['font_size'], g['n_lines']))
            ap('  ```')
            for ln in g['lines']:
                ap('  ' + ln)
            ap('  ```')
            ap('- 首行文字顶部 y≈%.1f，行高 %.1fpx' % (b['y'] + 4.0, g['font_size'] * float(plan['style']['line_height'])))
        a = lab.get('anchor')
        if a:
            ap('- 引线端点: (%.1f, %.1f)，位于标签框 %s 方向；不得移动、遮挡或覆盖该端点。' % (a['x'], a['y'], lab.get('anchor_dir') or 'near'))
        note = []
        if lab.get('actions'):
            note.append('actions=' + ','.join(lab['actions']))
        sh = lab.get('shift') or {}
        if sh.get('dx') or sh.get('dy'):
            note.append('shift=(dx=%.1f, dy=%.1f)' % (sh.get('dx', 0), sh.get('dy', 0)))
        if lab.get('warnings'):
            note.append('warnings=' + ','.join(lab['warnings']))
        if note:
            ap('- 备注: ' + '; '.join(note))
        ap('')
    ap('## 负向约束 (avoid)')
    ap('extra text, watermark, signature, changed axes, moved curves, new legend items, altered colors, misspelled symbols, missing subscripts/superscripts, translation not listed, text outside boxes, leftover old glyphs, blurry or distorted text')
    ap('')
    ap('## 编辑后自检')
    ap('- 逐标签核对文字与给定新文字逐字符一致（含上下标、度符号、±、×、μ）。')
    ap('- 确认只出现要求的语言版本（%s）；双语时两半齐全且顺序正确。' % lang)
    ap('- 确认文字在框内、换行与字号合理、不遮挡引线端点与图形。')
    ap('- 确认未列出的区域与修改前一致。')
    ap('')
    return '\n'.join(lines)


def cmd_prompt(args):
    plan = read_json(args.plan)
    text = build_prompt(plan)
    write_text(args.out, text)
    print(json.dumps({'ok': True, 'out': args.out, 'labels': len(plan.get('labels') or []), 'bytes': len(text.encode('utf-8')), 'language': plan.get('language'), 'order': plan.get('order')}, ensure_ascii=False))
    return 0


def _xml_escape(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def write_svg_preview(plan, path):
    W = int(plan['canvas']['width'])
    H = int(plan['canvas']['height'])
    lh = float(plan['style']['line_height'])
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (W, H, W, H),
             '<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>' % (W, H),
             '<text x="8" y="16" font-family="sans-serif" font-size="12" fill="#666666">layout preview of plan.json (text-only self-check, not the final figure)</text>']
    for ob in plan.get('obstacles') or []:
        b = ob['box']
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#f2f2f2" stroke="#999999" stroke-dasharray="6 4"/>' % (b['x'], b['y'], b['w'], b['h']))
        parts.append('<text x="%.1f" y="%.1f" font-family="sans-serif" font-size="11" fill="#999999">%s</text>' % (b['x'] + 4, b['y'] + 14, _xml_escape('obstacle:' + str(ob.get('id', '')))))
    for lab in plan.get('labels') or []:
        b = lab['box']
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="#3366cc" stroke-width="1.5"/>' % (b['x'], b['y'], b['w'], b['h']))
        a = lab.get('anchor')
        if a:
            parts.append('<circle cx="%.1f" cy="%.1f" r="3.5" fill="#cc3333"/>' % (a['x'], a['y']))
            cx = min(max(a['x'], b['x']), b['x'] + b['w'])
            cy = min(max(a['y'], b['y']), b['y'] + b['h'])
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#cc3333" stroke-width="1.2" stroke-dasharray="3 3"/>' % (cx, cy, a['x'], a['y']))
        y = b['y'] + 4.0
        for g in lab.get('line_groups') or []:
            s = int(g['font_size'])
            fam = (lab.get('font_family') or {}).get(g['lang']) or plan['fonts'].get(g['lang']) or 'sans-serif'
            for ln in g['lines']:
                y += s * lh
                parts.append('<text x="%.1f" y="%.1f" font-family="%s" font-size="%d" text-anchor="middle" fill="#111111">%s</text>' % (b['x'] + b['w'] / 2.0, y - s * (lh - 1.0), _xml_escape(fam), s, _xml_escape(ln)))
    parts.append('</svg>')
    write_text(path, '\n'.join(parts) + '\n')


def cmd_preview(args):
    plan = read_json(args.plan)
    write_svg_preview(plan, args.out)
    print(json.dumps({'ok': True, 'out': args.out, 'kind': 'layout_preview', 'labels': len(plan.get('labels') or [])}, ensure_ascii=False))
    return 0


def load_report(path, canvas=None):
    d = read_json(path)
    items = None
    if isinstance(d, list):
        items = d
    elif isinstance(d, dict):
        items = pick(d, ['labels', 'label_readback', 'readback', 'items', 'observed_labels', 'labels_checked', 'checks'], None)
        if isinstance(items, dict):
            tmp = []
            for k, v in items.items():
                if isinstance(v, dict):
                    dd = dict(v)
                    dd.setdefault('id', k)
                    tmp.append(dd)
                else:
                    tmp.append({'id': k, 'observed_text': v})
            items = tmp
        if items is None:
            items = [{'id': k, 'observed_text': v} for k, v in d.items() if isinstance(v, str)]
    by_id = {}
    for i, it in enumerate(items or []):
        if isinstance(it, str):
            by_id[str(i)] = {'observed_text': it, 'observed_box': None}
            continue
        if not isinstance(it, dict):
            continue
        lid = pick(it, ['id', 'label_id', 'name', 'label'], None)
        txt = pick(it, ['observed_text', 'text', 'rendered_text', 'readback', 'observed', 'ocr_text', 'actual_text'], None)
        if txt is None:
            lines = pick(it, ['observed_lines', 'lines'], None)
            if isinstance(lines, list):
                txt = '\n'.join(str(x) for x in lines)
        ob = norm_box(pick(it, ['observed_box', 'box', 'bbox', 'rect'], None), canvas)
        rec = {'observed_text': '' if txt is None else str(txt), 'observed_box': ob}
        if lid is not None:
            by_id[str(lid)] = rec
        else:
            by_id[str(i)] = rec
    return by_id, items or []


def verify_plan(plan, by_id):
    canvas = plan['canvas']
    obstacles = plan.get('obstacles') or []
    labels = plan.get('labels') or []
    anchors = [l['anchor'] for l in labels if l.get('anchor')]
    language = plan.get('language') or 'en'
    order = plan.get('order') or 'zh_first'
    failures = []
    per = []
    obs_boxes = {}
    for idx, lab in enumerate(labels):
        lid = lab['id']
        rec = by_id.get(lid)
        if rec is None:
            rec = by_id.get(str(idx))
        if rec is None:
            failures.append({'id': lid, 'check': 'present', 'detail': 'label not found in render report'})
            per.append({'id': lid, 'ok': False, 'checks': {'present': False}, 'issues': ['present']})
            continue
        item_fail = []
        obs = rec.get('observed_text') or ''
        res = T.check_rendered(lab.get('required'), obs, language, order)
        checks = {'present': True, 'text': bool(res['ok'])}
        if not res['ok']:
            for iss in res['issues']:
                item_fail.append({'check': 'text', 'detail': iss})
        ob = rec.get('observed_box')
        if ob is not None:
            pb = lab['box']
            tol = 6
            fits = ob['x'] >= pb['x'] - tol and ob['y'] >= pb['y'] - tol and ob['x'] + ob['w'] <= pb['x'] + pb['w'] + tol and ob['y'] + ob['h'] <= pb['y'] + pb['h'] + tol
            checks['fits_box'] = bool(fits)
            if not fits:
                item_fail.append({'check': 'fits_box', 'detail': {'observed': ob, 'planned': pb}})
            if not L.in_canvas(ob, canvas):
                checks['in_canvas'] = False
                item_fail.append({'check': 'in_canvas', 'detail': ob})
            for o in obstacles:
                if L.rects_intersect(ob, o['box'], 0):
                    item_fail.append({'check': 'covers_obstacle', 'detail': o.get('id', '?')})
            obs_boxes[lid] = ob
        else:
            obs_boxes[lid] = lab['box']
        per.append({'id': lid, 'ok': not item_fail, 'checks': checks, 'issues': sorted(set(f['check'] for f in item_fail))})
        for f in item_fail:
            d = {'id': lid}
            d.update(f)
            failures.append(d)
    keys = list(obs_boxes.keys())
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            if L.rects_intersect(obs_boxes[keys[i]], obs_boxes[keys[j]], 0):
                failures.append({'id': keys[i], 'check': 'label_overlap', 'detail': keys[j]})
    for lid in keys:
        for a in anchors:
            if L.point_in_rect(a, obs_boxes[lid], 0):
                failures.append({'id': lid, 'check': 'covers_anchor', 'detail': a})
    ok = not failures
    return {'schema': 'gb-verify/1', 'ok': ok, 'case_id': plan.get('case_id'), 'checked': len(labels),
            'passed': sum(1 for p in per if p['ok']), 'failures': failures, 'per_label': per}


def cmd_verify(args):
    plan = read_json(args.plan)
    by_id, _items = load_report(args.report, plan.get('canvas'))
    res = verify_plan(plan, by_id)
    if args.out:
        write_json(args.out, res)
    out = {'ok': res['ok'], 'checked': res['checked'], 'passed': res['passed'], 'failures': res['failures']}
    if args.out:
        out['out'] = args.out
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if res['ok'] else 2


ALIAS_FIELDS = {
    'labels': 'labels', 'label_results': 'labels', 'text_corrections': 'labels', 'corrections': 'labels', 'labels_checked': 'labels',
    'images': 'artifacts', 'output_images': 'artifacts', 'updated_images': 'artifacts', 'output_files': 'artifacts', 'files': 'artifacts', 'artifacts': 'artifacts',
    'verification': 'label_checks', 'label_check': 'label_checks', 'label_check_result': 'label_checks', 'check_result': 'label_checks',
    'checks': 'checks', 'language': 'language_version', 'output_language': 'language_version', 'language_version': 'language_version',
    'notes': 'uncertainties', 'uncertainties': 'uncertainties', 'status': 'status', 'summary': 'plan_summary',
}
LIMITATIONS = [
    'Font widths are deterministic em estimates; the verify readback is authoritative.',
    'Graphics preservation is not machine-verified; only text boxes may be edited and the result must be reviewed against the original image.',
    'No translation is invented: missing required-language text stays missing and is reported.',
]


def _artifact_kind(path):
    low = path.lower()
    if low.endswith(IMAGE_EXT):
        return 'image'
    if low.endswith(PREVIEW_EXT):
        return 'layout_preview'
    return 'other'


def deep_merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            deep_merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def build_result(case, plan, verify, artifact_paths, extra, contract_names, oc, output_dir=''):
    uncertainties = []
    artifacts = []
    for p in artifact_paths or []:
        if not p:
            continue
        real = p
        exists = os.path.isfile(real)
        if not exists and output_dir:
            cand = os.path.join(output_dir, p)
            if os.path.isfile(cand):
                real = cand
                exists = True
        if exists:
            artifacts.append({'path': p, 'kind': _artifact_kind(real), 'bytes': os.path.getsize(real)})
        else:
            uncertainties.append('missing_artifact:' + p)
    case_id = None
    if isinstance(case, dict):
        v = pick(case, ['case_id', 'caseId', 'id'], None)
        case_id = None if v is None else str(v)
    if plan is None:
        uncertainties.append('plan_missing')
        result = {
            'schema': 'gb-result/1', 'case_id': case_id, 'challenge_id': CHALLENGE_ID,
            'status': 'blocked', 'status_reason': 'no plan available (case could not be normalised or planned)',
            'language_version': None, 'order': None, 'labels': [], 'label_checks': None,
            'checks': {'text_accuracy': None, 'language_compliance': None, 'layout': None, 'graphics_preserved': 'not_automatically_checked_review_required'},
            'artifacts': artifacts, 'naive_baseline': None, 'plan_summary': None, 'text_warnings': [],
            'uncertainties': ['plan_missing'], 'limitations': list(LIMITATIONS),
            'skill': {'name': 'graphics-bilingual', 'plan_schema': 'gb-plan/1', 'verify_schema': 'gb-verify/1'},
        }
    else:
        failures = (verify or {}).get('failures') or []
        per_map = {p.get('id'): p for p in ((verify or {}).get('per_label') or [])}
        labels_out = []
        for lab in plan.get('labels') or []:
            per = per_map.get(lab['id'])
            labels_out.append({
                'id': lab['id'], 'original_text': lab.get('original_text') or '',
                'required': lab.get('required') or {}, 'rendered_text': lab.get('text') or '',
                'lines': lab.get('lines') or [], 'line_groups': lab.get('line_groups') or [],
                'font_size': lab.get('font_size'), 'base_font_size': lab.get('base_font_size'),
                'size_ratio': lab.get('size_ratio'), 'box': lab.get('box'), 'actions': lab.get('actions') or [],
                'verified': None if per is None else bool(per.get('ok')),
                'notes': lab.get('warnings') or [],
            })
        if verify is None:
            label_checks = None
            text_ok = None
            lang_ok = None
            layout_ok = None if (plan.get('violations') or []) else True
        else:
            label_checks = {'ok': bool(verify.get('ok')), 'checked': verify.get('checked'), 'passed': verify.get('passed'), 'failures': failures}
            def _codes(fs):
                return set((f.get('detail') or {}).get('code') for f in fs if isinstance(f.get('detail'), dict))
            text_fail = [f for f in failures if f.get('check') == 'text' and (f.get('detail') or {}).get('code') not in ('partner_language_leak', 'chinese_characters_in_english_target', 'foreign_latin_words', 'order_violation', 'missing_required_translation')]
            lang_fail = [f for f in failures if f.get('check') == 'text' and (f.get('detail') or {}).get('code') in ('partner_language_leak', 'chinese_characters_in_english_target', 'foreign_latin_words', 'order_violation', 'missing_required_translation')]
            layout_fail = [f for f in failures if f.get('check') in ('fits_box', 'in_canvas', 'covers_obstacle', 'covers_anchor', 'label_overlap')]
            present_fail = [f for f in failures if f.get('check') == 'present']
            text_ok = not text_fail and not present_fail
            lang_ok = not lang_fail and not present_fail
            layout_ok = not layout_fail and not (plan.get('violations') or [])
        image_artifacts = [a for a in artifacts if a['kind'] == 'image']
        reasons = []
        if verify is None:
            reasons.append('verify_not_run')
        elif not verify.get('ok'):
            reasons.append('verify_failed:%d' % len(failures))
        if not artifacts:
            reasons.append('no_artifact')
        elif not image_artifacts:
            reasons.append('no_raster_image_artifact_only_preview_or_other')
        if verify is not None and verify.get('ok') and image_artifacts:
            status = 'completed'
            status_reason = 'verify passed and image artifact present'
        else:
            status = 'partial'
            status_reason = '; '.join(reasons) if reasons else 'incomplete'
        if verify is not None and not verify.get('ok'):
            uncertainties.append('verify_failed_labels:' + ','.join(sorted(set(str(f.get('id') or '?') for f in failures))))
        if plan.get('violations'):
            uncertainties.append('plan_violations:' + ','.join(sorted(set(str(v.get('code') or '?') for v in plan['violations']))))
        for w in plan.get('text_warnings') or []:
            uncertainties.append('text_warning:%s:%s' % (w.get('id') or '-', w.get('code')))
        if (plan.get('summary') or {}).get('below_min_ratio'):
            uncertainties.append('labels_below_min_size_ratio:%d' % plan['summary']['below_min_ratio'])
        result = {
            'schema': 'gb-result/1',
            'case_id': plan.get('case_id') if plan.get('case_id') is not None else case_id,
            'challenge_id': plan.get('challenge_id') or CHALLENGE_ID,
            'status': status, 'status_reason': status_reason,
            'language_version': plan.get('language'), 'order': plan.get('order'), 'language_raw': plan.get('language_raw'),
            'labels': labels_out, 'label_checks': label_checks,
            'checks': {'text_accuracy': text_ok, 'language_compliance': lang_ok, 'layout': layout_ok, 'graphics_preserved': 'not_automatically_checked_review_required'},
            'artifacts': artifacts, 'naive_baseline': plan.get('naive'), 'plan_summary': plan.get('summary'),
            'text_warnings': plan.get('text_warnings') or [],
            'uncertainties': uncertainties, 'limitations': list(LIMITATIONS),
            'skill': {'name': 'graphics-bilingual', 'plan_schema': 'gb-plan/1', 'verify_schema': 'gb-verify/1'},
        }
    if result.get('case_id') is None and case_id is not None:
        result['case_id'] = case_id
    if contract_names:
        for name in contract_names:
            if name in result:
                continue
            mapped = ALIAS_FIELDS.get(str(name).lower())
            if mapped and mapped in result:
                result[name] = result[mapped]
            else:
                result[name] = None
                uncertainties.append('contract_field_unfilled:' + str(name))
    else:
        uncertainties.append('contract_fields_not_declared_used_superset')
    result['uncertainties'] = sorted(set(uncertainties))
    if isinstance(extra, dict):
        safe = {k: v for k, v in extra.items() if k != 'case_id'}
        deep_merge(result, safe)
    result['uncertainties'] = [u for u in result['uncertainties'] if not (u.startswith('contract_field_unfilled:') and result.get(u.split(':', 1)[1]) is not None)]
    return result


def _discover_artifacts(output_dir):
    found = []
    if output_dir and os.path.isdir(output_dir):
        for name in sorted(os.listdir(output_dir)):
            p = os.path.join(output_dir, name)
            if not os.path.isfile(p):
                continue
            low = name.lower()
            if low.endswith(IMAGE_EXT + PREVIEW_EXT):
                found.append(p)
    return found


def cmd_result(args):
    case = read_json(args.case)
    plan = read_json(args.plan) if args.plan else None
    verify = read_json(args.verify) if args.verify else None
    extra = read_json(args.extra) if args.extra else None
    names, oc = contract_fields(case)
    arts = list(args.artifacts) if args.artifacts else _discover_artifacts(args.output_dir)
    result = build_result(case, plan, verify, arts, extra, names, oc, output_dir=args.output_dir)
    write_json(args.out, result)
    brief = {'ok': True, 'out': args.out, 'case_id': result.get('case_id'), 'status': result.get('status'),
             'status_reason': result.get('status_reason'), 'contract_fields': names,
             'contract_fields_null': [n for n in names if n in result and result.get(n) is None],
             'artifact_kinds': [a.get('kind') for a in result.get('artifacts') or [] if isinstance(a, dict)],
             'uncertainties': len(result.get('uncertainties') or [])}
    print(json.dumps(brief, ensure_ascii=False, indent=1))
    return 0


def cmd_demo(args):
    assets = args.assets or os.path.join(HERE, '..', 'assets')
    outdir = args.outdir
    os.makedirs(outdir, exist_ok=True)
    case_path = os.path.join(assets, 'case_demo.json')
    case, spec = load_spec(case_path)
    plan = build_plan(case, spec)
    write_json(os.path.join(outdir, 'plan.json'), plan)
    write_text(os.path.join(outdir, 'prompt.md'), build_prompt(plan))
    preview_path = os.path.join(outdir, 'figure_layout_preview.svg')
    write_svg_preview(plan, preview_path)
    by_demo, _ = load_report(os.path.join(assets, 'render_report_demo.json'), plan['canvas'])
    v_demo = verify_plan(plan, by_demo)
    write_json(os.path.join(outdir, 'verify_demo.json'), v_demo)
    by_fixed, _ = load_report(os.path.join(assets, 'render_report_fixed.json'), plan['canvas'])
    v_fixed = verify_plan(plan, by_fixed)
    write_json(os.path.join(outdir, 'verify_fixed.json'), v_fixed)
    names, oc = contract_fields(case)
    r_draft = build_result(case, plan, None, [], None, names, oc, output_dir=outdir)
    write_json(os.path.join(outdir, 'result_draft.json'), r_draft)
    r_bad = build_result(case, plan, v_demo, [], None, names, oc, output_dir=outdir)
    write_json(os.path.join(outdir, 'result_unfixed.json'), r_bad)
    r_ok = build_result(case, plan, v_fixed, [preview_path], None, names, oc, output_dir=outdir)
    write_json(os.path.join(outdir, 'result.json'), r_ok)
    orig_issues = 0
    orig_labels = 0
    req_issues = 0
    for l in spec['labels']:
        if l['original_text']:
            ni = T.notation_issues(l['original_text'])
            if ni:
                orig_labels += 1
            orig_issues += len(ni)
        for lg in ('zh', 'en'):
            if l['required'].get(lg):
                req_issues += len(T.notation_issues(l['required'][lg]))
    demo_summary = {
        'synthetic': True,
        'note': 'synthetic self-made sample, not an official case or score',
        'naive': plan['naive'],
        'skill': plan['summary'],
        'text_contrast': {'labels_with_original_notation_issues': orig_labels, 'original_notation_issues': orig_issues, 'required_notation_issues': req_issues, 'text_warnings': len(plan['text_warnings'])},
        'verify_demo': {'ok': v_demo['ok'], 'passed': v_demo['passed'], 'checked': v_demo['checked'],
                        'failures': [{'id': f.get('id'), 'check': f.get('check'), 'code': (f.get('detail') or {}).get('code') if isinstance(f.get('detail'), dict) else None} for f in v_demo['failures']]},
        'verify_fixed': {'ok': v_fixed['ok'], 'passed': v_fixed['passed'], 'checked': v_fixed['checked'], 'failures': v_fixed['failures']},
        'result_statuses': {'draft': r_draft['status'], 'unfixed': r_bad['status'], 'fixed_preview_only': r_ok['status']},
        'files': sorted(os.listdir(outdir)),
    }
    print(json.dumps(demo_summary, ensure_ascii=False, indent=1))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gb_plan.py', description='G04 label correction and zh/en/bilingual layout planner')
    sub = ap.add_subparsers(dest='cmd')
    sub.required = True
    p = sub.add_parser('inspect', help='normalise case.json and list label/text warnings')
    p.add_argument('case')
    p.add_argument('--out', default=None)
    p = sub.add_parser('plan', help='plan label layout and write plan.json')
    p.add_argument('case')
    p.add_argument('--out', required=True)
    p.add_argument('--style', default=None)
    p.add_argument('--lang', default=None)
    p.add_argument('--order', default=None)
    p = sub.add_parser('prompt', help='build image-edit prompt from plan.json')
    p.add_argument('plan')
    p.add_argument('--out', required=True)
    p = sub.add_parser('preview', help='write SVG layout preview from plan.json')
    p.add_argument('plan')
    p.add_argument('--out', required=True)
    p = sub.add_parser('verify', help='verify a readback report against plan.json')
    p.add_argument('plan')
    p.add_argument('report')
    p.add_argument('--out', default=None)
    p = sub.add_parser('result', help='assemble result.json with contract fields')
    p.add_argument('case')
    p.add_argument('--plan', default=None)
    p.add_argument('--verify', default=None)
    p.add_argument('--artifacts', nargs='*', default=None)
    p.add_argument('--output-dir', default='/app/output')
    p.add_argument('--extra', default=None)
    p.add_argument('--out', required=True)
    p = sub.add_parser('demo', help='run the synthetic demo pipeline')
    p.add_argument('outdir')
    p.add_argument('--assets', default=None)
    args = ap.parse_args(argv)
    try:
        return globals()['cmd_' + args.cmd](args)
    except FileNotFoundError as e:
        sys.stderr.write('error: input file not found: %s\n' % e.filename)
        return 1
    except json.JSONDecodeError as e:
        sys.stderr.write('error: invalid JSON: %s\n' % e)
        return 1
    except ValueError as e:
        sys.stderr.write('error: %s\n' % e)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
