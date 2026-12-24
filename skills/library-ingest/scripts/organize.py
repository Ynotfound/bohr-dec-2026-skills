"""Source resolution, metadata provenance, directory placement, retention and archive."""
import json
import os
import re
import shutil
import tarfile
from datetime import date, datetime, timezone
from pathlib import Path
from common import (canonical_json, decode_text, hash_bytes, nfkc, normalize_filename, norm_key, parse_date, plus_years, sanitize_component, sha256_bytes, sha256_file, split_ext, write_bytes, write_text)

EXT_TYPES = {
    'csv': 'data', 'tsv': 'data', 'xls': 'data', 'xlsx': 'data', 'ods': 'data', 'parquet': 'data', 'json': 'data', 'xml': 'data', 'dat': 'data', 'npy': 'data', 'h5': 'data', 'mat': 'data',
    'md': 'document', 'txt': 'document', 'doc': 'document', 'docx': 'document', 'odt': 'document', 'rtf': 'document', 'tex': 'document', 'rst': 'document', 'log': 'document',
    'pdf': 'pdf',
    'png': 'image', 'jpg': 'image', 'jpeg': 'image', 'tif': 'image', 'tiff': 'image', 'svg': 'image', 'bmp': 'image', 'gif': 'image', 'webp': 'image',
    'py': 'code', 'r': 'code', 'm': 'code', 'sh': 'code', 'ipynb': 'code', 'jl': 'code', 'sql': 'code', 'js': 'code', 'ts': 'code', 'c': 'code', 'cpp': 'code', 'h': 'code', 'java': 'code', 'go': 'code', 'rs': 'code',
    'zip': 'archive', 'tar': 'archive', 'gz': 'archive', 'tgz': 'archive', '7z': 'archive', 'rar': 'archive', 'bz2': 'archive',
    'ppt': 'slides', 'pptx': 'slides', 'key': 'slides', 'odp': 'slides',
}
DOC_TYPE_SYNONYMS = {
    '数据': 'data', '原始数据': 'data', '实验数据': 'data', '测量数据': 'data', '数据文件': 'data', '表格数据': 'data', 'data': 'data', 'raw_data': 'data', 'rawdata': 'data', 'tabular': 'data', '表格': 'data',
    'document': 'document', 'doc': 'document', '文档': 'document', '报告': 'document', '报告稿': 'document', '实验记录': 'document', '笔记': 'document', '文本': 'document', 'report': 'document', 'note': 'document', 'notes': 'document', 'manuscript': 'document', 'paper': 'document', '论文': 'document', '文献': 'document',
    'pdf': 'pdf', 'image': 'image', '图片': 'image', '图像': 'image', '照片': 'image',
    'code': 'code', '代码': 'code', '代码文件': 'code', 'script': 'code', '脚本': 'code',
    'archive': 'archive', '归档': 'archive', 'zip': 'archive',
    'slides': 'slides', '幻灯片': 'slides', '演示': 'slides', 'presentation': 'slides', 'other': 'other', '其他': 'other',
}
DEFAULT_TEMPLATE = '{project}/{year}/{doc_type}/{filename}'
TEXT_EXTS = {'md', 'txt', 'text', 'csv', 'tsv', 'json', 'yaml', 'yml', 'tex', 'rst', 'log', 'py', 'r', 'm', 'sh', 'ipynb', 'jl', 'sql', 'js', 'ts', 'html', 'css', 'xml', 'bib', 'ini', 'cfg'}

def _mtime_iso(ts):
    try:
        return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    except (OverflowError, OSError, ValueError):
        return None

def _within(p, root):
    try:
        return Path(p).resolve().is_relative_to(Path(root).resolve())
    except (OSError, ValueError):
        return False

def find_on_disk(raw_path, roots, case_dir):
    raw = str(raw_path).replace('\\', '/')
    rp = Path(raw)
    cands = []
    abs_mode = rp.is_absolute()
    if abs_mode:
        if '..' in raw.split('/'):
            return None, 'outside_allowed_roots'
        cands.append(rp)
    else:
        cands.append(Path(case_dir) / raw)
        for r in roots:
            cands.append(Path(r) / raw)
        if raw.startswith('input/'):
            cands.append(Path(case_dir) / raw[6:])
        first = raw.split('/')[0]
        if first and Path(case_dir).name == first:
            cands.append(Path(case_dir) / raw[len(first) + 1:])
    for c in cands:
        try:
            if c.is_file() and not c.is_symlink():
                for r in roots:
                    if _within(c, r):
                        return c.resolve(), 'direct'
                if abs_mode:
                    return c.resolve(), 'absolute_path'
        except OSError:
            continue
    base = raw.split('/')[-1].lower()
    if not base:
        return None, 'no_path'
    base_norm = norm_key(base)
    budget = 0
    for r in roots:
        rpath = Path(r)
        try:
            if rpath.is_file():
                if rpath.name.lower() == base:
                    return rpath.resolve(), 'basename_search'
                continue
            if not rpath.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(rpath):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith('.') and d not in ('__pycache__', 'environment'))
                depth = len(Path(dirpath).relative_to(rpath).parts)
                if depth >= 6:
                    dirnames[:] = []
                budget += 1
                if budget > 3000:
                    break
                for fn in sorted(filenames):
                    if fn.startswith('.'):
                        continue
                    if fn.lower() == base or norm_key(fn) == base_norm:
                        cand = Path(dirpath) / fn
                        try:
                            if cand.is_file() and not cand.is_symlink():
                                return cand.resolve(), 'basename_search'
                        except OSError:
                            continue
        except OSError:
            continue
    return None, 'not_found'

