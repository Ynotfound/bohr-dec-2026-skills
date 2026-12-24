"""Legal-status observations, date parsing and license levels."""
import re
import unicodedata
from datetime import date

LEVEL_RANK = {'green': 0, 'yellow': 1, 'red': 2}
YELLOW_QUOTE_LIMIT = 160
GREEN_TITLE_LIMIT = 400
GREEN_ABSTRACT_LIMIT = 600
GREEN_CLAIMS_LIMIT = 1200
GREEN_CLAIM_VERSION_LIMIT = 1000
YELLOW_TITLE_LIMIT = 200
YELLOW_CLAIM_VERSION_LIMIT = 160

STATUS_RULES = [
    ('invalidated', ('invalidated', 'invalid', 'annulled', 'revoked', 'canceled', 'cancelled',
                     'not valid', 'no longer valid', 'not enforceable', '宣告无效', '无效', '撤销')),
    ('abandoned', ('abandoned', 'abandonment', 'abandon', '放弃')),
    ('withdrawn', ('deemed withdrawn', 'withdrawn', 'withdraw', '撤回', '视为撤回')),
    ('rejected', ('rejected', 'refused', 'rejection', '驳回')),
    ('expired', ('expired', 'expire', 'expiry', '期限届满', '届满', '保护期届满')),
    ('lapsed', ('lapsed', 'lapse', 'not renewed', 'not in force', 'no longer in force',
                'ceased', 'discontinued', '未缴年费', '终止', '失效')),
    ('pending', ('未授权', 'not granted', 'pending', 'under examination',
                 'substantive examination', 'awaiting examination', '审查中', '审中', '实审',
                 '申请中', 'published application', 'application published', '公开', '未决')),
    ('active', ('in force', 'active', 'valid', '有效', '维持有效', '有效期内')),
    ('granted', ('granted', 'patented', 'issued', 'registered', '授权', '已授权', '授权公告', '核准')),
]


def normalize_level(value, default=None):
    if isinstance(value, str) and value.strip().lower() in LEVEL_RANK:
        return value.strip().lower()
    return default


def stricter_level(a, b):
    cands = [x for x in (a, b) if x in LEVEL_RANK]
    if not cands:
        return 'yellow'
    return max(cands, key=lambda x: LEVEL_RANK[x])


def display_policy(level):
    if level == 'green':
        return {'level': 'green', 'display_allowed': True, 'metadata': True,
                'title_limit': GREEN_TITLE_LIMIT,
                'abstract_limit': GREEN_ABSTRACT_LIMIT, 'claims_limit': GREEN_CLAIMS_LIMIT,
                'claim_version_limit': GREEN_CLAIM_VERSION_LIMIT,
                'can_quote': True,
                'note': '绿级：可引用标题、摘要与较长段落，超长截断并标注（标题≤400、摘要≤600、权利要求≤1200、权项版本≤1000 字符）。'}
    if level == 'yellow':
        return {'level': 'yellow', 'display_allowed': True, 'metadata': True,
                'title_limit': YELLOW_TITLE_LIMIT,
                'abstract_limit': YELLOW_QUOTE_LIMIT, 'claims_limit': YELLOW_QUOTE_LIMIT,
                'claim_version_limit': YELLOW_CLAIM_VERSION_LIMIT,
                'can_quote': False, 'note': '黄级：仅元数据与不超过 160 字符的短引，不展示全文。'}
    return {'level': 'red', 'display_allowed': False, 'metadata': False,
            'title_limit': 0, 'abstract_limit': 0, 'claims_limit': 0, 'claim_version_limit': 0,
            'can_quote': False,
            'note': '红级：不展示标题、摘要或原文；仅登记受限条目，需在授权环境查阅。'}


BOUNDARY_TEXT_KEYS = ('permitted_fields', 'display_fields', 'field_scope', 'display_scope',
                      'retention', 'retention_period', 'retention_days', 'retention_policy',
                      'confidentiality', 'confidentiality_requirement', 'confidentiality_level',
                      'security_requirement', 'attribution', 'attribution_requirement',
                      'citation_requirement', 'redistribution', 'redistribution_policy')


