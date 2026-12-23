'''Output-contract parsing and resolution for the SLR skill (offline, stdlib only, deterministic).'''
import json
import re

from slr_util import clean_text, iter_dicts, norm_key
from slr_report import TOP_KEYS

_nk = norm_key
_iter_dicts = iter_dicts


CONTRACT_KEYS = ('outputcontract', 'contract', 'outputspec', 'requiredoutput', 'expectedoutput',
                 'deliverables', 'outputformat', 'responsecontract', 'resultcontract',
                 'requiredfields', 'outputfields', 'resultfields', 'requiredkeys',
                 'submissioncontract', 'outputrequirements', '交付要求', '输出要求')
CONTRACT_MAP = {}


def _contract_alias(target, names):
    for n in names:
        CONTRACT_MAP[_nk(n)] = target


_contract_alias('case_id', ['case_id', 'caseid', 'id'])
_contract_alias('research_question', ['question', 'research_question', 'review_question', 'question_text', 'pico', 'picoc'])
_contract_alias('protocol', ['protocol', 'study_protocol', 'review_protocol', 'protocol_and_criteria', 'criteria', 'eligibility_criteria', 'protocol_definition'])
_contract_alias('search_strategy', ['search', 'search_strategy', 'search_plan', 'search_records', 'search_log', 'search_query', 'search_queries', 'search_strings', 'search_protocol'])
_contract_alias('deduplication', ['deduplication', 'dedup', 'dedupe', 'duplicates', 'duplicate_removal', 'dedupe_log'])
_contract_alias('screening', ['screening', 'screening_results', 'screening_decisions', 'screening_log', 'screening_records', 'eligibility_screening', 'included_studies', 'excluded_studies', 'excluded_records', 'screening_disagreements', 'screening_table'])
_contract_alias('prisma', ['prisma', 'prisma_flow', 'prisma_counts', 'prisma_diagram', 'flow', 'flow_diagram', 'study_selection', 'selection_flow', 'counts'])
_contract_alias('quality_appraisal', ['quality_appraisal', 'quality_assessment', 'quality', 'appraisal', 'risk_of_bias', 'quality_scores', 'quality_grades', 'quality_appraisal_table'])
_contract_alias('evidence_matrix', ['evidence_matrix', 'evidence_table', 'evidence_tables', 'extraction', 'data_extraction', 'extraction_table', 'extraction_tables', 'evidence', 'study_characteristics', 'included_studies', 'included_records', 'study_table', 'study_list'])
_contract_alias('synthesis', ['synthesis', 'evidence_synthesis', 'synthesis_of_findings', 'findings', 'results_synthesis', 'evidence_summary', 'conclusions'])
_contract_alias('conflicts', ['conflicts', 'conflicting_evidence', 'conflict_analysis', 'conflict_matrix', 'contradictions', 'evidence_conflicts'])
_contract_alias('research_gaps', ['research_gaps', 'gaps', 'knowledge_gaps', 'gap_analysis', 'evidence_gaps'])
_contract_alias('uncertainty', ['uncertainty', 'uncertainties', 'uncertainty_register', 'limitations', 'limitations_and_uncertainty', 'caveats'])
_contract_alias('sources', ['sources', 'sources_and_locators', 'source_list', 'sources_used', 'evidence_quotes', 'quotes', 'locators', 'quote_locators', 'traceable_quotes', 'citations'])
_contract_alias('records', ['records', 'normalized_records', 'record_table', 'record_inventory', 'corpus', 'record_normalization'])
_contract_alias('verification', ['verification', 'self_check', 'checks', 'validation', 'quality_check'])
_contract_alias('contract', ['contract', 'contract_check'])
_contract_alias('change_log', ['change_log', 'changelog', 'changes', 'deviations', 'protocol_deviations', 'protocol_deviation', 'audit_log'])
_contract_alias('report', ['report', 'research_report', 'final_report', 'summary', 'answer', 'review_report', 'narrative'])
_contract_alias('skill', ['skill', 'skill_name'])
_contract_alias('skill_version', ['skill_version', 'version'])
_contract_alias('status', ['status', 'completion_status'])
_contract_alias('status_detail', ['status_detail', 'status_notes', 'status_message'])
_contract_alias('confidence', ['confidence', 'certainty', 'evidence_grade'])
_contract_alias('case_id', ['案例编号', '案例ID', '编号'])
_contract_alias('research_question', ['研究问题', '综述问题', '核心问题', '研究目的'])
_contract_alias('protocol', ['研究方案', '方案', '协议', '标准', '纳排标准', '纳入排除标准'])
_contract_alias('search_strategy', ['检索策略', '检索', '检索式', '检索记录', '检索计划'])
_contract_alias('deduplication', ['去重', '查重', '去重记录', '去重结果'])
_contract_alias('screening', ['筛选', '筛选结果', '筛选记录', '筛选决定', '初筛', '纳入排除', '筛选流程'])
_contract_alias('prisma', ['PRISMA', 'PRISMA流程', '文献筛选流程', '筛选流程', '流程图', '数量统计'])
_contract_alias('quality_appraisal', ['质量评价', '质量评估', '质量评分', '偏倚风险', '文献质量'])
_contract_alias('evidence_matrix', ['证据矩阵', '证据表', '数据提取', '数据提取表', '提取表', '纳入研究表', '研究特征表', '证据提取'])
_contract_alias('synthesis', ['证据综合', '综合', '综合结论', '结果综合', '发现', '结论', '证据汇总'])
_contract_alias('conflicts', ['冲突', '证据冲突', '冲突分析', '矛盾'])
_contract_alias('research_gaps', ['研究空白', '空白', '知识空白', '证据空白', '研究缺口'])
_contract_alias('uncertainty', ['不确定性', '不确定', '局限', '局限性', '局限性与不确定性', '注意事项'])
_contract_alias('sources', ['来源', '来源与定位', '证据来源', '定位', '引用定位', '证据引用', '文献来源'])
_contract_alias('records', ['记录', '规范化记录', '记录清单', '文献记录'])
_contract_alias('verification', ['验证', '自检', '检查', '校验', '核验'])
_contract_alias('contract', ['契约', '输出契约', '契约检查'])
_contract_alias('change_log', ['变更记录', '变更', '日志', '偏差记录', '审计日志'])
_contract_alias('report', ['报告', '综述报告', '执行报告', '总结', '摘要'])
_contract_alias('confidence', ['置信度', '把握度', '证据等级', '可信度'])
_contract_alias('status', ['状态', '完成状态'])
_contract_alias('status_detail', ['状态说明'])
_contract_alias('skill', ['技能'])
_contract_alias('skill_version', ['版本'])
_contract_alias('screening', ['排除研究', '排除记录', '排除原因', 'excluded_studies', 'excluded_records'])
_contract_alias('evidence_matrix', ['纳入研究', '纳入文献', '纳入研究列表', '纳入研究特征', '提取字段', '研究特征', 'included_study_table'])
_contract_alias('research_gaps', ['未解问题', '开放问题', '待解问题', '未解决问题', '未来研究方向', 'open_questions', 'unanswered_questions', 'future_directions'])
_contract_alias('protocol', ['筛选标准', '纳入排除标准', '纳排标准', 'eligibility', 'inclusion_exclusion_criteria', 'selection_criteria'])
_contract_alias('sources', ['参考文献', '引用文献', '文献引用', 'references', 'reference_list'])
_contract_alias('confidence', ['证据等级', '证据强度', '证据确定性', 'certainty_of_evidence', 'confidence_overview'])
_contract_alias('synthesis', ['关键发现', '主要发现', '综合发现', 'key_findings', 'main_findings', 'synthesis_claims'])
_contract_alias('search_strategy', ['检索过程', '检索日志', 'search_log_entries'])
_contract_alias('change_log', ['变更日志', '修改记录', 'repair_log', 'modifications'])
_contract_alias('uncertainty', ['不确定性登记', '不确定项', 'uncertainty_log', 'risk_notes'])
_contract_alias('quality_appraisal', ['质量评价表', '偏倚风险评估', 'quality_appraisal_table'])
_contract_alias('executive_summary', ['executive_summary', 'summary', 'overview', 'brief', 'abstract',
                                      'summary_text', 'bounded_summary', '执行摘要', '摘要', '概述', '内容摘要'])