def resolve_files(model):
    roots = [Path(r) for r in model['roots']]
    case_dir = model['case_dir']
    issues = []
    for f in model['files']:
        f.update({'status': 'missing', 'status_reason': None, 'sha256': None, 'size_bytes': None, 'abs_path': None,
                  'bytes_data': None, 'source_kind': 'none', 'resolved_from': None, 'declared_verified': None})
        p = f.get('path')
        found, how = find_on_disk(p, roots, case_dir) if p else (None, 'no_path')
        if found is not None:
            try:
                st = found.stat()
                f['sha256'] = sha256_file(found)
                f['size_bytes'] = st.st_size
                f['abs_path'] = str(found)
                f['source_kind'] = 'disk'
                f['resolved_from'] = how
                f['mtime_iso'] = _mtime_iso(st.st_mtime)
                f['on_disk_mode'] = oct(st.st_mode & 0o777)
                f['status'] = 'verified'
            except PermissionError as ex:
                f['status'] = 'permission_denied'
                f['status_reason'] = str(ex)[:120]
            except OSError as ex:
                f['status'] = 'unreadable'
                f['status_reason'] = str(ex)[:120]
        elif f.get('content_text') is not None:
            data = f['content_text'].encode('utf8')
            f['bytes_data'] = data
            f['sha256'] = sha256_bytes(data)
            f['size_bytes'] = len(data)
            f['source_kind'] = 'inline'
            f['resolved_from'] = 'inline_content'
            f['status'] = 'verified'
        else:
            f['status'] = 'missing'
            f['status_reason'] = 'file_not_found' if p else 'no_path_or_content'
            issues.append({'code': 'file_not_found', 'scope': f['file_id'], 'detail': 'no bytes found for path %r (lookup: %s)' % (p, how), 'severity': 'warn'})
        if f['status'] in ('missing',) and f.get('declared_hash'):
            f['declared_verified'] = False
        if f['status'] == 'verified' and f.get('declared_hash') and f.get('declared_algo'):
            algo = f['declared_algo']
            try:
                if f['source_kind'] == 'inline':
                    actual = hash_bytes(f['bytes_data'], algo)
                else:
                    h = __import__('hashlib').new(algo)
                    with open(found, 'rb') as fh:
                        while True:
                            chunk = fh.read(1 << 20)
                            if not chunk:
                                break
                            h.update(chunk)
                    actual = h.hexdigest()
            except (OSError, ValueError):
                actual = None
            if actual is None:
                issues.append({'code': 'declared_hash_unverifiable', 'scope': f['file_id'], 'detail': 'unsupported declared hash algo ' + str(algo), 'severity': 'info'})
            elif actual != f['declared_hash']:
                f['status'] = 'hash_mismatch'
                f['status_reason'] = 'declared %s %s does not match actual %s' % (algo, f['declared_hash'], actual)
                f['declared_verified'] = False
            else:
                f['declared_verified'] = True
        if f.get('declared_hash') and f['status'] == 'missing':
            f['resolved_from'] = f['resolved_from'] or 'missing'
        if f.get('declared_hash_error'):
            issues.append({'code': 'declared_hash_format_unrecognized', 'scope': f['file_id'], 'detail': 'declared hash field is not sha256/sha1/md5 hex; left unverified', 'severity': 'info'})
        if f.get('mtime_raw') is not None:
            pd = parse_date(f['mtime_raw'])
            if pd:
                f['mtime_iso'] = pd['iso']
    return issues

def fkey(k):
    return re.sub(r'[\s_\-()（）]+', '', str(k).lower())

FIELD_MAP = {}
def _reg(canon, *aliases):
    for a in (canon,) + aliases:
        FIELD_MAP[fkey(a)] = canon

_reg('title', '标题', '题目', 'doc_title', '文件标题')
_reg('authors', 'author', 'creator', 'creators', '作者', '作者列表', 'author_list')
_reg('year', '年份', '年度')
_reg('date', '日期', 'created', 'created_at', 'modified', 'updated', '创建日期', '修改日期', '更新日期')
_reg('project', 'project_id', 'project_code', 'projectcode', '项目', '项目号', '课题', '项目编号', '项目名称', 'project_name')
_reg('instrument', 'device', 'equipment', 'model', '仪器', '设备')
_reg('version', '版本', 'rev', 'revision')
_reg('doc_type', 'type', 'document_type', 'category', '类型', '类别', '文档类型', '文件类型', '资料类型')
_reg('description', 'abstract', '摘要', '描述', '说明')
_reg('keywords', 'tags', 'labels', '关键词', '标签')
_reg('doi')
_reg('access', 'visibility', 'confidentiality', 'permission', 'permissions', 'scope', '权限', '访问范围', '保密级别', '可见性', '密级', '保密等级', '访问级别', 'access_level')
_reg('retention_class', 'retention', 'retention_policy', 'retentionpolicy', '保留级别', '保留期限', '保存期限', '保留期', '保存期', 'retention_period')
_reg('license', '许可', '许可协议')
_reg('language', '语言')
_reg('source_url', 'url', '来源链接', '链接')
_reg('owner', '负责人', 'custodian')
_reg('series', '系列')
_reg('document_id', 'doc_key')
_reg('notes', 'note', 'remark', '备注')