def build_license_boundary(level, raw=None, policy=None):
    """Record per-source license terms and display scope; never infer undeclared terms."""
    raw = raw if isinstance(raw, dict) else {}
    pol = policy if isinstance(policy, dict) else display_policy(level)

    def pick_text(keys):
        for k in keys:
            v = raw.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return str(v)
        return None

    def pick_fields():
        for k in ('permitted_fields', 'display_fields', 'field_scope', 'display_scope'):
            v = raw.get(k)
            if isinstance(v, str) and v.strip():
                return [x.strip() for x in v.split(',') if x.strip()]
            if isinstance(v, list):
                return [str(x).strip() for x in v if str(x).strip()]
        return None

    declared = {
        'permitted_fields': pick_fields(),
        'retention': pick_text(('retention', 'retention_period', 'retention_days', 'retention_policy')),
        'confidentiality': pick_text(('confidentiality', 'confidentiality_requirement',
                                      'confidentiality_level', 'security_requirement')),
        'attribution': pick_text(('attribution', 'attribution_requirement', 'citation_requirement')),
        'redistribution': pick_text(('redistribution', 'redistribution_policy')),
    }
    missing = []
    if declared['permitted_fields'] is None:
        missing.append('permitted_fields')
    for k in ('retention', 'confidentiality'):
        if not declared[k]:
            missing.append(k)
    return {
        'field_scope_declared': declared['permitted_fields'],
        'display_scope_effective': {
            'metadata': bool(pol.get('metadata')),
            'display_allowed': bool(pol.get('display_allowed')),
            'can_quote': bool(pol.get('can_quote')),
            'title_limit': pol.get('title_limit', 0),
            'abstract_limit': pol.get('abstract_limit', 0),
            'claims_limit': pol.get('claims_limit', 0),
            'claim_version_limit': pol.get('claim_version_limit', 0),
        },
        'retention': declared['retention'],
        'confidentiality': declared['confidentiality'],
        'attribution': declared['attribution'],
        'redistribution': declared['redistribution'],
        'declared_missing': missing,
        'status': 'complete' if not missing else 'partial_not_declared',
        'note': '许可边界逐项记录：字段可展示范围由 license_level 强制截断/屏蔽；未声明的留存期限或企业保密要求标 null，不推断默认许可。',
    }


def extract_boundary_raw(src):
    """Merge nested license_boundary/rights plus flat boundary keys from a source."""
    out = {}
    if not isinstance(src, dict):
        return out
    for container in ('license_boundary', 'rights', 'compliance', 'license_terms'):
        nested = src.get(container)
        if isinstance(nested, dict):
            for k, v in nested.items():
                if v in (None, ''):
                    continue
                if isinstance(v, (list, dict)) and not v and k not in (
                        'permitted_fields', 'display_fields', 'field_scope', 'display_scope'):
                    continue
                out[k] = v
    for k in BOUNDARY_TEXT_KEYS:
        v = src.get(k)
        if v in (None, ''):
            continue
        if isinstance(v, (list, dict)) and not v and k not in (
                'permitted_fields', 'display_fields', 'field_scope', 'display_scope'):
            continue
        out.setdefault(k, v)
    return out


MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
          'jul': 7, 'aug': 8, 'sep': 9, 'sept': 9, 'oct': 10, 'nov': 11, 'dec': 12}


def parse_date(value):
    """Parse ISO/compact/CN/English dates. Returns (iso, partial) or (None, False)."""
    if value is None or isinstance(value, bool):
        return None, False
    if isinstance(value, int):
        value = str(value)
    s = unicodedata.normalize('NFKC', str(value)).strip()
    if not s:
        return None, False
    m = re.match(r'^(\d{4})(?:[-/.](\d{1,2})(?:[-/.](\d{1,2}))?)?$', s)
    if m:
        y, mo, day = int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1)
        partial = m.group(2) is None or m.group(3) is None
    else:
        m2 = re.match(r'^(\d{4})(\d{2})(\d{2})$', s)
        m3 = re.match(r'^(\d{4})\s*年\s*(?:(\d{1,2})\s*月(?:\s*(\d{1,2})\s*日)?)?$', s)
        m4 = re.match(r'^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$', s)
        m5 = re.match(r'^(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})$', s)
        m6 = re.match(r'^([A-Za-z]{3,9})\.?,?\s+(\d{4})$', s)
        if m2:
            y, mo, day, partial = int(m2.group(1)), int(m2.group(2)), int(m2.group(3)), False
        elif m3:
            y, mo, day = int(m3.group(1)), int(m3.group(2) or 1), int(m3.group(3) or 1)
            partial = m3.group(2) is None or m3.group(3) is None
        elif m4 or m5 or m6:
            if m4:
                mon_s, day, y, partial = m4.group(1), int(m4.group(2)), int(m4.group(3)), False
            elif m5:
                day, mon_s, y, partial = int(m5.group(1)), m5.group(2), int(m5.group(3)), False
            else:
                mon_s, y, day, partial = m6.group(1), int(m6.group(2)), 1, True
            mo = MONTHS.get(mon_s[:4].lower()) or MONTHS.get(mon_s[:3].lower())
            if not mo:
                return None, False
        else:
            return None, False
    try:
        return date(y, mo, day).isoformat(), partial
    except ValueError:
        return None, False