_contract_alias('constraints', ['constraints', 'constraint_list', 'scenario_constraints', 'boundaries',
                                'scope_constraints', 'explicit_constraints', 'constraints_and_boundaries',
                                '约束', '约束条件', '限制条件', '边界条件'])
_contract_alias('bounded_proposal', ['bounded_proposal', 'proposal', 'scenario', 'bounded_scenario', 'next_steps',
                                     'recommendations', 'proposed_next_steps', 'research_proposal',
                                     '研究设想', '后续方案', '研究建议', '建议'])
_contract_alias('prisma', ['prisma_flow_diagram', 'prisma_flow_counts', 'prisma_flow_data', 'flow_counts'])
_contract_alias('screening', ['screening_rounds', 'title_abstract_screening', 'fulltext_screening',
                              'eligibility_screening_results'])
_contract_alias('quality_appraisal', ['quality_appraisal_results', 'appraisal_table', 'risk_of_bias_assessment',
                                      'risk_of_bias_table'])
_contract_alias('evidence_matrix', ['evidence_matrix_rows', 'data_extraction_table', 'extracted_evidence',
                                    'study_evidence_table'])
_contract_alias('search_strategy', ['search_strategy_record', 'search_protocol_record', 'search_queries_evaluated'])
_contract_alias('protocol', ['protocol_criteria', 'eligibility_protocol', 'screening_protocol_summary'])
_contract_alias('synthesis', ['synthesis_of_evidence', 'synthesis_conclusions', 'bounded_synthesis'])
_contract_alias('research_gaps', ['identified_gaps', 'evidence_gaps_found', 'open_questions'])
_contract_alias('uncertainty', ['uncertainties_list', 'uncertainty_register', 'limitations_and_caveats'])
_contract_alias('sources', ['evidence_sources', 'source_records', 'sources_and_evidence'])
_contract_alias('verification', ['verification_report', 'self_verification', 'verification_checks'])
_contract_alias('change_log', ['change_history', 'version_history', 'revision_log'])