ACCESS_MAP = {'public': 'public', '公开': 'public', '开放': 'public', 'open': 'public', '对外公开': 'public', '完全公开': 'public', '内部公开': 'internal', '内部': 'internal', '仅内部': 'internal', '项目内部': 'internal', 'team': 'internal', '组内': 'internal', 'internal': 'internal', 'restricted': 'restricted', 'confidential': 'restricted', '机密': 'restricted', '机密级': 'restricted', '绝密': 'restricted', '秘密': 'restricted', '受限': 'restricted', '受控': 'restricted', 'controlled': 'restricted', 'private': 'restricted', '私密': 'restricted', 'sensitive': 'restricted', 'secret': 'restricted'}
RETENTION_MAP = {'long': 'long', '长期': 'long', '长期保存': 'long', '永久': 'long', '永久保存': 'long', 'permanent': 'long', '10y': 'long', '10年': 'long', '10': 'long', 'standard': 'standard', '标准': 'standard', '标准保存': 'standard', '中期': 'standard', '中期保存': 'standard', '5y': 'standard', '5年': 'standard', '5': 'standard', 'short': 'short', '短期': 'short', '短期保存': 'short', '3y': 'short', '3年': 'short', '3': 'short', '临时': 'short'}
RETENTION_YEARS = {'long': 10, 'standard': 5, 'short': 3}
RETENTION_REVIEW_YEARS = {'long': 2, 'standard': 1, 'short': 1}
SOURCE_WEIGHTS = {'case.metadata': 1.0, 'case.metadata_table': 0.98, 'sidecar': 0.96, 'case.record_field': 0.9, 'extension_map': 0.9, 'front_matter': 0.86, 'case.doc_metadata': 0.82, 'content_header': 0.78, 'filename_pattern': 0.6, 'filename_stem': 0.4, 'case.default': 0.3}
OPTIONAL_FIELDS = ['title', 'authors', 'year', 'date', 'project', 'instrument', 'description', 'keywords', 'doi', 'version']
KNOWN_PROJECT_PREFIXES = {'PRJ', 'PROJ', 'PROJECT', 'NSFC', 'GRANT', 'FUND', 'AWARD', 'CONTRACT'}
INSTRUMENT_PREFIXES = {'XRD', 'SEM', 'TEM', 'HPLC', 'GCMS', 'LCMS', 'NMR', 'FTIR', 'UV', 'VIS', 'PCR', 'QPCR', 'XPS', 'AFM', 'ICP', 'ELISA', 'DSC', 'TGA', 'RAMAN'}

def norm_access(v):
    s = nfkc(str(v)).strip()
    hit = ACCESS_MAP.get(s.lower()) or ACCESS_MAP.get(s)
    if hit:
        return hit
    if re.search(r'不公开|非公开|不对外|不可公开|禁止公开|仅保密|涉密|不开放|内部受限', s) or re.search(r'not\s+public|non[- ]?public|no\s+public', s, re.I):
        return 'restricted'
    if re.search(r'绝密|机密|秘密|受限|保密|受控', s):
        return 'restricted'
    if re.search(r'内部|组内|课题组|仅本组', s):
        return 'internal'
    if re.search(r'公开|开放|对外', s):
        return 'public'
    return s

def norm_retention(v):
    s = nfkc(str(v)).strip()
    hit = RETENTION_MAP.get(s.lower()) or RETENTION_MAP.get(s)
    if hit:
        return hit
    low = s.lower()
    if re.fullmatch(r'[0-9]{1,2}', low):
        n = int(low)
        if 1 <= n <= 30:
            return 'long' if n >= 10 else ('standard' if n >= 5 else 'short')
    m = re.search(r'(?:^|[^0-9])([0-9]{1,2})\s*(?:年|years?|y(?![a-z]))', low)
    if m:
        n = int(m.group(1))
        if 1 <= n <= 30:
            return 'long' if n >= 10 else ('standard' if n >= 5 else 'short')
    m = re.search(r'(?:^|[^0-9])([0-9]{1,3})\s*(?:个月|月|months?)', low)
    if m:
        n = int(m.group(1))
        if 1 <= n <= 360:
            return 'long' if n >= 120 else ('standard' if n >= 60 else 'short')
    if re.search(r'长期|永久|无期限|不设期限', s):
        return 'long'
    if re.search(r'中期|标准|常规', s):
        return 'standard'
    if re.search(r'短期|临时', s):
        return 'short'
    return None

def norm_doc_type(v, ext=None):
    if v not in (None, ''):
        s = nfkc(str(v)).strip()
        low = s.lower().replace(' ', '_')
        if low in DOC_TYPE_SYNONYMS:
            return DOC_TYPE_SYNONYMS[low]
        if s in DOC_TYPE_SYNONYMS:
            return DOC_TYPE_SYNONYMS[s]
        return sanitize_component(s, 'other').lower()
    return EXT_TYPES.get(ext, 'other') if ext else 'other'

def _clean_list_item(x):
    s = str(x).strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1].strip()
    return s