def canonicalize_status(raw_text):
    s = unicodedata.normalize('NFKC', str(raw_text or '')).casefold()
    s = re.sub(r'\s+', ' ', s).strip()
    if not s:
        return 'unknown', None
    for canonical, keywords in STATUS_RULES:
        for kw in keywords:
            if kw in s:
                return canonical, kw
    return 'unknown', None


def _headline(assessment, kept, distinct, official_status, official_as_of, stale_any, restricted):
    if assessment == 'unknown_no_observation':
        return '语料中无法律状态观察；当前官方法律状态未知（未核验官方登记）。'
    if assessment == 'unknown_restricted_observation_only':
        return '仅有红级受限来源的状态线索，未展示也不作为依据；当前官方法律状态未知。'
    dates = [o['as_of'] for o in kept if o['as_of']]
    latest = max(dates) if dates else 'unknown-date'
    if assessment == 'conflict_unresolved':
        parts = []
        for st in distinct:
            obs_st = [o for o in kept if o['canonical_status'] == st]
            parts.append('%s（%s）' % (st, '；'.join(
                '%s, %s' % (o['as_of'] or '无日期', o['source_type']) for o in obs_st)))
        return ('观察状态冲突：%s；不按多数或时间先后裁决，当前官方法律状态未知，需人工核对官方登记。'
                % ' vs '.join(parts))
    if assessment == 'official_observed_but_conflict':
        return ('官方登记观察状态 %s（截至 %s）与其他观察冲突，已并列保留，需人工复核。'
                % (official_status, official_as_of))
    if assessment == 'official_register_observed':
        return ('官方登记观察状态：%s（截至 %s；其后变化未知，非法律意见）。'
                % (official_status, official_as_of))
    srcs = sorted({o['source_type'] for o in kept})
    tail = '；部分观察已过期或日期缺失' if stale_any else ''
    if restricted:
        tail += '；另有 %d 条红级来源观察未展示' % restricted
    return ('语料观察状态：%s（截至 %s，来源类型 %s，非官方登记）；当前官方法律状态未核验%s。'
            % (' / '.join(distinct) if distinct else 'unknown', latest, ', '.join(srcs), tail))