def _contract_entries(value):
    entries = []

    def add(name, description='', typ='', required=True):
        nm = clean_text(name, False)
        if not nm or len(nm) > 120:
            return
        if any(e['name'].lower() == nm.lower() for e in entries):
            return
        entries.append({'name': nm, 'description': clean_text(description, False)[:400], 'type': clean_text(typ, False), 'required': bool(required)})

    def from_name_text(text):
        s = clean_text(text, False)
        m = re.match(r'^([A-Za-z_][\w.\-]{0,60})\s*[:：]\s*(.*)$', s)
        if m:
            add(m.group(1), m.group(2))
        else:
            add(s)

    if isinstance(value, str):
        for part in re.split(r'[,\n;\uff0c\uff1b]', value):
            if part.strip():
                from_name_text(part.strip())
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                from_name_text(item)
            elif isinstance(item, dict):
                nm = item.get('name') or item.get('field') or item.get('key') or item.get('id') or item.get('title')
                if nm:
                    add(nm, item.get('description') or item.get('desc') or item.get('requirement') or item.get('detail') or '', item.get('type') or item.get('datatype') or '', item.get('required', True))
    elif isinstance(value, dict):
        meta_skip = {'notes', 'note', 'description', 'instructions', 'hints', 'comment', 'format', 'schemaversion', 'version'}
        list_keys = tuple(_nk(x) for x in ('fields', 'required_fields', 'keys', 'items', 'outputs',
                                           'required_sections', 'sections', 'mandatory_sections',
                                           'output_sections', 'required_outputs'))
        props = value.get('properties')
        if isinstance(props, dict):
            req = set(str(x) for x in (value.get('required') or [])) if isinstance(value.get('required'), list) else set()
            for nm, spec in props.items():
                if isinstance(spec, dict):
                    add(nm, spec.get('description') or spec.get('desc') or '', spec.get('type') or '', nm in req if req else True)
                else:
                    add(nm, '' if spec is None else str(spec), '', nm in req if req else True)
        for k, v in value.items():
            nk = _nk(k)
            if nk in meta_skip or nk == 'properties' or str(k).startswith('$'):
                continue
            if nk == 'required' and not isinstance(v, (list, str, dict)):
                continue
            if nk in list_keys and isinstance(v, (list, dict, str)):
                if isinstance(v, str):
                    for part in re.split('[,;' + chr(10) + '，；]', v):
                        if part.strip():
                            from_name_text(part.strip())
                elif isinstance(v, list):
                    for item in v:
                        if isinstance(item, str):
                            from_name_text(item)
                        elif isinstance(item, dict):
                            for e in _contract_entries(item):
                                add(e['name'], e['description'], e['type'], e['required'])
                else:
                    for e in _contract_entries(v):
                        add(e['name'], e['description'], e['type'], e['required'])
                continue
            if isinstance(v, dict):
                add(k, v.get('description') or v.get('desc') or v.get('requirement') or v.get('detail') or '',
                    v.get('type') or v.get('datatype') or '', v.get('required', True))
            elif isinstance(v, bool):
                if v:
                    add(k)
            elif v is None:
                add(k)
            else:
                s = clean_text(v, False)
                m = re.match(r'^([A-Za-z_][\w.\-]{0,40})\s*[:：]\s*(.*)$', s)
                if m and _nk(m.group(1)) in ('type', 'string', 'object', 'array', 'list', 'dict'):
                    add(k, m.group(2), m.group(1) if _nk(m.group(1)) in ('string', 'object', 'array', 'list', 'dict') else '')
                else:
                    add(k, s if len(s) <= 300 else s[:300])
    return entries