def split_list(v):
    if isinstance(v, list):
        return [c for c in (_clean_list_item(x) for x in v) if c]
    if isinstance(v, str):
        sv = v.strip()
        if sv.startswith('[') and sv.endswith(']'):
            sv = sv[1:-1].strip()
        parts = re.split(r'\s*(?:;|；|、|\||\n| and )\s*', sv)
        if len(parts) == 1 and ',' in sv and not re.search(r'[A-Z][a-z]+, [A-Z][a-z]', sv):
            parts = sv.split(',')
        return [c for c in (_clean_list_item(p) for p in parts) if c]
    return [str(v)]

def norm_field_value(field, value):
    if value is None or isinstance(value, bool):
        return None
    if field == 'year':
        m = re.search(r'((?:19|20)\d{2})', str(value))
        return int(m.group(1)) if m else None
    if field == 'date':
        pd = parse_date(value)
        return pd['iso'] if pd else (str(value).strip() or None)
    if field in ('authors', 'keywords'):
        return split_list(value)
    if field == 'access':
        return norm_access(value)
    if field == 'retention_class':
        return norm_retention(value)
    if field == 'doc_type':
        return norm_doc_type(value)
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()] or None
    s = str(value).strip()
    return s or None

def humanize_stem(stem):
    s = re.sub(r'[_\-]+', ' ', nfkc(stem or '')).strip()
    return re.sub(r'\s+', ' ', s)

def filename_meta(stem):
    out = []
    s = nfkc(stem or '')
    ym = re.search(r'(?<!\d)((?:19|20)\d{2})(?!\d)', s)
    if ym:
        out.append(('year', ym.group(1), 'filename_pattern', 0.6, ym.group(0)))
    for m in re.finditer(r'(?<![A-Za-z0-9])([A-Za-z]{2,6})[-_ ]?(\d{2,4})(?![0-9])', s):
        pref_raw, num = m.group(1), m.group(2)
        pref = pref_raw.upper()
        if pref in INSTRUMENT_PREFIXES:
            continue
        sep_pos = m.start(1) + len(pref_raw)
        sep = s[sep_pos:sep_pos + 1]
        if pref in KNOWN_PROJECT_PREFIXES or (pref_raw.isupper() and sep == '-' and len(num) == 4):
            out.append(('project', (pref_raw + sep + num).upper(), 'filename_pattern', 0.6, m.group(0)))
            break
    am = re.match(r'^([A-Z][a-z]{1,20})[_\- ]((?:19|20)\d{2})(?:[_\-. ]|$)', s)
    if am:
        out.append(('authors', [am.group(1)], 'filename_pattern', 0.5, am.group(0)))
    im = re.search(r'(?<![A-Za-z0-9])((?:XRD|SEM|TEM|HPLC|GCMS|LCMS|NMR|FTIR|XPS|AFM|ICP|PCR|DSC|TGA)[-_]?[A-Z]*\d+[A-Za-z0-9\-]*)', s)
    if im:
        out.append(('instrument', im.group(1), 'filename_pattern', 0.6, im.group(0)))
    else:
        im2 = re.search(r'(?:instrument|inst|仪器)[-_ ]?([A-Za-z0-9][A-Za-z0-9\-]{1,})', s, flags=re.I)
        if im2:
            out.append(('instrument', im2.group(1), 'filename_pattern', 0.55, im2.group(0)))
    return out

def parse_front_matter(text):
    out = []
    if not text:
        return out
    lines = text.splitlines()
    if lines and lines[0].strip() == '---':
        for ln in lines[1:60]:
            if ln.strip() == '---':
                return out
            m = re.match(r'^\s*([^:#][^:：]{0,39}?)\s*[:：]\s*(.*)$', ln)
            if m:
                fv = m.group(2).strip()
                if len(fv) >= 2 and fv[0] == fv[-1] and fv[0] in ('"', "'"):
                    fv = fv[1:-1].strip()
                out.append((m.group(1).strip(), fv, 'front_matter'))
        return out
    seen, gaps = 0, 0
    for ln in lines[:40]:
        if seen >= 16:
            break
        if not ln.strip():
            gaps += 1
            if gaps >= 2 and seen:
                break
            continue
        gaps = 0
        m = re.match(r'^\s*(?:[-*]\s*)?\**([A-Za-z\u4e00-\u9fff][A-Za-z0-9 _\-()（）\u4e00-\u9fff]{0,24})\**\s*[:：]\s*(.+?)\s*$', ln)
        if m and fkey(m.group(1)) in FIELD_MAP:
            hv = m.group(2).strip()
            if len(hv) >= 2 and hv[0] == hv[-1] and hv[0] in ('"', "'"):
                hv = hv[1:-1].strip()
            out.append((m.group(1).strip(), hv, 'content_header'))
            seen += 1
        elif ln.lstrip().startswith('#') and seen == 0:
            continue
        elif seen == 0:
            continue
        else:
            break
    return out

def content_text_of(f, cap=262144):
    if f.get('content_text') is not None:
        return f['content_text']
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

def load_sidecar(f, model):
    ref = f.get('sidecar_ref')
    if not ref:
        return None
    refn = str(ref).replace('\\', '/').lower()
    refb = refn.split('/')[-1]
    for g in model['files']:
        gp = (g.get('path') or '').replace('\\', '/').lower()
        if gp and (gp == refn or gp.split('/')[-1] == refb):
            txt = content_text_of(g)
            if txt is not None:
                try:
                    obj = json.loads(txt)
                    if isinstance(obj, dict):
                        return obj
                except ValueError:
                    pass
    found, _how = find_on_disk(ref, [Path(r) for r in model['roots']], model['case_dir'])
    if found is not None:
        try:
            obj = json.loads(Path(found).read_text(encoding='utf-8-sig'))
            if isinstance(obj, dict):
                return obj
        except (OSError, ValueError):
            return None
    return None