def assess_legal(record_id, observations, registry, as_of_iso, stale_days,
                 default_source_id=None, record_level=None):
    as_of_date = None
    if as_of_iso:
        parsed, _ = parse_date(as_of_iso)
        if parsed:
            as_of_date = date.fromisoformat(parsed)
    kept = []
    restricted = 0
    diags = []
    observations = observations if isinstance(observations, list) else []
    for obs in observations:
        if not isinstance(obs, dict):
            diags.append({'code': 'SP-LEGAL-OBS-INVALID', 'message': 'legal_status_observations 条目不是对象'})
            continue
        sid = obs.get('source_id') or default_source_id or record_id
        src_level = normalize_level((registry.get(sid) or {}).get('license_level'), 'yellow')
        obs_restriction = obs.get('restrictions')
        obs_level = normalize_level(obs_restriction.get('license_level'), None) if isinstance(obs_restriction, dict) else None
        level = stricter_level(obs_level, src_level) if obs_level else src_level
        if record_level in LEVEL_RANK:
            level = stricter_level(level, record_level)
        raw_text = str(obs.get('raw_text') or obs.get('status') or '').strip()
        if level == 'red':
            restricted += 1
            continue
        canonical, kw = canonicalize_status(raw_text)
        shown = raw_text
        truncated = False
        if level == 'yellow' and len(shown) > YELLOW_QUOTE_LIMIT:
            shown = shown[:YELLOW_QUOTE_LIMIT]
            truncated = True
        obs_as_of, partial = parse_date(obs.get('as_of'))
        age_days = None
        stale = False
        if as_of_date is None:
            stale = True
            diags.append({'code': 'SP-LEGAL-ASOF-MISSING', 'message': '案件 as_of 缺失，无法判断观察是否过期'})
        elif obs_as_of is None:
            stale = True
            diags.append({'code': 'SP-LEGAL-DATE-MISSING', 'message': '观察缺少有效日期: %r' % (obs.get('as_of'),)})
        else:
            age_days = (as_of_date - date.fromisoformat(obs_as_of)).days
            if age_days < 0:
                stale = True
                diags.append({'code': 'SP-LEGAL-FUTURE-DATE', 'message': '观察日期晚于案件 as_of: %s' % obs_as_of})
            elif age_days > stale_days:
                stale = True
        source_type = str(obs.get('source_type') or 'corpus_record').strip().lower()
        declared_official = bool(obs.get('is_official_register'))
        is_official = declared_official and source_type == 'official_register'
        if declared_official != (source_type == 'official_register'):
            diags.append({'code': 'SP-LEGAL-OFFICIAL-MISMATCH',
                          'message': 'is_official_register 与 source_type 不一致；按非官方处理'})
        kept.append({
            'canonical_status': canonical, 'matched_keyword': kw, 'raw_text': shown,
            'truncated': truncated, 'as_of': obs_as_of, 'as_of_partial': partial,
            'age_days': age_days, 'stale': stale, 'source_id': sid, 'source_type': source_type,
            'is_official_register': is_official,
            'source_locator': obs.get('source_locator') or '', 'note': obs.get('note') or '',
        })
    statuses = [o['canonical_status'] for o in kept if o['canonical_status'] != 'unknown']
    distinct = sorted(set(statuses))
    conflict = len(distinct) > 1
    official = [o for o in kept if o['is_official_register'] and not o['stale']]
    official_fresh = bool(official)
    official_status = None
    official_as_of = None
    if official_fresh:
        latest = max(official, key=lambda o: o['as_of'] or '')
        official_status = latest['canonical_status']
        official_as_of = latest['as_of']
    if not observations:
        assessment = 'unknown_no_observation'
    elif not kept:
        assessment = 'unknown_restricted_observation_only'
    elif official_fresh and conflict:
        assessment = 'official_observed_but_conflict'
    elif official_fresh:
        assessment = 'official_register_observed'
    elif conflict:
        assessment = 'conflict_unresolved'
    else:
        assessment = 'observed_only_unverified'
    stale_any = any(o['stale'] for o in kept)
    codes = []
    if not official_fresh:
        codes.append('U-LEGAL-UNVERIFIED')
    if assessment == 'unknown_no_observation':
        codes.append('U-LEGAL-NO-OBSERVATION')
    if conflict:
        codes.append('U-LEGAL-CONFLICT')
    if stale_any:
        codes.append('U-LEGAL-STALE')
    if restricted:
        codes.append('U-LEGAL-RESTRICTED-OBSERVATION')
    timeline = []
    prev_status = None
    changes = []
    for o in sorted(kept, key=lambda x: (x['as_of'] or '', x['source_id'], x['raw_text'])):
        entry = {'as_of': o['as_of'], 'canonical_status': o['canonical_status'],
                 'source_id': o['source_id'], 'source_type': o['source_type'],
                 'is_official_register': o['is_official_register'], 'stale': o['stale'],
                 'changed_from_previous': False, 'source_locator': o['source_locator']}
        st = o['canonical_status']
        if st != 'unknown':
            if prev_status is not None and prev_status != st:
                entry['changed_from_previous'] = True
                changes.append({'from': prev_status, 'to': st, 'as_of': o['as_of']})
            prev_status = st
        timeline.append(entry)
    tracking = {
        'observations_total': len(kept) + restricted,
        'observations_shown': len(kept),
        'observations_restricted': restricted,
        'timeline': timeline,
        'status_changes': changes,
        'change_count': len(changes),
        'latest_observed_status': prev_status if prev_status is not None else 'unknown',
        'change_detected': bool(changes),
        'conflict': conflict,
        'note': '按观察日期排序的观察时间线；仅用于核对观察变化，不代表官方登记状态历史。',
    }
    return {
        'record_id': record_id, 'assessment': assessment,
        'tracking': tracking,
        'current_official_status': official_status if official_fresh else 'unknown',
        'official_register_checked': official_fresh,
        'official_status_as_of': official_as_of,
        'observed_statuses': distinct,
        'official_claimed_statuses': sorted(set(o['canonical_status'] for o in official)) if official_fresh else [],
        'observations': kept, 'restricted_observations': restricted,
        'conflict': conflict, 'conflicting_statuses': distinct if conflict else [],
        'stale': stale_any, 'headline': _headline(assessment, kept, distinct, official_status,
                                                   official_as_of, stale_any, restricted),
        'needs_human_review': bool(conflict or not official_fresh or stale_any or restricted),
        'uncertainty_codes': codes, 'diagnostics': diags,
    }