def _contract_from_text(text):
    """Parse required output field names from task text (JSON block after output_contract or a marked section)."""
    t = text or ''
    if not t:
        return [], ''
    m = re.search(r'output[ _]?contract\s*[:：=]?\s*\{', t, re.I)
    if m:
        start = m.end() - 1
        depth = 0
        for i in range(start, min(len(t), start + 8000)):
            ch = t[i]
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    try:
                        val = json.loads(t[start:i + 1])
                    except ValueError:
                        val = None
                    if val is not None:
                        fields = _contract_entries(val)
                        if fields:
                            return fields, 'task_json'
                    break
    hm = None
    for mm in re.finditer(r'(?m)^(#{1,4})\s*(.+)$', t):
        if re.search(r'output[ _]?contract|输出契约|输出字段|required[ _]output', mm.group(2), re.I):
            hm = mm
            break
    if not hm:
        return [], ''
    level = len(hm.group(1))
    rest = t[hm.end():]
    stop = len(rest)
    for mm in re.finditer(r'(?m)^(#{1,4})\s+', rest):
        if len(mm.group(1)) <= level:
            stop = mm.start()
            break
    section = rest[:stop]
    fields = []
    for line in section.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith('|'):
            cells = [c.strip().strip('`* ') for c in s.strip('|').split('|')]
            if not cells or not cells[0] or re.fullmatch(r':?-{2,}:?', cells[0]):
                continue
            nm = cells[0].split(':')[0].strip()
            if nm.lower() in ('field', 'key', 'name', 'section', '字段', '名称', '栏目', '项目'):
                continue
            if re.fullmatch(r'[A-Za-z_][\w.\-]{0,60}', nm):
                fields.append({'name': nm, 'description': clean_text(' | '.join(cells[1:]), False)[:400], 'type': '', 'required': True})
            continue
        s2 = re.sub(r'^(?:[-*+]|\d+[.)])\s+', '', s)
        cm = re.search(r'`([^`]{1,60})`', s2)
        mm = re.match(r'^([A-Za-z_][\w.\-]{0,60})\s*[:：]\s*(.*)$', s2)
        if mm:
            fields.append({'name': mm.group(1), 'description': clean_text(mm.group(2), False)[:400], 'type': '', 'required': True})
        elif cm and re.match(r'^[-*+\d]', s):
            fields.append({'name': cm.group(1).strip(), 'description': clean_text(s2, False)[:400], 'type': '', 'required': True})
    out, seen = [], set()
    for f in fields:
        if f['name'].lower() in seen:
            continue
        seen.add(f['name'].lower())
        out.append(f)
    return (out, 'task_section') if out else ([], '')