def build_metadata(model):
    files = model['files']
    index = {}
    def add(kind, key, fid):
        key = str(key).strip().lower()
        if key:
            index.setdefault((kind, key), set()).add(fid)
    for f in files:
        fid = f['file_id']
        for k in (fid, f.get('id_hint'), f.get('doc_group_id')):
            if k:
                add('id', k, fid)
        p = (f.get('path') or '').replace('\\', '/')
        if p:
            add('path', p, fid)
            base = p.split('/')[-1]
            add('name', base, fid)
            add('stem', split_ext(base)[0], fid)
    def resolve(token):
        if token is None:
            return []
        t = str(token).strip()
        tl = t.replace('\\', '/').lower()
        cands = []
        for key in (('id', tl), ('path', tl), ('name', tl.split('/')[-1]), ('stem', tl.split('/')[-1]), ('name', tl)):
            if key in index:
                cands.extend(index[key])
        if not cands:
            nk = norm_key(t)
            if nk:
                for f in files:
                    if norm_key(f.get('path') or '') == nk or norm_key(f.get('id_hint') or '') == nk or norm_key(f['file_id']) == nk:
                        cands.append(f['file_id'])
        return sorted(set(cands))
    issues = []
    cand = {f['file_id']: [] for f in files}
    seq = [0]
    def push(fid, raw_key, val, source, conf):
        field = FIELD_MAP.get(fkey(raw_key))
        if not field or val is None:
            return
        seq[0] += 1
        cand[fid].append((seq[0], field, val, source, conf, str(raw_key)))
    for k, v in (model.get('defaults') or {}).items():
        for f in files:
            push(f['file_id'], k, v, 'case.default', 0.3)
    ref_keys = {fkey(x) for x in ('file', 'file_id', 'path', 'name', 'filename', 'id', 'ref', 'doc_id', 'document', 'document_id', 'source_file', 'filepath', 'files', 'file_ids', 'file_list', 'files_list', 'documents', 'document_list', 'refs', '文件', '文件名', '路径', '文档', '编号', '文件编号', '文件id', '文件路径', '文档编号', '源文件')}
    for row in model.get('meta_rows', []):
        refs, fields = [], {}
        for k, v in row.items():
            if k == '__ref__':
                refs.append(v)
                continue
            if fkey(k) in ref_keys and isinstance(v, (str, int)):
                refs.append(v)
                continue
            if fkey(k) in ref_keys and isinstance(v, list):
                refs.extend([x for x in v if isinstance(x, (str, int))])
                continue
            if fkey(k) in ('metadata', 'meta', 'fields') and isinstance(v, dict):
                fields.update(v)
                continue
            fields[k] = v
        fids = []
        for r in refs:
            fids.extend(resolve(r))
        fids = sorted(set(fids))
        if not fids:
            issues.append({'code': 'metadata_row_unresolved', 'scope': 'metadata_table', 'detail': 'row refs %r did not match any file' % (refs[:3],), 'severity': 'info'})
            continue
        for fid in fids:
            for k, v in fields.items():
                push(fid, k, v, 'case.metadata_table', 1.0)
    for f in files:
        fid = f['file_id']
        p = (f.get('path') or '').replace('\\', '/')
        base = p.split('/')[-1] if p else ''
        stem, ext = split_ext(base)
        for k, v, src, conf in f.get('meta_inline', []):
            push(fid, k, v, src, conf)
        for field, val, src, conf, raw in filename_meta(stem):
            push(fid, field, val, src, conf)
        if stem:
            push(fid, 'title', humanize_stem(stem), 'filename_stem', 0.4)
        if ext:
            push(fid, 'doc_type', EXT_TYPES.get(ext, 'other'), 'extension_map', 0.9)
        if f.get('sidecar_ref'):
            sc = load_sidecar(f, model)
            if sc is None:
                issues.append({'code': 'sidecar_unresolved', 'scope': fid, 'detail': 'metadata_file %r unreadable as JSON object' % f['sidecar_ref'], 'severity': 'warn'})
            else:
                for k, v in sc.items():
                    push(fid, k, v, 'sidecar', 1.0)
        if f.get('content_text') is not None or f.get('source_kind') == 'inline' or ext in TEXT_EXTS or ext == '':
            text = content_text_of(f)
            if text is not None:
                for k, v, src in parse_front_matter(text):
                    push(fid, k, v, src, SOURCE_WEIGHTS.get(src, 0.5))
    for f in files:
        fid = f['file_id']
        best = {}
        for order, field, raw, source, conf, raw_key in cand[fid]:
            score = (SOURCE_WEIGHTS.get(source, 0.5), conf, order)
            cur = best.get(field)
            if cur is None or score > cur[0]:
                best[field] = (score, raw, source, conf, raw_key)
        values, prov = {}, {}
        for field, (score, raw, source, conf, raw_key) in best.items():
            val = norm_field_value(field, raw)
            if val in (None, [], ''):
                continue
            values[field] = val
            prov[field] = {'source': source, 'raw': str(raw)[:160], 'confidence': conf, 'field_key': raw_key}
        if 'doc_type' not in values:
            values['doc_type'] = 'other'
            prov['doc_type'] = {'source': 'fallback', 'raw': '', 'confidence': 0.2, 'field_key': None}
        if 'access' not in values:
            da = _get_rule(model.get('rules'), ('access_default', 'accessdefault', 'default_access', 'default_access_scope'))
            da_norm = norm_access(da) if da not in (None, '') else None
            if da_norm not in ('public', 'internal', 'restricted'):
                da_norm = 'internal'
            values['access'] = da_norm
            prov['access'] = {'source': 'default_policy', 'raw': da_norm, 'confidence': 0.2, 'field_key': None}
        f['values'] = values
        f['provenance'] = prov
        f['missing_fields'] = [k for k in OPTIONAL_FIELDS if k not in values]
    return issues

def _get_rule(rules, names):
    for k in (rules or {}):
        if fkey(k) in {fkey(n) for n in names} and rules[k] not in (None, ''):
            return rules[k]
    return None

TEMPLATE_KEY_ALIASES = {'type': 'doc_type', 'category': 'doc_type', 'access_scope': 'access', 'permission': 'access', 'name': 'filename', 'project_id': 'project', 'project_code': 'project'}

def render_template(template, comps):
    def repl(m):
        key = m.group(1)
        if key not in comps and key in TEMPLATE_KEY_ALIASES:
            key = TEMPLATE_KEY_ALIASES[key]
        val = comps.get(key)
        if val in (None, ''):
            val = '_unfiled' if key == 'project' else ('_undated' if key == 'year' else 'other')
        return str(val)
    return re.sub(r'\{([a-zA-Z_]+)\}', repl, str(template))

def safe_rel_path(path):
    parts = []
    segs = [s for s in str(path).replace('\\', '/').split('/') if s and s not in ('.', '..')]
    for i, seg in enumerate(segs):
        if i == len(segs) - 1:
            out = []
            for ch in nfkc(seg).strip():
                out.append(ch if (ch.isalnum() or ch in '-_.') else '_')
            r = re.sub(r'_+', '_', ''.join(out))
            r = re.sub(r'\.{2,}', '.', r).strip('._-')[:120]
            if r:
                parts.append(r)
        else:
            s = sanitize_component(seg, '')
            if s:
                parts.append(s)
    return '/'.join(parts) if parts else '_unfiled'

def plan_placement(model, docs, stored_ids, issues):
    files = model['files']
    by_id = {f['file_id']: f for f in files}
    template = _get_rule(model.get('rules'), ('directory_template', 'template', 'path_template', 'organization_template')) or DEFAULT_TEMPLATE
    info = {}
    for d in docs:
        for c in d['chain']:
            for fid in c['file_ids']:
                info[fid] = {'doc_id': d['doc_id'], 'version_index': c['version_index'], 'is_latest': c['is_latest'], 'version_label': c['version_label']}
    name_changes = []
    for f in files:
        fid = f['file_id']
        p = (f.get('path') or '').replace('\\', '/')
        base = p.split('/')[-1] if p else (f.get('id_hint') or fid)
        fallback = 'file-' + (f.get('sha256') or fid).lower()[:8]
        nname = normalize_filename(base, fallback)
        vals = f.get('values') or {}
        comps = {'project': sanitize_component(vals.get('project') or '_unfiled', '_unfiled'),
                 'year': sanitize_component(vals.get('year') or '_undated', '_undated'),
                 'doc_type': sanitize_component(str(vals.get('doc_type') or 'other').lower(), 'other'),
                 'access': sanitize_component(vals.get('access') or 'internal', 'internal'),
                 'filename': nname,
                 'title': sanitize_component(vals.get('title') or '_untitled', '_untitled'),
                 'version': sanitize_component(vals.get('version') or 'v1', 'v1')}
        intended = safe_rel_path(render_template(template, comps))
        if base and base != nname:
            name_changes.append({'action': 'rename', 'file_id': fid, 'doc_id': info.get(fid, {}).get('doc_id'),
                                 'before': base, 'after': nname, 'basis': 'filename_normalization'})
        info.setdefault(fid, {})
        info[fid].update({'normalized_name': nname, 'intended_path': intended,
                          'stored': bool(fid in stored_ids and f.get('status') == 'verified')})
        if not info[fid]['stored']:
            info[fid]['target_path'] = None
            info[fid]['store_reason'] = 'alias_of_primary' if f.get('status') == 'verified' else f.get('status')
        else:
            info[fid]['target_path'] = intended
    by_target = {}
    for f in files:
        fid = f['file_id']
        if info[fid]['stored']:
            by_target.setdefault(info[fid]['target_path'], []).append(fid)
    conflicts = []
    for target, fids in sorted(by_target.items()):
        if len(fids) < 2:
            continue
        def keep_key(fid):
            inf = info[fid]
            return (0 if inf.get('is_latest') else 1, inf.get('version_index', 999), fid)
        order = sorted(fids, key=keep_key)
        kept = order[0]
        stem, ext = split_ext(target.split('/')[-1])
        parent = '/'.join(target.split('/')[:-1])
        for n, fid in enumerate(order[1:], 1):
            sha8 = (by_id[fid].get('sha256') or ('%08d' % n))[:8]
            cand = (parent + '/' if parent else '') + '%s__%s%s' % (stem, sha8, '.' + ext if ext else '')
            while any(info[o['file_id']]['stored'] and info[o['file_id']]['target_path'] == cand for o in files if o['file_id'] != fid):
                sha8 = sha8 + 'x'
                cand = (parent + '/' if parent else '') + '%s__%s%s' % (stem, sha8, '.' + ext if ext else '')
            info[fid]['target_path'] = cand
            name_changes.append({'action': 'path_disambiguated', 'file_id': fid, 'doc_id': info.get(fid, {}).get('doc_id'),
                                 'before': target, 'after': cand, 'basis': 'name_collision_sha8'})
        conflicts.append({'type': 'name_collision', 'file_ids': order, 'target_path': target, 'kept_file': kept,
                          'renamed_files': order[1:], 'resolution': 'suffix_sha8', 'status': 'resolved',
                          'detail': 'distinct content files normalize to the same target path; kept %s at base name, others got __sha8 suffix' % kept})
    return {'template': template, 'files': info, 'conflicts': conflicts, 'name_changes': name_changes}