def parse_contract(raw, task_text=None):
    """Find and parse an output contract from the case JSON, falling back to the supplied task text."""
    res = {'declared': False, 'fields': [], 'source_path': None, 'source': None}
    if isinstance(raw, dict):
        found = None
        for path, d in _iter_dicts(raw, max_depth=3):
            for k, v in d.items():
                if _nk(k) in CONTRACT_KEYS:
                    found = (path + (k,), k, v)
                    break
            if found:
                break
        if found:
            path, key, value = found
            fields = _contract_entries(value)
            res.update(declared=bool(fields), fields=fields, source_path=list(path),
                       raw_type=type(value).__name__, source='case' if fields else None)
    tfields, tsrc = _contract_from_text(task_text)
    if tfields:
        have = {f['name'].lower() for f in res['fields']}
        case_declared = bool(res.get('fields'))
        added = 0
        for f in tfields:
            if f['name'].lower() not in have:
                f = dict(f)
                if case_declared:
                    f['required'] = False
                res['fields'].append(f)
                have.add(f['name'].lower())
                added += 1
        if added or not res.get('source'):
            res['declared'] = bool(res['fields'])
            res['source'] = 'case+task' if res.get('source') == 'case' else 'task'
            res['task_extract'] = tsrc
            if not res.get('source_path'):
                res['source_path'] = ['task.md']
    return res


_MISSING = object()
_INPUT_SPEC_RE = re.compile(r'^\s*(string|number|integer|boolean|array|list|object|dict|bool|int|float)\b\s*[;:,]', re.I)
_FUZZY_RULES = [
    (('caseid', 'caseno', 'taskid'), 'case_id'),
    (('researchquestion', 'reviewquestion', 'question', 'pico'), 'research_question'),
    (('executivesummary', 'summary', 'overview', 'abstract', 'brief', '摘要', '概述'), 'executive_summary'),
    (('constraint', 'boundar', '约束', '边界'), 'constraints'),
    (('boundedproposal', 'proposal', 'propos', 'recommend', 'nextstep', 'scenario', '研究设想', '建议', '后续方案'), 'bounded_proposal'),
    (('prisma', 'flowdiagram', 'flowcount', 'screeningflow', 'flowchart'), 'prisma'),
    (('dedup', 'duplicate', '去重', '查重'), 'deduplication'),
    (('search', 'query', 'retrievalstrategy', '检索'), 'search_strategy'),
    (('screen', 'eligib', 'inclusionexclusion', '筛选', '纳排'), 'screening'),
    (('quality', 'apprais', 'riskofbias', 'bias', '质量评价', '偏倚'), 'quality_appraisal'),
    (('conflict', 'contradict', '冲突'), 'conflicts'),
    (('researchgap', 'knowledgegap', 'gap', '空白', '缺口'), 'research_gaps'),
    (('uncertain', 'caveat', 'limitation', '不确定', '局限'), 'uncertainty'),
    (('synthesis', 'finding', 'conclusion', '综合', '结论'), 'synthesis'),
    (('evidence', 'extract', 'matrix', 'quote', 'locator', 'citation', 'reference', '证据', '提取', '引用'), 'evidence_matrix'),
    (('source', 'provenance', '来源'), 'sources'),
    (('record', 'corpus', 'inventory', '记录', '语料'), 'records'),
    (('protocol', 'criteria', 'method', '标准', '方案', '设计'), 'protocol'),
    (('verification', 'selfcheck', 'validation', 'verify', '自检', '验证', '核验'), 'verification'),
    (('changelog', 'change', 'deviation', 'audit', '修改记录', '变更记录'), 'change_log'),
    (('confidence', 'certainty', 'grade', '置信', '等级'), 'confidence'),
    (('status', '状态'), 'status'),
]


def _fuzzy_target(name, result):
    nn = _nk(name)
    for needles, canonical in _FUZZY_RULES:
        if canonical in result and any(n in nn for n in needles):
            return canonical
    return None