def build_retention(model, docs, as_of, issues):
    import calendar
    by_id = {f['file_id']: f for f in model['files']}
    as_of_d = None
    if as_of:
        pa = parse_date(as_of)
        if pa:
            if pa['precision'] == 'day':
                as_of_d = date(pa['year'], pa['month'], pa['day'])
            elif pa['precision'] == 'month':
                as_of_d = date(pa['year'], pa['month'], calendar.monthrange(pa['year'], pa['month'])[1])
            else:
                as_of_d = date(pa['year'], 12, 31)
    rows = []
    for d in docs:
        chain = d['chain']
        fid = chain[-1]['primary_file'] if chain else (d['members'][0] if d['members'] else None)
        if fid is None:
            continue
        f = by_id[fid]
        vals = f.get('values') or {}
        doc_type = vals.get('doc_type') or 'other'
        rclass = vals.get('retention_class')
        if rclass not in RETENTION_YEARS:
            rclass = None
            policy = _get_rule(model.get('rules'), ('retention_policy', 'retentionpolicy', 'retention_rules', 'retention_map', 'retention'))
            if isinstance(policy, dict):
                pv = policy.get(doc_type)
                if pv in (None, ''):
                    for pk in policy:
                        if fkey(pk) == fkey(doc_type):
                            pv = policy[pk]
                            break
                if pv in (None, ''):
                    pv = policy.get('default', policy.get('*'))
                pc = norm_retention(pv) if pv not in (None, '') else None
                if pc in RETENTION_YEARS:
                    rclass = pc
            elif isinstance(policy, str):
                pc = norm_retention(policy)
                if pc in RETENTION_YEARS:
                    rclass = pc
        if rclass not in RETENTION_YEARS:
            rclass = 'long' if doc_type == 'data' else ('short' if doc_type == 'other' else 'standard')
        years = RETENTION_YEARS[rclass]
        review_years = RETENTION_REVIEW_YEARS[rclass]
        basis, basis_source = None, None
        pd = parse_date(vals.get('date'))
        if pd:
            basis, basis_source = pd, 'metadata.date'
        elif vals.get('year'):
            try:
                y = int(vals.get('year'))
            except (TypeError, ValueError):
                y = None
            if y:
                basis, basis_source = {'year': y, 'month': None, 'day': None, 'iso': '%04d' % y, 'precision': 'year'}, 'metadata.year'
        if basis is None and f.get('mtime_iso'):
            pm = parse_date(f['mtime_iso'])
            if pm:
                basis, basis_source = pm, 'file_mtime'
        retain_until = review_after = None
        expired = None
        status = 'undetermined'
        if basis:
            y = basis['year']
            if basis['precision'] == 'day':
                end = plus_years(y, basis['month'], basis['day'], years)
                rev = plus_years(y, basis['month'], basis['day'], review_years)
            elif basis['precision'] == 'month':
                mo = basis['month']
                end = date(y + years, mo, calendar.monthrange(y + years, mo)[1])
                rev = date(y + review_years, mo, calendar.monthrange(y + review_years, mo)[1])
            else:
                end = date(y + years, 12, 31)
                rev = date(y + review_years, 12, 31)
            retain_until = end.isoformat()
            review_after = rev.isoformat()
            status = 'active'
            if as_of_d is not None:
                expired = as_of_d > end
                status = 'expired' if expired else 'active'
            issues.append({'code': 'retention_basis_' + basis_source.split('.')[-1], 'scope': d['doc_id'],
                           'detail': 'retention computed from %s=%s (%s precision) with class %s' % (basis_source, basis['iso'], basis['precision'], rclass), 'severity': 'info'})
        else:
            issues.append({'code': 'retention_date_undetermined', 'scope': d['doc_id'],
                           'detail': 'no metadata date/year or mtime available; retain_until left null', 'severity': 'warn'})
        access = vals.get('access') or 'internal'
        access_basis = ((f.get('provenance') or {}).get('access') or {}).get('source')
        rows.append({'doc_id': d['doc_id'], 'title': d['title'], 'doc_type': doc_type, 'retention_class': rclass,
                     'retention_years': years, 'review_every_years': review_years,
                     'basis_date': basis['iso'] if basis else None, 'basis_source': basis_source,
                     'retain_until': retain_until, 'review_after': review_after, 'expired': expired,
                     'status': status, 'access_scope': access, 'access_basis': access_basis})
    if as_of is None:
        issues.append({'code': 'as_of_missing', 'scope': 'retention', 'detail': 'case did not provide as_of/date; expiration flags left null', 'severity': 'info'})
    return rows

def build_archive(model, docs, plan, retention_rows, out_dir, opts=None):
    import io
    opts = opts or {}
    out_dir = Path(out_dir)
    files = model['files']
    by_id = {f['file_id']: f for f in files}
    doc_of = {}
    for d in docs:
        for c in d['chain']:
            for fid in c['file_ids']:
                doc_of[fid] = {'doc_id': d['doc_id'], 'version_index': c['version_index'], 'is_latest': c['is_latest'], 'version_label': c['version_label']}
    ret_of = {r['doc_id']: r for r in retention_rows}
    entries = []
    for f in files:
        fid = f['file_id']
        inf = plan['files'].get(fid) or {}
        if not inf.get('stored'):
            continue
        di = doc_of.get(fid, {})
        rr = ret_of.get(di.get('doc_id'), {})
        vals = f.get('values') or {}
        entries.append({'archive_path': inf['target_path'], 'file_id': fid, 'doc_id': di.get('doc_id'),
                        'version_index': di.get('version_index'), 'version_label': di.get('version_label'),
                        'is_latest': di.get('is_latest'), 'sha256': f.get('sha256'), 'size_bytes': f.get('size_bytes'),
                        'doc_type': vals.get('doc_type'), 'project': vals.get('project'), 'year': vals.get('year'),
                        'access_scope': vals.get('access'), 'retention_until': rr.get('retain_until'),
                        'original_name': ((f.get('path') or '').replace('\\', '/').split('/')[-1] or fid)})
    entries.sort(key=lambda e: e['archive_path'])
    manifest = {'schema': 'library-ingest.manifest.v1', 'case_id': model['case_id'], 'as_of': model.get('as_of'),
                'template': plan['template'], 'entries': entries}
    write_text(out_dir / 'manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    manifest_sha = sha256_bytes(canonical_json(manifest).encode('utf8'))
    checks = ''.join('%s  %s\n' % (e['sha256'], e['archive_path']) for e in entries)
    write_text(out_dir / 'checksums.sha256', checks)
    checks_sha = sha256_bytes(checks.encode('utf8'))
    notes, materialized, skipped_mat = [], [], []
    MAX_FILE = 64 * 1024 * 1024
    if opts.get('materialize', True):
        for e in entries:
            f = by_id[e['file_id']]
            if (f.get('size_bytes') or 0) > MAX_FILE:
                skipped_mat.append({'file_id': e['file_id'], 'reason': 'file_too_large_for_materialization', 'size_bytes': f.get('size_bytes')})
                continue
            dest = out_dir / 'organized' / e['archive_path']
            try:
                if f.get('bytes_data') is not None:
                    write_bytes(dest, f['bytes_data'])
                elif f.get('abs_path'):
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(f['abs_path'], dest)
                else:
                    skipped_mat.append({'file_id': e['file_id'], 'reason': 'bytes_unavailable'})
                    continue
                materialized.append(e['archive_path'])
            except OSError as ex:
                skipped_mat.append({'file_id': e['file_id'], 'reason': 'write_failed: ' + str(ex)[:80]})
    tar_sha = tar_size = None
    archive_file = None
    total = sum((e.get('size_bytes') or 0) for e in entries)
    TAR_CAP = 64 * 1024 * 1024
    if opts.get('tar', True) and entries:
        if total > TAR_CAP:
            notes.append('tar skipped: total size %d exceeds cap %d; manifest and checksums remain complete' % (total, TAR_CAP))
        else:
            tar_path = out_dir / 'archive.tar'
            try:
                with tarfile.open(tar_path, 'w', format=tarfile.PAX_FORMAT) as tf:
                    for e in entries:
                        f = by_id[e['file_id']]
                        ti = tarfile.TarInfo(name=e['archive_path'])
                        ti.size = e['size_bytes']
                        ti.mtime = 0
                        ti.mode = 0o644
                        ti.uid = 0
                        ti.gid = 0
                        ti.uname = ''
                        ti.gname = ''
                        ti.type = tarfile.REGTYPE
                        if f.get('bytes_data') is not None:
                            tf.addfile(ti, io.BytesIO(f['bytes_data']))
                        else:
                            with open(f['abs_path'], 'rb') as fh:
                                tf.addfile(ti, fh)
                tar_sha = sha256_file(tar_path)
                tar_size = tar_path.stat().st_size
                archive_file = 'archive.tar'
            except OSError as ex:
                notes.append('tar creation failed: ' + str(ex)[:100])
    elif not entries:
        notes.append('no verified stored files; archive manifest is empty')
    return {'schema': 'library-ingest.manifest.v1', 'manifest_file': 'manifest.json', 'checksums_file': 'checksums.sha256',
            'archive_file': archive_file, 'organized_dir': 'organized' if materialized else None,
            'entries_count': len(entries), 'total_bytes': total, 'manifest_sha256': manifest_sha,
            'checksums_sha256': checks_sha, 'tar_sha256': tar_sha, 'tar_size_bytes': tar_size,
            'entries': entries, 'materialized_count': len(materialized),
            'materialization_skipped': skipped_mat, 'notes': notes}