def _input_case_field(raw, name):
    if not isinstance(raw, dict):
        return _MISSING
    nn = _nk(name)
    containers = [raw]
    for k in ('input', 'case', 'task', 'scenario', 'proposal', 'scope', 'meta', 'metadata'):
        v = raw.get(k)
        if isinstance(v, dict):
            containers.append(v)
    for d in containers:
        for k, v in d.items():
            if _nk(k) != nn or nn in CONTRACT_KEYS:
                continue
            if isinstance(v, str) and (_INPUT_SPEC_RE.match(v) or len(v) > 600):
                continue
            try:
                return json.loads(json.dumps(v, ensure_ascii=False))
            except (TypeError, ValueError):
                return v
    return _MISSING


def resolve_contract(result, contract_info, overrides, raw=None):
    """Ensure every declared contract field is present at the top level of result."""
    cf_over = {}
    if isinstance(overrides, dict) and isinstance(overrides.get('contract_fields'), dict):
        cf_over = {_nk(k): (k, v) for k, v in overrides['contract_fields'].items()}
    top_norm = {_nk(k): k for k in result.keys() if k not in ('contract',)}
    fields_out = []
    unresolved = []
    provided = []
    for spec in contract_info.get('fields', []):
        name = spec['name']
        nn = _nk(name)
        entry = {'name': name, 'required': spec.get('required', True), 'present': False, 'mapped_to': None, 'origin': None}
        if nn in cf_over:
            result[name] = cf_over[nn][1]
            entry.update({'present': True, 'mapped_to': name, 'origin': 'overrides.contract_fields'})
            provided.append(name)
        elif name in result and name not in ('contract',):
            entry.update({'present': True, 'mapped_to': name, 'origin': 'direct'})
        elif nn in top_norm and top_norm[nn] != 'contract':
            entry.update({'present': True, 'mapped_to': top_norm[nn], 'origin': 'direct_normalized'})
        elif nn in CONTRACT_MAP and CONTRACT_MAP[nn] in result:
            target = CONTRACT_MAP[nn]
            if name not in result:
                result[name] = result[target]
            entry.update({'present': True, 'mapped_to': target, 'origin': 'synonym'})
        elif '.' in name:
            cur = result
            ok = True
            for seg in name.split('.'):
                if isinstance(cur, dict) and seg in cur:
                    cur = cur[seg]
                elif isinstance(cur, dict):
                    hit = next((k for k in cur if _nk(k) == _nk(seg)), None)
                    if hit is None:
                        ok = False
                        break
                    cur = cur[hit]
                else:
                    ok = False
                    break
            if ok:
                entry.update({'present': True, 'mapped_to': name, 'origin': 'dotted_path'})
            else:
                result[name] = None
                entry.update({'present': False, 'mapped_to': None, 'origin': 'unresolved_null'})
                unresolved.append(name)
        else:
            target = _fuzzy_target(name, result)
            if target:
                result[name] = result[target]
                entry.update({'present': True, 'mapped_to': target, 'origin': 'fuzzy_alias'})
            else:
                val = _input_case_field(raw, name)
                if val is not _MISSING:
                    result[name] = val
                    entry.update({'present': True, 'mapped_to': name, 'origin': 'input_case_field'})
                else:
                    result[name] = None
                    entry.update({'present': False, 'mapped_to': None, 'origin': 'unresolved_null'})
                    unresolved.append(name)
        fields_out.append(entry)
    result['contract'] = {'declared': bool(contract_info.get('declared')), 'source_path': contract_info.get('source_path'),
                          'source': contract_info.get('source'),
                          'fields': fields_out, 'unresolved_fields': unresolved, 'provided_by_override': provided,
                          'default_sections': [k for k in TOP_KEYS if k not in ('contract',) and k not in [f['name'] for f in fields_out]],
                          'note': 'All default sections are always emitted; declared contract fields are mapped by exact name, normalized name, documented synonyms, keyword alias rules, input-case same-name fields, and dotted paths; unresolved fields are explicit nulls and fail self-check.'}
    return result
